package com.rea.runloc;

import android.location.Criteria;
import android.location.GnssStatus;
import android.location.Location;
import android.location.LocationListener;
import android.location.LocationManager;
import android.os.Bundle;
import android.os.SystemClock;

import java.lang.reflect.Method;
import java.util.Random;

import de.robv.android.xposed.IXposedHookLoadPackage;
import de.robv.android.xposed.XC_MethodHook;
import de.robv.android.xposed.XC_MethodReplacement;
import de.robv.android.xposed.XposedBridge;
import de.robv.android.xposed.XposedHelpers;
import de.robv.android.xposed.callbacks.XC_LoadPackage;

/**
 * Hook.java —— LSPosed 全层劫持入口
 *
 * 作用域（LSPosed 里勾选）：
 *   com.tencent.mm             微信（小程序宿主的定位全部由它代理）
 *   com.huihai.touristrunning  汇海跑步 / 小海悦动 原生 App
 *
 * 覆盖层
 *   L1  android.location.Location           全部 getter + isMock / isFromMockProvider / distanceTo
 *   L2  android.location.LocationManager    getLastKnownLocation / getProviders / requestLocationUpdates
 *   L3  android.hardware.SystemSensorManager.dispatchSensorEvent  加速度计步频 + 计步器
 *   L4  android.location.GnssStatus         卫星数 / C/N0 / 方位 / 参与解算
 *   L5  android.location.GnssMeasurementsEvent  原始测量（返回空）
 *
 * 编译：见同目录 build.ps1（aapt2 + javac + d8 + apksigner）
 */
public class Hook implements IXposedHookLoadPackage {

    /* ═══════════ 可调参数 ═══════════ */
    static double START_LAT = 23.144281;   // GCJ-02
    static double START_LNG = 113.046858;
    static double BASE_PACE_MIN_PER_KM = 6.0;
    static double ACCURACY_M = 6.0;
    static double ALTITUDE_M = 22.0;
    static boolean FAKE_SENSORS = true;
    static boolean REPORT_MOCK = false;

    /* ═══════════ 运行时状态 ═══════════ */
    private static volatile double sLat = START_LAT;
    private static volatile double sLng = START_LNG;
    private static volatile double sSpeed = 1000.0 / (BASE_PACE_MIN_PER_KM * 60.0);
    private static volatile double sBearing = 47.0;
    private static volatile double sAlt = ALTITUDE_M;
    private static volatile double sAcc = ACCURACY_M;
    private static volatile long sLastTick = SystemClock.elapsedRealtime();
    private static volatile boolean sInited = false;
    private static volatile double sSteps = 0;      // 累计步数
    private static volatile double sStepPhase = 0;

    private static final Random RNG = new Random();
    private static final String PKG_MATCH[] = {
            "com.tencent.mm",
            "com.huihai.touristrunning",
    };

    @Override
    public void handleLoadPackage(XC_LoadPackage.LoadPackageParam lpparam) {
        if (lpparam == null || lpparam.packageName == null) return;
        boolean match = false;
        for (String p : PKG_MATCH) {
            if (p.equals(lpparam.packageName)) { match = true; break; }
        }
        if (!match && !lpparam.packageName.contains("huihai")) return;

        initOnce(lpparam.packageName);
        hookLocation();
        hookLocationManager(lpparam);
        hookSensors();
        hookGnss();
        XposedBridge.log("[runloc] armed in " + lpparam.packageName);
    }

    /* ═══════════ 轨迹推进 ═══════════ */
    private static synchronized void initOnce(String pkg) {
        if (sInited) return;
        sInited = true;
        sLastTick = SystemClock.elapsedRealtime();
        startTicker();
    }

