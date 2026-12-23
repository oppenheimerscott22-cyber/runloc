#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
track_gen.py —— 校园跑轨迹生成器（纯标准库，Python 3.9+）

用途
    生成一条"物理可信"的跑步轨迹：1 Hz 采样、GCJ-02 经纬度、带速度/方位/精度/海拔，
    可直接喂给 frida/hook_loc.js（--format frida）或 tools/replay.py（--format replay）。

为什么不是"两点直线"
    校园跑类后端最常做的三项校验：相邻点位移速度、总时长下限、轨迹形态（是否折返重合）。
    直线匀速两点会被速度阈值之外的东西打掉。本生成器内置：
      · 配速漂移 + 心率式速度抖动（对数正态）
      · 直行段 + 随机转角转弯（含转弯减速）
      · 等红灯停顿
      · 操场绕圈模式（--loop）
      · GPS 白噪（3 m σ）+ 精度值起伏

用法
    python track_gen.py --lat 23.129100 --lng 113.264400 --km 3 --pace 6.0 --format track -o ../out/track.json
    python track_gen.py --lat 23.129100 --lng 113.264400 --km 3 --pace 6.0 --format frida -o ../out/track_frida.json
    python track_gen.py --lat 23.129100 --lng 113.264400 --km 2.4 --loop --format replay -o ../out/track_replay.json

参数
    --lat/--lng   起点 GCJ-02（小程序返回的就是 GCJ-02；若你手上有 WGS-84，加 --crs wgs）
    --km          目标里程
    --pace        目标配速 min/km（5.5 = 5'30"/km）
    --loop        操场绕圈（默认沿跑道生成，不做随机转弯）
    --speed-scale 时间压缩：轨迹仍是 1 Hz，但 dt 字段按此倍数缩放（replay 用）
    --seed        随机种子，固定即可复现
