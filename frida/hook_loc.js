/*
 * hook_loc.js —— Android 定位伪造（微信 / 校园跑原生 App 通用）
 *
 * 覆盖层
 *   L1  android.location.Location       所有 getter 改写（坐标系、速度、精度、海拔、mock 标志）
 *   L2  android.location.LocationManager getLastKnownLocation / getProviders / isProviderEnabled
 *   L3  requestLocationUpdates           逐个 LocationListener 周期注入伪造点
 *   L4  android.hardware.SystemSensorManager.dispatchSensorEvent
 *                                        被动识别加速度计 handle，按当前配速注入步频波形
 *
 * 用法
 *   微信（小程序宿主）冷启：
 *     frida -U -f com.tencent.mm -l hook_loc.js --no-pause
 *   微信已在跑（小程序进程）：
 *     frida -U -n "com.tencent.mm" -l hook_loc.js
 *     frida -U -n "com.tencent.mm:appbrand0" -l hook_loc.js
 *   原生 App：
 *     frida -U -f com.huihai.touristrunning -l hook_loc.js --no-pause
 *
 * 轨迹驱动
 *   CONF.trackFile 指向 tools/track_gen.py --format frida 产出的 JSON 数组。
 *   脚本按墙钟推进（每项 dt 秒），未给则原地不动只改速度/精度。
 *
 * 热调（frida REPL 里）
 *   %load hook_loc.js
 *   rpc.exports 挂在脚本上：可用 frida -U -n ... --runtime=v8 后 `script.exports_sync.jump(23.13,113.26)`
 *   简易版：改 CONF 顶部常量后 %reload
 */

'use strict';

/* ══════════════════════ 可调参数 ══════════════════════ */
const CONF = {
  // 起点（GCJ-02；小程序 wx.getLocation 默认 gcj02）
  lat: 23.129100,
  lng: 113.264400,

  speed: 2.85,          // m/s  ≈ 5'51"/km
  bearing: 47.0,        // 度
  accuracy: 6.0,        // m
  altitude: 22.0,       // m
  verticalAccuracy: 3.0,
  speedAccuracy: 0.35,
  bearingAccuracy: 6.0,

  provider: 'gps',      // 上报的 provider 名
  fromMock: false,      // isFromMockProvider() / isMock() 返回值
  fakeSensors: false,   // true = 连加速度计一起伪造；人真跑/真走时保持 false 最稳

  trackFile: null,      // 例：'/data/local/tmp/track_frida.json'
  tickMs: 1000,         // 向 LocationListener 注入的周期
  loopTrack: true,      // 轨迹跑完后循环
};

/* ══════════════════════ 运行时状态 ══════════════════════ */
let TRACK = null;
let T0 = Date.now();
let ELAPSED = 0.0;
const LISTENERS = [];

function log(o) { try { send(o); } catch (e) {} }

/* ══════════════════════ 轨迹推进 ══════════════════════ */
function loadTrack() {
  if (!CONF.trackFile) return;
  try {
    const raw = File.readAllText(CONF.trackFile);
    const arr = JSON.parse(raw);
    if (!Array.isArray(arr) || !arr.length) throw new Error('empty');
    TRACK = arr;
    T0 = Date.now();
    ELAPSED = 0.0;
    log({ t: 'track', n: TRACK.length, file: CONF.trackFile });
  } catch (e) {
    log({ t: 'err', m: 'track load: ' + e });
  }
}

function cur() {
  if (!TRACK) {
    return {
      lat: CONF.lat, lng: CONF.lng, speed: CONF.speed, bearing: CONF.bearing,
      accuracy: CONF.accuracy, altitude: CONF.altitude,
    };
  }
  // 墙钟推进：累加 dt 直到覆盖 elapsed
  const now = (Date.now() - T0) / 1000.0;
  if (now < ELAPSED) ELAPSED = 0.0;               // 时钟回拨兜底
  let i = 0, acc = 0.0;
  for (; i < TRACK.length; i++) {
    acc += (TRACK[i].dt || 1);
    if (acc > now) break;
  }
  if (i >= TRACK.length) {
    if (CONF.loopTrack) { T0 = Date.now(); i = 0; }
    else i = TRACK.length - 1;
  }
  const p = TRACK[i];
  // 两点间线性插值，避免 1 Hz 台阶
  if (i > 0 && i < TRACK.length) {
    const q = TRACK[i - 1];
    const span = (p.dt || 1) || 1;
    const f = Math.max(0, Math.min(1, (now - (acc - span)) / span));
    return {
      lat: q.lat + (p.lat - q.lat) * f,
      lng: q.lng + (p.lng - q.lng) * f,
      speed: p.speed, bearing: p.bearing,
      accuracy: p.accuracy, altitude: p.altitude,
    };
  }
  return p;
}

