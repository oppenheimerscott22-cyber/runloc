package com.rea.runloc;

import android.Manifest;
import android.app.Activity;
import android.app.AppOpsManager;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.graphics.Typeface;
import android.location.Location;
import android.location.LocationManager;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.Process;
import android.provider.Settings;
import android.text.InputType;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

public class MainActivity extends Activity {

    private static final int REQ_PERM = 2001;
    private static final String[] PROVIDERS = {"gps", "network", "fused", "passive"};

    private EditText etLat, etLng, etKm, etPace;
    private CheckBox cbLoop;
    private TextView tvStatus, tvLive;
    private Button btnStart;
    private SharedPreferences sp;

    private final Handler h = new Handler(Looper.getMainLooper());
    private final Runnable refresh = new Runnable() {
        @Override public void run() {
            updateLive();
            h.postDelayed(this, 400);
        }
    };

    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        sp = getSharedPreferences("runloc", MODE_PRIVATE);
        setContentView(buildUi());
        cleanupStaleProviders();
        requestPerms();
        refreshStatus();
        h.post(refresh);
    }

    @Override protected void onResume() {
        super.onResume();
        refreshStatus();
        // 续跑：服务没在跑时，把起点自动填成上一次推送的最后一个点
        if (!MockService.RUNNING) {
            String lla = sp.getString("lastLat", null);
            String llo = sp.getString("lastLng", null);
            if (lla != null && llo != null && etLat != null && etLng != null) {
                etLat.setText(lla);
                etLng.setText(llo);
            }
        }
    }

    @Override protected void onPause() {
        super.onPause();
        savePrefs();
    }

    @Override protected void onDestroy() {
        h.removeCallbacks(refresh);
        super.onDestroy();
    }

    /* ══════════════════ UI ══════════════════ */

    private int dp(float v) {
        return (int) (v * getResources().getDisplayMetrics().density + 0.5f);
    }

    private LinearLayout.LayoutParams lp(int l, int t, int r, int b) {
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        p.leftMargin = dp(l);
        p.topMargin = dp(t);
        p.rightMargin = dp(r);
        p.bottomMargin = dp(b);
        return p;
    }

    private View buildUi() {
        ScrollView sc = new ScrollView(this);
        sc.setFillViewport(true);
        sc.setBackgroundColor(Color.parseColor("#F2F5F9"));

        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        int pad = dp(18);
        root.setPadding(pad, pad, pad, pad);
        sc.addView(root, new ViewGroup.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));

        TextView title = new TextView(this);
        title.setText(getString(R.string.title));
        title.setTextSize(22f);
        title.setTypeface(Typeface.DEFAULT_BOLD);
        title.setTextColor(Color.parseColor("#16202B"));
        root.addView(title, lp(0, 0, 0, 10));

        tvStatus = new TextView(this);
        tvStatus.setTextSize(13f);
        tvStatus.setLineSpacing(dp(3), 1f);
        tvStatus.setPadding(dp(12), dp(10), dp(12), dp(10));
        tvStatus.setBackgroundColor(Color.parseColor("#E7EDF5"));
        root.addView(tvStatus, lp(0, 0, 0, 14));

        etLat = numField(getString(R.string.hint_lat), sp.getString("lat", "23.144281"));
        etLng = numField(getString(R.string.hint_lng), sp.getString("lng", "113.046858"));
        etKm = numField(getString(R.string.hint_km), sp.getString("km", "3.0"));
        etPace = numField(getString(R.string.hint_pace), sp.getString("pace", "6.0"));

        root.addView(etLat, lp(0, 0, 0, 8));
        root.addView(etLng, lp(0, 0, 0, 8));
        root.addView(etKm, lp(0, 0, 0, 8));
        root.addView(etPace, lp(0, 0, 0, 10));

        cbLoop = new CheckBox(this);
        cbLoop.setText(getString(R.string.loop));
        cbLoop.setTextSize(14f);
        cbLoop.setTextColor(Color.parseColor("#16202B"));
        cbLoop.setChecked(sp.getBoolean("loop", false));
        root.addView(cbLoop, lp(0, 0, 0, 12));

        LinearLayout rowBtn = new LinearLayout(this);
        rowBtn.setOrientation(LinearLayout.HORIZONTAL);

        btnStart = new Button(this);
        btnStart.setText(getString(R.string.btn_start));
        btnStart.setAllCaps(false);
        btnStart.setTextSize(18f);
        btnStart.setTextColor(Color.WHITE);
        btnStart.setBackgroundColor(Color.parseColor("#1E88E5"));
        btnStart.setOnClickListener(new View.OnClickListener() {
            @Override public void onClick(View v) { doStart(); }
        });

        Button btnStop = new Button(this);
        btnStop.setText(getString(R.string.btn_stop));
        btnStop.setAllCaps(false);
        btnStop.setTextSize(18f);
        btnStop.setTextColor(Color.WHITE);
        btnStop.setBackgroundColor(Color.parseColor("#E53935"));
        btnStop.setOnClickListener(new View.OnClickListener() {
            @Override public void onClick(View v) { doStop(); }
        });

        LinearLayout.LayoutParams w1 = new LinearLayout.LayoutParams(0, dp(56), 1f);
        w1.rightMargin = dp(10);
        LinearLayout.LayoutParams w2 = new LinearLayout.LayoutParams(0, dp(56), 1f);
        rowBtn.addView(btnStart, w1);
        rowBtn.addView(btnStop, w2);
        root.addView(rowBtn, lp(0, 0, 0, 10));

        LinearLayout.LayoutParams rowLp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, dp(46));
        rowLp.bottomMargin = dp(10);

        Button btnHere = new Button(this);
        btnHere.setText(getString(R.string.btn_here));
        btnHere.setAllCaps(false);
        btnHere.setTextSize(13f);
        btnHere.setOnClickListener(new View.OnClickListener() {
            @Override public void onClick(View v) { useCurrentLocation(); }
        });
        root.addView(btnHere, rowLp);

        Button btnDev = new Button(this);
        btnDev.setText(getString(R.string.btn_dev));
        btnDev.setAllCaps(false);
        btnDev.setTextSize(13f);
        btnDev.setOnClickListener(new View.OnClickListener() {
            @Override public void onClick(View v) {
                try {
                    startActivity(new Intent(Settings.ACTION_APPLICATION_DEVELOPMENT_SETTINGS));
                } catch (Throwable t) {
                    try { startActivity(new Intent(Settings.ACTION_SETTINGS)); } catch (Throwable t2) {}
                }
            }
        });
        root.addView(btnDev, rowLp);

        tvLive = new TextView(this);
        tvLive.setTextSize(12f);
        tvLive.setLineSpacing(dp(4), 1f);
        tvLive.setTextColor(Color.parseColor("#6B7280"));
        tvLive.setGravity(Gravity.START);
        root.addView(tvLive, lp(0, 4, 0, 0));

        return sc;
    }

    private EditText numField(String hint, String def) {
        EditText e = new EditText(this);
        e.setHint(hint);
        e.setText(def);
        e.setTextSize(15f);
        e.setSingleLine(true);
        e.setInputType(InputType.TYPE_CLASS_NUMBER
                | InputType.TYPE_NUMBER_FLAG_DECIMAL
                | InputType.TYPE_NUMBER_FLAG_SIGNED);
        e.setPadding(dp(14), dp(10), dp(14), dp(10));
        e.setBackgroundColor(Color.WHITE);
        return e;
    }

    /* ══════════════════ 权限 / 状态 ══════════════════ */

    private boolean hasLocationPerm() {
        return checkSelfPermission(Manifest.permission.ACCESS_FINE_LOCATION)
                == PackageManager.PERMISSION_GRANTED;
    }

    private void requestPerms() {
        if (!hasLocationPerm()) {
            requestPermissions(new String[]{
                    Manifest.permission.ACCESS_FINE_LOCATION,
                    Manifest.permission.ACCESS_COARSE_LOCATION}, REQ_PERM);
        }
        if (Build.VERSION.SDK_INT >= 33) {
            if (checkSelfPermission("android.permission.POST_NOTIFICATIONS")
                    != PackageManager.PERMISSION_GRANTED) {
                try {
                    requestPermissions(new String[]{"android.permission.POST_NOTIFICATIONS"}, REQ_PERM + 1);
                } catch (Throwable ignore) {}
            }
        }
    }

    private boolean hasMockOp() {
        try {
            AppOpsManager aom = (AppOpsManager) getSystemService(Context.APP_OPS_SERVICE);
            String op = "android:mock_location";
            int mode;
            if (Build.VERSION.SDK_INT >= 29) {
                mode = aom.unsafeCheckOpNoThrow(op, Process.myUid(), getPackageName());
            } else {
                mode = aom.checkOpNoThrow(op, Process.myUid(), getPackageName());
            }
            return mode == AppOpsManager.MODE_ALLOWED;
        } catch (Throwable t) {
            return false;
        }
    }

    /** 上次进程被系统杀掉时 test provider 可能残留，导致真实 GPS 失效。启动时清一次。 */
    private void cleanupStaleProviders() {
        if (MockService.RUNNING) return;
        try {
            LocationManager lm = (LocationManager) getSystemService(Context.LOCATION_SERVICE);
            for (String p : PROVIDERS) {
                try { lm.setTestProviderEnabled(p, false); } catch (Throwable ignore) {}
                try { lm.removeTestProvider(p); } catch (Throwable ignore) {}
            }
        } catch (Throwable ignore) {}
    }

    private void refreshStatus() {
        if (tvStatus == null) return;
        if (!hasLocationPerm()) {
            tvStatus.setText(getString(R.string.st_no_perm));
            tvStatus.setTextColor(Color.parseColor("#B71C1C"));
            return;
        }
        if (!hasMockOp()) {
            tvStatus.setText(getString(R.string.st_no_mock));
            tvStatus.setTextColor(Color.parseColor("#B71C1C"));
            return;
        }
        if (MockService.RUNNING) {
            tvStatus.setText(getString(R.string.st_run));
            tvStatus.setTextColor(Color.parseColor("#0D47A1"));
            return;
        }
        tvStatus.setText(getString(R.string.st_ok));
        tvStatus.setTextColor(Color.parseColor("#1B5E20"));
    }

    private void updateLive() {
        if (tvLive == null) return;
        refreshStatus();
        if (!MockService.RUNNING) {
            tvLive.setText("");
            return;
        }
        tvLive.setText(String.format(
                "lat %.6f    lng %.6f\nspeed %.2f m/s    dist %.0f m",
                MockService.CUR_LAT, MockService.CUR_LNG,
                MockService.CUR_SPEED, MockService.CUR_DIST));
    }

    /* ══════════════════ 动作 ══════════════════ */

    private double num(EditText e, double def) {
        try {
            return Double.parseDouble(e.getText().toString().trim());
        } catch (Throwable t) {
            return def;
        }
    }

    private void savePrefs() {
        try {
            sp.edit()
                    .putString("lat", etLat.getText().toString())
                    .putString("lng", etLng.getText().toString())
                    .putString("km", etKm.getText().toString())
                    .putString("pace", etPace.getText().toString())
                    .putBoolean("loop", cbLoop.isChecked())
                    .apply();
        } catch (Throwable ignore) {}
    }

    private void useCurrentLocation() {
        try {
            LocationManager lm = (LocationManager) getSystemService(Context.LOCATION_SERVICE);
            Location best = null;
            for (String p : new String[]{LocationManager.GPS_PROVIDER, LocationManager.NETWORK_PROVIDER}) {
                try {
                    Location l = lm.getLastKnownLocation(p);
                    if (l != null && (best == null || l.getTime() > best.getTime())) best = l;
                } catch (Throwable ignore) {}
            }
            if (best == null) {
                Toast.makeText(this, "暂无已知位置，请手动填", Toast.LENGTH_SHORT).show();
                return;
            }
            etLat.setText(String.format("%.6f", best.getLatitude()));
            etLng.setText(String.format("%.6f", best.getLongitude()));
            Toast.makeText(this, String.format("%.5f, %.5f", best.getLatitude(), best.getLongitude()),
                    Toast.LENGTH_SHORT).show();
        } catch (Throwable t) {
            Toast.makeText(this, "" + t, Toast.LENGTH_SHORT).show();
        }
    }

    private void doStart() {
        if (!hasLocationPerm()) {
            Toast.makeText(this, getString(R.string.st_no_perm), Toast.LENGTH_LONG).show();
            requestPerms();
            return;
        }
        if (!hasMockOp()) {
            Toast.makeText(this, getString(R.string.st_no_mock), Toast.LENGTH_LONG).show();
            try {
                startActivity(new Intent(Settings.ACTION_APPLICATION_DEVELOPMENT_SETTINGS));
            } catch (Throwable ignore) {}
            return;
        }

        double lat = num(etLat, 0);
        double lng = num(etLng, 0);
        if (Math.abs(lat) < 0.5 || Math.abs(lat) > 90 || Math.abs(lng) > 180) {
            Toast.makeText(this, getString(R.string.warn_latlng), Toast.LENGTH_SHORT).show();
            return;
        }
        double km = num(etKm, 3.0);
        double pace = num(etPace, 6.0);
        if (km <= 0 || pace <= 0) {
            Toast.makeText(this, getString(R.string.warn_km), Toast.LENGTH_SHORT).show();
            return;
        }

        savePrefs();

        Intent i = new Intent(this, MockService.class);
        i.setAction(MockService.ACTION_START);
        i.putExtra(MockService.EX_LAT, lat);
        i.putExtra(MockService.EX_LNG, lng);
        i.putExtra(MockService.EX_KM, km);
        i.putExtra(MockService.EX_PACE, pace);
        i.putExtra(MockService.EX_LOOP, cbLoop.isChecked());
        if (Build.VERSION.SDK_INT >= 26) {
            startForegroundService(i);
        } else {
            startService(i);
        }
        Toast.makeText(this, getString(R.string.st_run), Toast.LENGTH_SHORT).show();
    }

    private void doStop() {
        try { stopService(new Intent(this, MockService.class)); } catch (Throwable ignore) {}
        // Service.onDestroy 是异步的，等它把 RUNNING 置 false 后再兜底清一次
        h.postDelayed(new Runnable() {
            @Override public void run() { cleanupStaleProviders(); }
        }, 800);
        Toast.makeText(this, "stopped", Toast.LENGTH_SHORT).show();
    }
}