    private static void startTicker() {
        Thread t = new Thread(new Runnable() {
            @Override public void run() {
                Random r = new Random();
                double segLeft = 160 + r.nextDouble() * 220;
                double turnRate = 0.0, turnLeft = 0.0;
                while (true) {
                    try { Thread.sleep(1000L); } catch (InterruptedException e) { return; }
                    double baseV = 1000.0 / (BASE_PACE_MIN_PER_KM * 60.0);
                    double v = baseV * (1.0 + 0.055 * Math.sin(SystemClock.elapsedRealtime() / 95000.0))
                             * Math.exp(r.nextGaussian() * 0.035);
                    v = Math.max(1.05, Math.min(5.2, v));

                    if (turnRate == 0.0 && segLeft <= 0.0) {
                        double dir = r.nextBoolean() ? 1.0 : -1.0;
                        turnRate = dir * (6.0 + r.nextDouble() * 20.0);
                        turnLeft = 8.0 + r.nextDouble() * 70.0;
                        segLeft = 110.0 + r.nextDouble() * 400.0;
                    }
                    if (turnRate != 0.0) {
                        double step = turnRate;
                        if (Math.abs(step) > Math.abs(turnLeft)) step = Math.signum(turnRate) * Math.abs(turnLeft);
                        sBearing = (sBearing + step + 360.0) % 360.0;
                        turnLeft -= Math.abs(step);
                        v *= 0.82;
                        if (Math.abs(turnLeft) < 1e-6) turnRate = 0.0;
                    }

                    double[] p = advance(sLat, sLng, sBearing, v);
                    sLat = p[0] + r.nextGaussian() * 1.5 / 111320.0;
                    sLng = p[1] + r.nextGaussian() * 1.5 / (111320.0 * Math.cos(Math.toRadians(p[0])) + 1e-9);
                    sSpeed = v;
                    sAcc = Math.min(18.0, Math.abs(r.nextGaussian() * 2.2) + 2.5);
                    sAlt = ALTITUDE_M + 1.6 * Math.sin(SystemClock.elapsedRealtime() / 130000.0) + r.nextGaussian() * 0.5;
                    segLeft -= v;
                    // 步频 170-186 spm
                    sSteps += (2.85 + 0.15 * Math.sin(SystemClock.elapsedRealtime() / 7000.0)) * 1.0;
                    sStepPhase += 2 * Math.PI * (2.85 + 0.15 * Math.sin(SystemClock.elapsedRealtime() / 7000.0)) * (1.0 / 1000.0 * 1000.0) / 1000.0;
                }
            }
        }, "runloc-ticker");
        t.setDaemon(true);
        t.start();
    }

    private static double[] advance(double lat, double lng, double brgDeg, double dist) {
        final double R = 6371008.8;
        double br = Math.toRadians(brgDeg);
        double p1 = Math.toRadians(lat), l1 = Math.toRadians(lng);
        double p2 = Math.asin(Math.sin(p1) * Math.cos(dist / R)
                + Math.cos(p1) * Math.sin(dist / R) * Math.cos(br));
        double l2 = l1 + Math.atan2(Math.sin(br) * Math.sin(dist / R) * Math.cos(p1),
                Math.cos(dist / R) - Math.sin(p1) * Math.sin(p2));
        double lon = (Math.toDegrees(l2) + 540.0) % 360.0 - 180.0;
        return new double[]{Math.toDegrees(p2), lon};
    }

    /* ═══════════ L1：Location getter ═══════════ */
    private static void hookLocation() {
        Class<?> c = Location.class;

        rep(c, "getLatitude",  new Object[]{},      new Provider() { public Object v() { return sLat; } });
        rep(c, "getLongitude", new Object[]{},      new Provider() { public Object v() { return sLng; } });
        rep(c, "getSpeed",     new Object[]{},      new Provider() { public Object v() { return (float) sSpeed; } });
        rep(c, "hasSpeed",     new Object[]{},      new Provider() { public Object v() { return true; } });
        rep(c, "getBearing",   new Object[]{},      new Provider() { public Object v() { return (float) sBearing; } });
        rep(c, "hasBearing",   new Object[]{},      new Provider() { public Object v() { return true; } });
        rep(c, "getAccuracy",  new Object[]{},      new Provider() { public Object v() { return (float) sAcc; } });
        rep(c, "hasAccuracy",  new Object[]{},      new Provider() { public Object v() { return true; } });
        rep(c, "getAltitude",  new Object[]{},      new Provider() { public Object v() { return sAlt; } });
        rep(c, "hasAltitude",  new Object[]{},      new Provider() { public Object v() { return true; } });
        rep(c, "getVerticalAccuracyMeters", new Object[]{}, new Provider() { public Object v() { return 3.0f; } });
        rep(c, "getSpeedAccuracyMetersPerSecond", new Object[]{}, new Provider() { public Object v() { return 0.35f; } });
        rep(c, "getBearingAccuracyDegrees", new Object[]{}, new Provider() { public Object v() { return 6.0f; } });
        rep(c, "getTime",      new Object[]{},      new Provider() { public Object v() { return System.currentTimeMillis(); } });
        rep(c, "getProvider",  new Object[]{},      new Provider() { public Object v() { return "gps"; } });
        rep(c, "getElapsedRealtimeNanos", new Object[]{}, new Provider() { public Object v() { return SystemClock.elapsedRealtimeNanos(); } });

        try {
            XposedHelpers.findAndHookMethod(c, "isFromMockProvider",
                    XC_MethodReplacement.returnConstant(Boolean.valueOf(REPORT_MOCK)));
        } catch (Throwable ignored) {}
        try {
            XposedHelpers.findAndHookMethod(c, "isMock",
                    XC_MethodReplacement.returnConstant(Boolean.valueOf(REPORT_MOCK)));
        } catch (Throwable ignored) {}

        try {
            XposedHelpers.findAndHookMethod(c, "distanceTo", Location.class, new XC_MethodHook() {
                @Override protected void beforeHookedMethod(MethodHookParam param) {
                    Location o = (Location) param.args[0];
                    double d = dist(sLat, sLng, o.getLatitude(), o.getLongitude());
                    param.setResult((float) d);
                }
            });
        } catch (Throwable ignored) {}
    }

