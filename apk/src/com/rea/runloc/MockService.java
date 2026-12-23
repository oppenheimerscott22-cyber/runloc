package com.rea.runloc;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.location.Criteria;
import android.location.Location;
import android.location.LocationManager;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.os.PowerManager;
import android.os.SystemClock;

/**
 * MockService —— 前台服务，向系统注册 test provider 并持续推送伪造定位。
 *
 * 原理：LocationManager.addTestProvider 需要应用被授予 android:mock_location AppOps
 *      （开发者选项 → 模拟位置信息应用）。授权后 setTestProviderLocation 会顶替该 provider
 *      的真实取值，全系统所有请求该 provider 的应用（含微信小程序宿主）都会拿到假坐标。
 *
 * provider 覆盖：gps / network / fused / passive（fused 在部分 ROM 上不可注册，失败即跳过）
 */
public class MockService extends Service {

    public static final String ACTION_START = "com.rea.runloc.START";
    public static final String ACTION_STOP = "com.rea.runloc.STOP";

    public static final String EX_LAT = "lat";
    public static final String EX_LNG = "lng";
    public static final String EX_KM = "km";
    public static final String EX_PACE = "pace";
    public static final String EX_LOOP = "loop";

    public static volatile boolean RUNNING = false;
    public static volatile double CUR_LAT = 0;
    public static volatile double CUR_LNG = 0;
    public static volatile double CUR_DIST = 0;
    public static volatile double CUR_SPEED = 0;

    private static final String[] PROVIDERS = {"gps", "network", "fused", "passive"};
    private static final int TICK_MS = 1000;

    private LocationManager lm;
    private TrackEngine engine;
    private PowerManager.WakeLock wl;
    private final Handler h = new Handler(Looper.getMainLooper());
    private volatile boolean provReady = false;

    private final Runnable tick = new Runnable() {
        @Override public void run() {
            try {
                push();
            } catch (Throwable t) {
                // provider 被系统回收，重挂一次
                try { setupProviders(); } catch (Throwable ignore) {}
            }
            h.postDelayed(this, TICK_MS);
        }
    };

    @Override public IBinder onBind(Intent intent) { return null; }

    @Override public int onStartCommand(Intent intent, int flags, int startId) {
        if (intent != null && ACTION_STOP.equals(intent.getAction())) {
            stopSelf();
            return START_NOT_STICKY;
        }

        double lat = intent != null ? intent.getDoubleExtra(EX_LAT, 23.144281) : 23.144281;
        double lng = intent != null ? intent.getDoubleExtra(EX_LNG, 113.046858) : 113.046858;
        double km = intent != null ? intent.getDoubleExtra(EX_KM, 3.0) : 3.0;
        double pace = intent != null ? intent.getDoubleExtra(EX_PACE, 6.0) : 6.0;
        boolean loop = intent != null && intent.getBooleanExtra(EX_LOOP, false);

        startForeground(1, buildNotification());

        PowerManager pm = (PowerManager) getSystemService(Context.POWER_SERVICE);
        wl = pm.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "runloc:engine");
        wl.setReferenceCounted(false);
        try { wl.acquire(); } catch (Throwable ignore) {}

        lm = (LocationManager) getSystemService(Context.LOCATION_SERVICE);
        setupProviders();

        engine = new TrackEngine(lat, lng, km, pace, loop, 36.5);
        RUNNING = true;

