package com.rea.runloc;

import java.util.Random;

/**
 * 轨迹引擎 v1.5 —— 平滑版。
 *
 * 相对 v1.4 改动（针对「定位乱跳 / 跨度太大」）：
 *   1. 噪声不再写回状态：位置积分用无噪坐标（x,y 米），白噪只加在输出那一帧上，
 *      σ=0.35 m。旧版把 1.5~2.2 m 的高斯噪声累进 lat/lng，每秒一次随机游走，
 *      2 分钟后标准差 30~50 m，点会飘出跑道。
 *   2. 绕圈模式改成严格的圆形几何（半径 radius），一圈首尾闭合，不会漂。
 *   3. 步长稳定：速度 2.2~2.7 m/s，逐秒只 ±3%，转弯 0.3~1.2°/s，不再出现急弯。
 *   4. accuracy 3.5~8 m，altitude 有缓变，speed/bearing 与位移一致。
 */
public class TrackEngine {

    public static final class Pos {
        public double lat, lng, speed, bearing, accuracy, altitude, dist;
    }

    private final double lat0, lng0;
    private final double targetM;
    private final double baseV;
    private final double radius;
    private final boolean loop;
    private final Random rng = new Random();

    // 无噪状态（米，东 x / 北 y），相对起点 (lat0,lng0)
    private double x = 0.0, y = 0.0;
    private double theta = 0.0;        // 绕圈角度
    private double bearing;            // 度，0=北
    private double turnRate = 0.0;     // 度/秒
    private double turnLeft = 0.0;     // 秒
    private double speed = 0.0;
    private double dist = 0.0;
    private double t = 0.0;

    public TrackEngine(double lat, double lng, double km, double paceMin, boolean loop, double radius) {
        this.lat0 = lat;
        this.lng0 = lng;
        this.targetM = Math.max(100.0, km * 1000.0);
        this.baseV = 1000.0 / (Math.max(3.0, paceMin) * 60.0);
        this.loop = loop;
        this.radius = (radius > 10.0 ? radius : 36.5);
        this.bearing = 90.0;
    }

    public static double[] advance(double lat, double lng, double brgDeg, double distM) {
        final double R = 6371008.8;
        double br = Math.toRadians(brgDeg);
        double p1 = Math.toRadians(lat), l1 = Math.toRadians(lng);
        double p2 = Math.asin(Math.sin(p1) * Math.cos(distM / R)
                + Math.cos(p1) * Math.sin(distM / R) * Math.cos(br));
        double l2 = l1 + Math.atan2(Math.sin(br) * Math.sin(distM / R) * Math.cos(p1),
                Math.cos(distM / R) - Math.sin(p1) * Math.sin(p2));
        double lon = (Math.toDegrees(l2) + 540.0) % 360.0 - 180.0;
        return new double[]{Math.toDegrees(p2), lon};
    }

    public Pos step(double dt) {
        if (dist >= targetM) {
            speed = 0.0;
            Pos p = out();
            p.speed = 0.0;
            return p;
        }
        if (loop) stepLoop(dt);
        else stepFree(dt);
        Pos p = out();
        p.dist = dist;
        return p;
    }

    /** 自由路线：慢速缓弯，步长稳定。 */
    private void stepFree(double dt) {
        double v = baseV * (1.0 + 0.030 * Math.sin(t / 95.0))
                * Math.exp(rng.nextGaussian() * 0.012);
        v = Math.max(1.6, Math.min(3.2, v));

        if (turnLeft <= 0.0) {
            double dir = rng.nextBoolean() ? 1.0 : -1.0;
            turnRate = dir * (0.3 + rng.nextDouble() * 0.9);   // 0.3~1.2 度/秒
            turnLeft = 10.0 + rng.nextDouble() * 30.0;          // 10~40 秒
        }
        bearing = (bearing + turnRate * dt + 720.0) % 360.0;
        turnLeft -= dt;

        double d = v * dt;
        double br = Math.toRadians(bearing);
        x += d * Math.sin(br);
        y += d * Math.cos(br);
        dist += d;
        t += dt;
        speed = v;
    }

    /** 绕圈：半径 radius 的正圆，theta 严格积分，闭合无漂移。 */
    private void stepLoop(double dt) {
        double v = baseV * (1.0 + 0.025 * Math.sin(t / 80.0));
        v = Math.max(1.8, Math.min(3.0, v));
        double d = v * dt;
        theta += d / radius;
        x = radius * Math.sin(theta);
        y = radius * Math.cos(theta);
        // 切线方向：dx/dθ = R cosθ, dy/dθ = -R sinθ
        double dx = Math.cos(theta);
        double dy = -Math.sin(theta);
        double deg = Math.toDegrees(Math.atan2(dx, dy));
        bearing = (deg + 360.0) % 360.0;
        dist += d;
        t += dt;
        speed = v;
    }

    private Pos out() {
        // 输出帧加小噪声，不写回状态
        double nx = rng.nextGaussian() * 0.35;
        double ny = rng.nextGaussian() * 0.35;
        Pos p = new Pos();
        p.lat = lat0 + (y + ny) / 111320.0;
        p.lng = lng0 + (x + nx) / (111320.0 * Math.cos(Math.toRadians(lat0)) + 1e-9);
        p.speed = speed;
        p.bearing = bearing;
        p.accuracy = Math.min(9.0, 4.0 + Math.abs(rng.nextGaussian()) * 1.5);
        p.altitude = 22.0 + 1.2 * Math.sin(t / 130.0) + rng.nextGaussian() * 0.3;
        p.dist = dist;
        return p;
    }

    public double progress() { return Math.min(1.0, dist / targetM); }
    public double totalM() { return targetM; }
    public double doneM() { return dist; }
    public boolean finished() { return dist >= targetM; }
    public double elapsed() { return t; }
}