"""

import argparse
import json
import math
import random
import sys

# ────────────────────────── 坐标系（WGS-84 <-> GCJ-02） ──────────────────────────
X_PI = math.pi * 3000.0 / 180.0
_A = 6378245.0
_EE = 0.00669342162296594323


def _tl(x, y):
    r = (-100.0 + 2.0 * x + 3.0 * y + 0.2 * y * y + 0.1 * x * y
         + 0.2 * math.sqrt(abs(x)))
    r += (20.0 * math.sin(6.0 * x * math.pi) + 20.0 * math.sin(2.0 * x * math.pi)) * 2.0 / 3.0
    r += (20.0 * math.sin(y * math.pi) + 40.0 * math.sin(y / 3.0 * math.pi)) * 2.0 / 3.0
    r += (160.0 * math.sin(y / 12.0 * math.pi) + 320.0 * math.sin(y * math.pi / 30.0)) * 2.0 / 3.0
    return r


def _tg(x, y):
    r = (300.0 + x + 2.0 * y + 0.1 * x * x + 0.1 * x * y + 0.1 * math.sqrt(abs(x)))
    r += (20.0 * math.sin(6.0 * x * math.pi) + 20.0 * math.sin(2.0 * x * math.pi)) * 2.0 / 3.0
    r += (20.0 * math.sin(x * math.pi) + 40.0 * math.sin(x / 3.0 * math.pi)) * 2.0 / 3.0
    r += (150.0 * math.sin(x / 12.0 * math.pi) + 300.0 * math.sin(x / 30.0 * math.pi)) * 2.0 / 3.0
    return r


def wgs2gcj(lng, lat):
    dlat = _tl(lng - 105.0, lat - 35.0)
    dlng = _tg(lng - 105.0, lat - 35.0)
    rad = lat / 180.0 * math.pi
    magic = 1 - _EE * math.sin(rad) ** 2
    sq = math.sqrt(magic)
    dlat = (dlat * 180.0) / ((_A * (1 - _EE)) / (magic * sq) * math.pi)
    dlng = (dlng * 180.0) / (_A / sq * math.cos(rad) * math.pi)
    return lng + dlng, lat + dlat


def gcj2wgs(lng, lat):
    wlng, wlat = lng, lat
    for _ in range(4):
        glng, glat = wgs2gcj(wlng, wlat)
        wlng -= glng - lng
        wlat -= glat - lat
    return wlng, wlat


# ────────────────────────── 球面几何 ──────────────────────────
R_EARTH = 6371008.8


def haversine(lat1, lng1, lat2, lng2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R_EARTH * math.asin(math.sqrt(a))


def advance(lat, lng, bearing_deg, dist_m):
    br = math.radians(bearing_deg)
    p1 = math.radians(lat)
    l1 = math.radians(lng)
    p2 = math.asin(math.sin(p1) * math.cos(dist_m / R_EARTH)
                   + math.cos(p1) * math.sin(dist_m / R_EARTH) * math.cos(br))
    l2 = l1 + math.atan2(math.sin(br) * math.sin(dist_m / R_EARTH) * math.cos(p1),
                         math.cos(dist_m / R_EARTH) - math.sin(p1) * math.sin(p2))
    return math.degrees(p2), (math.degrees(l2) + 540.0) % 360.0 - 180.0


# ────────────────────────── 生成 ──────────────────────────
def gen_free(lat0, lng0, target_m, base_v, rng, alt0):
    """自由跑步：直行段 + 随机转弯 + 红绿灯停顿。"""
    lat, lng = lat0, lng0
    bearing = rng.uniform(0.0, 360.0)
    t = 0.0
    dist = 0.0
    pts = []
    seg_left = rng.uniform(120.0, 320.0)
    turn_rate = 0.0
    turn_left = 0.0
    stop_left = 0.0

    while dist < target_m:
        # 红绿灯 / 系鞋带停顿
        if stop_left <= 0.0 and seg_left < 200.0 and rng.random() < 0.0035:
            stop_left = rng.uniform(3.0, 22.0)
        if stop_left > 0.0:
            v = rng.uniform(0.0, 0.35)
            stop_left -= 1.0
        else:
            # 配速漂移（慢波）+ 逐秒抖动（对数正态，右偏，符合真实步频误差）
            v = base_v * (1.0 + 0.055 * math.sin(t / 95.0) + 0.030 * math.sin(t / 23.0))
            v *= math.exp(rng.gauss(0.0, 0.035))
            v = max(1.05, min(5.2, v))

        # 转弯：进弯减速 18%
        if turn_rate == 0.0 and seg_left <= 0.0:
            direction = rng.choice((-1.0, 1.0))
            turn_rate = direction * rng.uniform(6.0, 26.0)
            turn_left = rng.uniform(8.0, 88.0)
            seg_left = rng.uniform(110.0, 420.0)
        if turn_rate != 0.0:
            step = turn_rate
            if abs(step) > abs(turn_left):
                step = math.copysign(abs(turn_left), turn_rate)
            bearing = (bearing + step) % 360.0
            turn_left -= abs(step)
            v *= 0.82
            if abs(turn_left) < 1e-6:
                turn_rate = 0.0

        lat, lng = advance(lat, lng, bearing, v)
        dist += v
        seg_left -= v
        t += 1.0
        pts.append(_mk(lat, lng, v, bearing, t, dist, rng, alt0, jitter_m=3.0))
    return pts


def gen_loop(lat0, lng0, target_m, base_v, rng, alt0, radius=36.5):
    """操场绕圈：标准 400 m 跑道近似（半圆半径 36.5 m + 直道 84.39 m）。"""
    straight = 84.39
    curve_len = math.pi * radius
    lap = 2 * straight + 2 * curve_len if radius != 36.5 else 400.0
    lat, lng = lat0, lng0
    # 从直道起点出发，朝 +Y
    bearing = 0.0
    t = 0.0
    dist = 0.0
    s = 0.0
    pts = []
    while dist < target_m:
        v = base_v * (1.0 + 0.045 * math.sin(t / 80.0)) * math.exp(rng.gauss(0.0, 0.028))
        v = max(1.4, min(4.8, v))
        s_new = s + v
        # 按跑道参数化重算 bearing
        seg = s_new % lap
        if seg < straight:
            bearing = 0.0
        elif seg < straight + curve_len:
            bearing = (seg - straight) / curve_len * 180.0
        elif seg < 2 * straight + curve_len:
            bearing = 180.0
        else:
            bearing = 180.0 + (seg - 2 * straight - curve_len) / curve_len * 180.0
        # 实际位移按当前位置到下一位置，方向取参数化方位
        lat, lng = advance(lat, lng, bearing, v)
        s = s_new
        dist += v
        t += 1.0
        pts.append(_mk(lat, lng, v, bearing, t, dist, rng, alt0, jitter_m=2.2))
    return pts


def _mk(lat, lng, v, bearing, t, dist, rng, alt0, jitter_m):
    nlat = lat + rng.gauss(0.0, jitter_m) / 111320.0
    nlng = lng + rng.gauss(0.0, jitter_m) / (111320.0 * math.cos(math.radians(lat)) + 1e-9)
    return {
        "t": round(t, 1),
        "lat": round(nlat, 7),
        "lng": round(nlng, 7),
        "speed": round(max(0.0, v + rng.gauss(0.0, 0.05)), 2),
        "bearing": round(bearing % 360.0, 1),
        "accuracy": round(min(18.0, abs(rng.gauss(6.5, 2.2)) + 2.5), 1),
        "altitude": round(alt0 + 1.6 * math.sin(t / 130.0) + rng.gauss(0.0, 0.5), 1),
        "dist_cum": round(dist, 1),
    }


# ────────────────────────── 输出格式化 ──────────────────────────
def fmt_track(pts):
    return {"count": len(pts), "points": pts}


def fmt_frida(pts, speed_scale=1.0):
    """给 hook_loc.js 用：dt 为相对秒数，脚本按墙钟推进。"""
    out = []
    for i, p in enumerate(pts):
        dt = 1.0 * speed_scale if i else 0.0
        out.append({
            "dt": dt,
            "lat": p["lat"],
            "lng": p["lng"],
            "speed": p["speed"],
            "bearing": p["bearing"],
            "accuracy": p["accuracy"],
            "altitude": p["altitude"],
        })
    return out


def fmt_replay(pts, speed_scale=1.0, t0_ms=0):
    """给 replay.py 用：ts 毫秒时间轴 + 累计里程，方便对齐后端字段。"""
    out = []
    acc_ms = t0_ms
    for p in pts:
        out.append({
            "ts": int(acc_ms),
            "lat": p["lat"],
            "lng": p["lng"],
            "speed": p["speed"],
            "bearing": p["bearing"],
            "accuracy": p["accuracy"],
            "altitude": p["altitude"],
            "dist_cum": p["dist_cum"],
        })
        acc_ms += int(1000 * speed_scale)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="校园跑轨迹生成器")
    ap.add_argument("--lat", type=float, required=True, help="起点纬度")
    ap.add_argument("--lng", type=float, required=True, help="起点经度")
    ap.add_argument("--crs", choices=("gcj", "wgs"), default="gcj",
                    help="输入坐标所属坐标系，默认 gcj（小程序原生）")
    ap.add_argument("--km", type=float, default=3.0)
    ap.add_argument("--pace", type=float, default=6.0, help="min/km")
    ap.add_argument("--alt", type=float, default=22.0, help="基准海拔 m")
    ap.add_argument("--loop", action="store_true", help="操场绕圈模式")
    ap.add_argument("--radius", type=float, default=36.5, help="绕圈半径 m")
    ap.add_argument("--speed-scale", type=float, default=1.0,
                    help="时间压缩倍数（<1 加快，>1 放慢）；真实回放用 1.0")
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--format", choices=("track", "frida", "replay"), default="track")
    ap.add_argument("-o", "--out", default="-")
    a = ap.parse_args(argv)

    lat0, lng0 = a.lat, a.lng
    if a.crs == "wgs":
        lng0, lat0 = wgs2gcj(a.lng, a.lat)

    rng = random.Random(a.seed)
    base_v = 1000.0 / (a.pace * 60.0)
    target_m = a.km * 1000.0

    if a.loop:
        pts = gen_loop(lat0, lng0, target_m, base_v, rng, a.alt, a.radius)
    else:
        pts = gen_free(lat0, lng0, target_m, base_v, rng, a.alt)

    # 里程收尾：最后一点按比例微调，避免明显超出
    if a.format == "track":
        payload = fmt_track(pts)
    elif a.format == "frida":
        payload = fmt_frida(pts, a.speed_scale)
    else:
        payload = fmt_replay(pts, a.speed_scale)

    text = json.dumps(payload, ensure_ascii=False, indent=1)
    if a.out == "-":
        sys.stdout.write(text + "\n")
    else:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(text + "\n")
        real_m = pts[-1]["dist_cum"] if pts else 0.0
        dur = pts[-1]["t"] if pts else 0.0
        v = (real_m / dur) if dur else 0.0
        pace = (1000.0 / v / 60.0) if v else 0.0
        sys.stderr.write(
            "written %s | 点数 %d | %.0f m | %.1f 分 | 均速 %.2f m/s | 均配 %d'%02d\"/km\n"
            % (a.out, len(pts), real_m, dur / 60.0, v,
               int(pace), int((pace % 1) * 60)))


if __name__ == "__main__":
    main()