        h.removeCallbacks(tick);
        h.post(tick);
        return START_NOT_STICKY;
    }

    private void setupProviders() {
        boolean any = false;
        for (String p : PROVIDERS) {
            try { lm.removeTestProvider(p); } catch (Throwable ignore) {}
            try {
                lm.addTestProvider(p,
                        false,   // requiresNetwork
                        false,   // requiresSatellite
                        false,   // requiresCell
                        false,   // hasMonetaryCost
                        true,    // supportsAltitude
                        true,    // supportsSpeed
                        true,    // supportsBearing
                        Criteria.POWER_LOW,
                        Criteria.ACCURACY_FINE);
                any = true;
            } catch (Throwable ignore) {}
            try {
                lm.setTestProviderEnabled(p, true);
                any = true;
            } catch (Throwable ignore) {}
        }

        // 卫星数（部分应用读 GnssStatus；test provider 的 status 里带 satellites 有助通过粗检）
        try {
            Bundle b = new Bundle();
            b.putInt("satellites", 14);
            lm.setTestProviderStatus("gps", LocationProviderAvailable(), b, System.currentTimeMillis());
        } catch (Throwable ignore) {}

        provReady = any;
    }

    private static int LocationProviderAvailable() {
        return android.location.LocationProvider.AVAILABLE;
    }

    private void push() {
        if (engine == null) return;
        TrackEngine.Pos p = engine.step(TICK_MS / 1000.0);
        CUR_LAT = p.lat;
        CUR_LNG = p.lng;
        CUR_DIST = p.dist;
        CUR_SPEED = p.speed;
        // 每秒记一次最后位置：重启后从这里续跑，避免跳回输入框旧坐标（几百米跳变）
        try {
            getSharedPreferences("runloc", MODE_PRIVATE).edit()
                    .putString("lastLat", String.format(java.util.Locale.US, "%.6f", p.lat))
                    .putString("lastLng", String.format(java.util.Locale.US, "%.6f", p.lng))
                    .apply();
        } catch (Throwable ignore) {}

        long now = System.currentTimeMillis();
        long elapsed = SystemClock.elapsedRealtimeNanos();

        for (String name : PROVIDERS) {
            Location l = new Location(name);
            l.setLatitude(p.lat);
            l.setLongitude(p.lng);
            l.setAccuracy((float) p.accuracy);
            l.setSpeed((float) p.speed);
            l.setBearing((float) (p.bearing % 360.0));
            l.setAltitude(p.altitude);
            l.setTime(now);
            try { l.setElapsedRealtimeNanos(elapsed); } catch (Throwable ignore) {}
            if (Build.VERSION.SDK_INT >= 26) {
                try { l.setVerticalAccuracyMeters(3.0f); } catch (Throwable ignore) {}
                try { l.setSpeedAccuracyMetersPerSecond(0.35f); } catch (Throwable ignore) {}
                try { l.setBearingAccuracyDegrees(6.0f); } catch (Throwable ignore) {}
            }
            try { lm.setTestProviderLocation(name, l); } catch (Throwable ignore) {}
        }
    }

    private Notification buildNotification() {
        final String ch = "runloc";
        NotificationManager nm = (NotificationManager) getSystemService(Context.NOTIFICATION_SERVICE);
        if (Build.VERSION.SDK_INT >= 26) {
            NotificationChannel c = new NotificationChannel(ch, "运行状态", NotificationManager.IMPORTANCE_LOW);
            c.setShowBadge(false);
            nm.createNotificationChannel(c);
        }

        Intent i = new Intent(this, MainActivity.class);
        int fl = (Build.VERSION.SDK_INT >= 23)
                ? PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE
                : PendingIntent.FLAG_UPDATE_CURRENT;
        PendingIntent pi = PendingIntent.getActivity(this, 0, i, fl);

        Notification.Builder b = (Build.VERSION.SDK_INT >= 26)
                ? new Notification.Builder(this, ch)
                : new Notification.Builder(this);
        b.setContentTitle(getString(R.string.notif_title))
                .setContentText(getString(R.string.notif_text))
                .setSmallIcon(android.R.drawable.ic_menu_mylocation)
                .setOngoing(true)
                .setContentIntent(pi);
        return b.build();
    }

    @Override public void onDestroy() {
        RUNNING = false;
        h.removeCallbacks(tick);
        if (lm != null) {
            for (String p : PROVIDERS) {
                try { lm.setTestProviderEnabled(p, false); } catch (Throwable ignore) {}
                try { lm.removeTestProvider(p); } catch (Throwable ignore) {}
            }
        }
        if (wl != null && wl.isHeld()) {
            try { wl.release(); } catch (Throwable ignore) {}
        }
        try { stopForeground(true); } catch (Throwable ignore) {}
        super.onDestroy();
    }
}