/* ══════════════════════ 步频波形 ══════════════════════ */
function accelAt(tSec) {
  const v = Math.max(0, cur().speed);
  // 步频：静止 0，跑起来 2.55~3.05 Hz（153~183 spm）
  const cadence = v < 0.4 ? 0.0 : Math.min(3.05, 2.45 + 0.20 * v);
  const phase = 2 * Math.PI * cadence * tSec;
  const amp = 0.9 + 0.85 * Math.min(v / 3.2, 1.6);   // 冲击峰值 0.9~2.3 g
  return [
    0.55 * Math.sin(phase * 0.5 + 0.4),            // x 侧向摆动
    2.10 * Math.sin(phase),                        // y 前后
    9.81 + amp * Math.sin(phase - 0.9),            // z 垂直落地冲击
  ];
}

/* ══════════════════════ 主逻辑 ══════════════════════ */
Java.perform(function () {
  loadTrack();

  const Location = Java.use('android.location.Location');
  const Bundle = Java.use('android.os.Bundle');
  const SystemClock = Java.use('android.os.SystemClock');

  let hooked = 0, skipped = 0;

  function hookAll(cls, method, impl) {
    let fn;
    try { fn = cls[method]; } catch (e) { skipped++; return false; }
    if (!fn) { skipped++; return false; }
    try {
      const ovs = fn.overloads;
      if (ovs && ovs.length) {
        ovs.forEach(function (ov) {
          ov.implementation = function () { return impl.apply(this, arguments); };
        });
      } else {
        fn.implementation = function () { return impl.apply(this, arguments); };
      }
      hooked++;
      return true;
    } catch (e) {
      skipped++;
      log({ t: 'skip', m: method, e: '' + e });
      return false;
    }
  }

  /* ── L1：Location getter ─────────────────────────────── */
  const getters = {
    getLatitude:                  function () { return cur().lat; },
    getLongitude:                 function () { return cur().lng; },
    getSpeed:                     function () { return cur().speed; },
    hasSpeed:                     function () { return true; },
    getBearing:                   function () { return cur().bearing; },
    hasBearing:                   function () { return true; },
    getBearingAccuracyDegrees:    function () { return CONF.bearingAccuracy; },
    getAccuracy:                  function () { return cur().accuracy; },
    hasAccuracy:                  function () { return true; },
    getAltitude:                  function () { return cur().altitude; },
    hasAltitude:                  function () { return true; },
    getVerticalAccuracyMeters:    function () { return CONF.verticalAccuracy; },
    getSpeedAccuracyMetersPerSecond: function () { return CONF.speedAccuracy; },
    getProvider:                  function () { return CONF.provider; },
    getTime:                      function () { return Date.now(); },
    getElapsedRealtimeNanos:      function () { return SystemClock.elapsedRealtimeNanos(); },
    isFromMockProvider:           function () { return CONF.fromMock; },
    isMock:                       function () { return CONF.fromMock; },
    getExtras:                    function () { return Bundle.$new(); },
    getNumberOfSatellites:        function () { return 14; },   // 部分 ROM 私有实现
  };
  Object.keys(getters).forEach(function (m) { hookAll(Location, m, getters[m]); });

  /* ── L1b：Location 派生计算（读字段，不走 getter） ───── */
  function hav(a1, o1, a2, o2) {
    const R = 6371008.8, r = Math.PI / 180;
    const dp = (a2 - a1) * r, dl = (o2 - o1) * r;
    const s = Math.sin(dp / 2) ** 2
            + Math.cos(a1 * r) * Math.cos(a2 * r) * Math.sin(dl / 2) ** 2;
    return 2 * R * Math.asin(Math.sqrt(Math.min(1, s)));
  }
  hookAll(Location, 'distanceTo', function (other) {
    return hav(cur().lat, cur().lng, other.getLatitude(), other.getLongitude());
  });
  hookAll(Location, 'distanceBetween', function (a1, o1, a2, o2, res) {
    const d = hav(a1, o1, a2, o2);
    res[0] = d;
  });

  /* ── 构造一个"完整"的 Location ──────────────────────── */
  function makeLoc(provider) {
    const c = cur();
    let L;
    try {
      L = Location.$new(provider || CONF.provider);
    } catch (e) {
      L = Location.$new();
    }
    try { L.setLatitude(c.lat); } catch (e) {}
    try { L.setLongitude(c.lng); } catch (e) {}
    try { L.setSpeed(c.speed); } catch (e) {}
    try { L.setBearing(c.bearing); } catch (e) {}
    try { L.setAccuracy(c.accuracy); } catch (e) {}
    try { L.setAltitude(c.altitude); } catch (e) {}
    try { L.setTime(Date.now()); } catch (e) {}
    try { L.setElapsedRealtimeNanos(SystemClock.elapsedRealtimeNanos()); } catch (e) {}
    try { L.setVerticalAccuracyMeters(CONF.verticalAccuracy); } catch (e) {}
    try { L.setSpeedAccuracyMetersPerSecond(CONF.speedAccuracy); } catch (e) {}
    try { L.setBearingAccuracyDegrees(CONF.bearingAccuracy); } catch (e) {}
    return L;
  }

  /* ── L2：LocationManager ───────────────────────────── */
  const LM = Java.use('android.location.LocationManager');

  hookAll(LM, 'getLastKnownLocation', function (p) { return makeLoc(p); });
  hookAll(LM, 'getProviders', function (b) {
    const a = Java.array('java.lang.String', ['gps', 'network']);
    return a;
  });
  hookAll(LM, 'getBestProvider', function (c, en) { return 'gps'; });
  hookAll(LM, 'isProviderEnabled', function (p) { return true; });
  hookAll(LM, 'getAllProviders', function () {
    return Java.array('java.lang.String', ['gps', 'network', 'passive']);
  });

  /* ── L3：requestLocationUpdates 注入 ──────────────── */
  function isListener(x) {
    try {
      return x !== null && typeof x === 'object'
          && x.$className
          && /LocationListener/.test(x.$className);
    } catch (e) { return false; }
  }

  let reqFn;
  try { reqFn = LM.requestLocationUpdates; } catch (e) { reqFn = null; }
  if (reqFn && reqFn.overloads) {
    reqFn.overloads.forEach(function (ov) {
      const sig = ov.argumentTypes.map(function (t) { return t.className; }).join(',');
      ov.implementation = function () {
        const args = [].slice.call(arguments);
        const lis = args.filter(isListener)[0];
        if (lis) {
          const iv = setInterval(function () {
            try {
              lis.onLocationChanged(makeLoc(CONF.provider));
            } catch (e) {
              clearInterval(iv);
              log({ t: 'stop', sig: sig, e: '' + e });
            }
          }, CONF.tickMs);
          LISTENERS.push(iv);
          log({ t: 'inject', sig: sig, total: LISTENERS.length });
        }
        return this.requestLocationUpdates.apply(this, arguments);
      };
    });
  }

  /* ── L3b：FusedLocationProvider（GMS 设备兜底） ───── */
  try {
    const FLC = Java.use('com.google.android.gms.location.FusedLocationProviderClient');
    const Task = Java.use('com.google.android.gms.tasks.Task');
    hookAll(FLC, 'getLastLocation', function () {
      // 返回 Task<Location>；这里不做 Task 伪造（构造 Tasks.forResult 需要 GMS 内部类），
      // 交给上层 LocationManager hook 兜底，仅记录调用以便判断走了哪条路。
      log({ t: 'fused', m: 'getLastLocation' });
      return this.getLastLocation.apply(this, arguments);
    });
  } catch (e) { /* 无 GMS，正常 */ }

  /* ── L4：传感器 ───────────────────────────────────── */
  const HANDLE_TYPE = {};
  try {
    const SMgr = Java.use('android.hardware.SensorManager');
    const ACC = SMgr.SENSOR_TYPE_ACCELEROMETER.value;
    const SysSM = Java.use('android.hardware.SystemSensorManager');
    hookAll(SysSM, 'dispatchSensorEvent', function (handle, values, accuracy, ts) {
      try {
        let type = HANDLE_TYPE[handle];
        if (type === undefined) {
          if (values && values.length === 3) {
            const m = Math.sqrt(values[0] * values[0] + values[1] * values[1] + values[2] * values[2]);
            // 静止 ~9.81，运动中 9~40 m/s²；陀螺仪量级 <8，磁力计 ~20~60 但轴向特征不同
            if (m > 8.0 && m < 45.0) type = ACC;
          }
          HANDLE_TYPE[handle] = (type === undefined ? -1 : type);
        }
        if (CONF.fakeSensors && type === ACC) {
          const g = accelAt(ts / 1e9);
          values[0] = g[0];
          values[1] = g[1];
          values[2] = g[2];
        }
      } catch (e) {}
      return this.dispatchSensorEvent(handle, values, accuracy, ts);
    });
  } catch (e) {
    log({ t: 'no-sensor', e: '' + e });
  }

  /* ── RPC ──────────────────────────────────────────── */
  rpc.exports = {
    status: function () {
      return { conf: CONF, hasTrack: !!TRACK, n: TRACK ? TRACK.length : 0, listeners: LISTENERS.length };
    },
    jump: function (lat, lng) {
      TRACK = null;
      CONF.lat = lat; CONF.lng = lng;
      T0 = Date.now(); ELAPSED = 0;
      return CONF;
    },
    set: function (o) {
      Object.keys(o || {}).forEach(function (k) { CONF[k] = o[k]; });
      if (o && o.trackFile) loadTrack();
      return CONF;
    },
    reload: function () { loadTrack(); return { n: TRACK ? TRACK.length : 0 }; },
  };

  log({ t: 'ready', hooked: hooked, skipped: skipped, track: !!TRACK });
});