    private static double dist(double a1, double o1, double a2, double o2) {
        final double R = 6371008.8;
        double r = Math.PI / 180;
        double dp = (a2 - a1) * r;
        double dl = (o2 - o1) * r;
        double s = Math.sin(dp / 2) * Math.sin(dp / 2)
                 + Math.cos(a1 * r) * Math.cos(a2 * r) * Math.sin(dl / 2) * Math.sin(dl / 2);
        return 2 * R * Math.asin(Math.sqrt(Math.min(1.0, s)));
    }

    private interface Provider { Object v(); }

    private static void rep(Class<?> c, String m, Object[] sig, final Provider p) {
        try {
            XposedHelpers.findAndHookMethod(c, m, appendHook(sig, new XC_MethodHook() {
                @Override protected void beforeHookedMethod(MethodHookParam param) {
                    param.setResult(p.v());
                }
            }));
        } catch (Throwable ignored) {}
    }

    private static Object[] appendHook(Object[] base, Object hook) {
        Object[] out = new Object[base.length + 1];
        System.arraycopy(base, 0, out, 0, base.length);
        out[base.length] = hook;
        return out;
    }

    /* ═══════════ L2：LocationManager ═══════════ */
    private static void hookLocationManager(XC_LoadPackage.LoadPackageParam lpparam) {
        try {
            XposedHelpers.findAndHookMethod(LocationManager.class, "getLastKnownLocation", String.class,
                    new XC_MethodHook() {
                        @Override protected void beforeHookedMethod(MethodHookParam param) {
                            param.setResult(buildLocation((String) param.args[0]));
                        }
                    });
        } catch (Throwable ignored) {}

        try {
            XposedHelpers.findAndHookMethod(LocationManager.class, "isProviderEnabled", String.class,
                    XC_MethodReplacement.returnConstant(Boolean.TRUE));
        } catch (Throwable ignored) {}

        try {
            XposedHelpers.findAndHookMethod(LocationManager.class, "getBestProvider", Criteria.class, boolean.class,
                    XC_MethodReplacement.returnConstant("gps"));
        } catch (Throwable ignored) {}

        for (Method m : LocationManager.class.getDeclaredMethods()) {
            if (!"requestLocationUpdates".equals(m.getName())) continue;
            Class<?>[] pts = m.getParameterTypes();
            boolean hasListener = false;
            for (Class<?> t : pts) {
                if (LocationListener.class.isAssignableFrom(t)) { hasListener = true; break; }
            }
            if (!hasListener) continue;
            try {
                XposedBridge.hookMethod(m, new XC_MethodHook() {
                    @Override protected void afterHookedMethod(MethodHookParam param) {
                        for (Object a : param.args) {
                            if (a instanceof LocationListener) {
                                final LocationListener lis = (LocationListener) a;
                                Thread t = new Thread(new Runnable() {
                                    @Override public void run() {
                                        while (true) {
                                            try { Thread.sleep(1000L); } catch (InterruptedException e) { return; }
                                            try {
                                                lis.onLocationChanged(buildLocation("gps"));
                                            } catch (Throwable e) { return; }
                                        }
                                    }
                                }, "runloc-push");
                                t.setDaemon(true);
                                t.start();
                                break;
                            }
                        }
                    }
                });
            } catch (Throwable ignored) {}
        }
    }

    private static Location buildLocation(String provider) {
        Location l = new Location(provider == null ? "gps" : provider);
        l.setLatitude(sLat);
        l.setLongitude(sLng);
        l.setSpeed((float) sSpeed);
        l.setBearing((float) sBearing);
        l.setAccuracy((float) sAcc);
        l.setAltitude(sAlt);
        l.setTime(System.currentTimeMillis());
        try { l.setElapsedRealtimeNanos(SystemClock.elapsedRealtimeNanos()); } catch (Throwable ignored) {}
        try { l.setVerticalAccuracyMeters(3.0f); } catch (Throwable ignored) {}
        try { l.setSpeedAccuracyMetersPerSecond(0.35f); } catch (Throwable ignored) {}
        try { l.setBearingAccuracyDegrees(6.0f); } catch (Throwable ignored) {}
        return l;
    }

    /* ═══════════ L3：传感器 ═══════════ */
    private static void hookSensors() {
        try {
            Class<?> ssm = XposedHelpers.findClass("android.hardware.SystemSensorManager", null);
            XposedBridge.hookAllMethods(ssm, "dispatchSensorEvent", new XC_MethodHook() {
                @Override protected void beforeHookedMethod(MethodHookParam param) {
                    try {
                        float[] v = (float[]) param.args[1];
                        if (v == null) return;
                        long ts = ((Long) param.args[3]) / 1000000L; // ms
                        if (v.length == 3) {
                            double t = ts / 1000.0;
                            double cad = 2.85 + 0.15 * Math.sin(t / 7.0);
                            double ph = 2 * Math.PI * cad * t;
                            double amp = 0.9 + 0.85 * Math.min(sSpeed / 3.2, 1.6);
                            // 加速度计：Z 轴带步频波形 + 重力
                            v[0] = (float) (0.55 * Math.sin(ph * 0.5 + 0.4));
                            v[1] = (float) (1.5 * Math.sin(ph));
                            v[2] = (float) (9.81 + amp * Math.sin(ph - 0.9));
                        } else if (v.length == 1) {
                            // 计步器 / 步检测器：累计值
                            v[0] = (float) sSteps;
                        }
                    } catch (Throwable ignored) {}
                }
            });
        } catch (Throwable e) {
            XposedBridge.log("[runloc] sensor hook failed: " + e);
        }
    }

    /* ═══════════ L4/L5：GNSS ═══════════ */
    private static void hookGnss() {
        try {
            XposedHelpers.findAndHookMethod(GnssStatus.class, "getSatelliteCount",
                    new XC_MethodHook() {
                        @Override protected void beforeHookedMethod(MethodHookParam param) {
                            param.setResult(14);
                        }
                    });
        } catch (Throwable ignored) {}
        try {
            XposedHelpers.findAndHookMethod(GnssStatus.class, "getUsedInFix", int.class,
                    new XC_MethodHook() {
                        @Override protected void beforeHookedMethod(MethodHookParam param) {
                            param.setResult(Boolean.TRUE);
                        }
                    });
        } catch (Throwable ignored) {}
        try {
            XposedHelpers.findAndHookMethod(GnssStatus.class, "getCn0DbHz", int.class,
                    new XC_MethodHook() {
                        @Override protected void beforeHookedMethod(MethodHookParam param) {
                            param.setResult(32.5f);
                        }
                    });
        } catch (Throwable ignored) {}
        try {
            XposedHelpers.findAndHookMethod(GnssStatus.class, "getAzimuthDegrees", int.class,
                    new XC_MethodHook() {
                        @Override protected void beforeHookedMethod(MethodHookParam param) {
                            param.setResult((float) (sBearing + (Integer) param.args[0] * 23.0 % 360.0));
                        }
                    });
        } catch (Throwable ignored) {}
        try {
            XposedHelpers.findAndHookMethod(GnssStatus.class, "getElevationDegrees", int.class,
                    new XC_MethodHook() {
                        @Override protected void beforeHookedMethod(MethodHookParam param) {
                            param.setResult(45.0f);
                        }
                    });
        } catch (Throwable ignored) {}
        try {
            XposedHelpers.findAndHookMethod(GnssStatus.class, "getConstellationType", int.class,
                    new XC_MethodHook() {
                        @Override protected void beforeHookedMethod(MethodHookParam param) {
                            param.setResult(GnssStatus.CONSTELLATION_GPS);
                        }
                    });
        } catch (Throwable ignored) {}
        try {
            XposedHelpers.findAndHookMethod(GnssStatus.class, "getSvid", int.class,
                    new XC_MethodHook() {
                        @Override protected void beforeHookedMethod(MethodHookParam param) {
                            param.setResult((Integer) param.args[0] + 1);
                        }
                    });
        } catch (Throwable ignored) {}
    }
}
