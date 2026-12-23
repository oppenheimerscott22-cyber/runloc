#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
net_tools.py —— 抓包 / 重放 二合一（抓包要 mitmproxy，重放只需标准库）

── 抓包 ───────────────────────────────────────────────────────────────
    mitmdump -p 8080 --set capdir=out/cap -s tools/net_tools.py
    手机/模拟器把代理指到 PC:8080，装 mitmproxy CA（Android 7+ 需装成系统证书，
    否则用 LSPosed 的 TrustMeAlready 把目标 App 的证书固定绕过）

    落盘结构：
      out/cap/<序号>_<method>_<host_path 净化>.json
      每份含：url / method / headers / req_body / status / resp_body / started_at / duration_ms

── 重放 ───────────────────────────────────────────────────────────────
    python tools/net_tools.py replay \
        --dir out/cap --track out/track_replay.json \
        --only "upload|record|run|track|sport|point" \
        --auth "Authorization: Bearer TOKEN" \
        --base "https://API_HOST"

    行为：
      1. 按文件名顺序读回已抓请求
      2. 每个请求体里自动找坐标字段（latitude/longitude/lat/lng/lon/gpsX/gpsY 等）
      3. 多点数组（points / track / locationList）整条替换成轨迹
      4. 按原请求间隔回放（--speed 1.0 为实时，越小越快）
      5. 每步打印状态码 + 响应前 200 字节

    字段名与后端不一致时用 --map 显式指定：
      --map '{"latitude":"lat","longitude":"lng","ts":"timestamp"}'
"""

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

# ─────────────────────────── 字段探测表 ───────────────────────────
LAT_KEYS = ("latitude", "lat", "Lat", "Latitude", "gpsLat", "gpslat", "y", "pointY", "lat_gcj02")
LNG_KEYS = ("longitude", "lng", "lon", "Lng", "Longitude", "gpsLng", "gpslon", "x", "pointX", "lng_gcj02")
TS_KEYS = ("ts", "timestamp", "time", "createTime", "collectTime", "gpsTime", "recordTime")
SPD_KEYS = ("speed", "velocity", "v")
ACC_KEYS = ("accuracy", "acc", "horizontalAccuracy", "radius")
ALT_KEYS = ("altitude", "alt", "elevation")
BRG_KEYS = ("bearing", "direction", "course", "heading")
ARRAY_KEYS = ("points", "track", "locationList", "locList", "positions", "path",
              "pointList", "tracks", "locations", "runPoints", "coords")
HIT_RE = re.compile(r"(upload|record|run|track|sport|point|report|commit|submit|sign|finish)",
                    re.I)


# ═══════════════════════════ 抓包 addon ═══════════════════════════
def _sanitize(s):
    return re.sub(r"[^A-Za-z0-9._-]+", "_", s)[:80]


try:
    from mitmproxy import ctx, http as mhttp

    class Capture:
        def __init__(self):
            self.dir = None
            self.n = 0
            self.t0 = {}

        def load(self, loader):
            loader.add_option("capdir", str, "out/cap", "落盘目录")

        def running(self):
            self.dir = ctx.options.capdir
            os.makedirs(self.dir, exist_ok=True)
            ctx.log.info("[cap] -> %s" % os.path.abspath(self.dir))

        def request(self, flow: "mhttp.HTTPFlow"):
            self.t0[id(flow)] = time.time()

        def response(self, flow: "mhttp.HTTPFlow"):
            self.n += 1
            t0 = self.t0.pop(id(flow), time.time())
            try:
                req_body = flow.request.get_text(strict=False) or ""
            except Exception:
                req_body = "<binary>"
            try:
                resp_body = flow.response.get_text(strict=False) or ""
            except Exception:
                resp_body = "<binary>"

            rec = {
                "n": self.n,
                "url": flow.request.pretty_url,
                "method": flow.request.method,
                "scheme": flow.request.scheme,
                "host": flow.request.host,
                "path": flow.request.path,
                "headers": dict(flow.request.headers),
                "req_body": req_body,
                "status": flow.response.status_code,
                "resp_headers": dict(flow.response.headers),
                "resp_body": resp_body[:200000],
                "started_at": t0,
                "duration_ms": int((time.time() - t0) * 1000),
            }
            name = "%04d_%s_%s.json" % (
                self.n, flow.request.method, _sanitize(flow.request.host + flow.request.path))
            p = os.path.join(self.dir, name)
            with open(p, "w", encoding="utf-8") as f:
                json.dump(rec, f, ensure_ascii=False, indent=1)

            tag = "  <<< HIT" if HIT_RE.search(flow.request.path or "") else ""
            ctx.log.info("[cap] %s %s -> %s (%.0fms)%s"
                         % (flow.request.method, flow.request.path,
                            flow.response.status_code, rec["duration_ms"], tag))

    addons = [Capture()]

except ImportError:
    addons = []


# ═══════════════════════════ 重放 ═══════════════════════════
def load_track(path):
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, dict):
        data = data.get("points") or data.get("track") or []
    return data


def first_key(d, keys):
    for k in keys:
        if k in d:
            return k
    for k in d:
        if any(k.lower() == c.lower() for c in keys):
            return k
    return None


def fill_point(obj, pt, fmap):
    """把一个 dict 里的坐标字段填成 pt。返回是否命中。"""
    hit = False
    klat = fmap.get("lat") or first_key(obj, LAT_KEYS)
    klng = fmap.get("lng") or first_key(obj, LNG_KEYS)
    if klat is None or klng is None:
        return False
    if klat in obj:
        obj[klat] = pt["lat"]
        hit = True
    if klng in obj:
        obj[klng] = pt["lng"]
        hit = True
    for key_set, field in ((TS_KEYS, "ts"), (SPD_KEYS, "speed"), (ACC_KEYS, "accuracy"),
                           (ALT_KEYS, "altitude"), (BRG_KEYS, "bearing")):
        if field not in pt:
            continue
        k = fmap.get(field) or first_key(obj, key_set)
        if k and k in obj and not isinstance(obj[k], (dict, list)):
            obj[k] = pt[field]
    return hit


def rewrite_body(body, track, fmap, step):
    """把请求体里的坐标替换成轨迹。返回 (new_body, 命中数, 说明)。"""
    try:
        j = json.loads(body)
    except Exception:
        return body, 0, "non-json"

    pt = track[min(step, len(track) - 1)]
    hits = 0
    notes = []

    def walk(node, depth=0):
        nonlocal hits
        if depth > 8:
            return
        if isinstance(node, list):
            # 多点数组：整条替换
            if node and isinstance(node[0], dict):
                probe = dict(node[0])
                if fill_point(probe, pt, fmap):
                    newlist = []
                    for t in track:
                        q = json.loads(json.dumps(node[0]))
                        fill_point(q, t, fmap)
                        newlist.append(q)
                    node[:] = newlist
                    hits += 1
                    notes.append("array(%d)->full track(%d)" % (len(newlist), len(track)))
                    return
            for it in node:
                walk(it, depth + 1)
            return
        if isinstance(node, dict):
            if fill_point(node, pt, fmap):
                hits += 1
                notes.append("obj")
            for v in list(node.values()):
                if isinstance(v, (dict, list)):
                    walk(v, depth + 1)

    walk(j)

    # 顶层没命中且体里只有 query 风格，直接尝试平铺
    if hits == 0 and isinstance(j, dict):
        if fill_point(j, pt, fmap):
            hits = 1
            notes.append("top")

    return json.dumps(j, ensure_ascii=False, separators=(",", ":")), hits, ",".join(notes)


def cmd_replay(a):
    track = load_track(a.track)
    if not track:
        sys.exit("轨迹为空: " + a.track)
    fmap = json.loads(a.map) if a.map else {}

    files = sorted(f for f in os.listdir(a.dir) if f.endswith(".json"))
    only = re.compile(a.only, re.I) if a.only else None
    picked = []
    for f in files:
        rec = json.load(open(os.path.join(a.dir, f), encoding="utf-8"))
        if only and not only.search(rec.get("path", "") + " " + rec.get("req_body", "")):
            continue
        if not rec.get("req_body") or rec["req_body"].startswith("<binary>"):
            continue
        picked.append(rec)

    if not picked:
        sys.exit("没有可重放的请求（--only 太严或全是空体）")

    print("轨迹 %d 点 | 候选请求 %d 条" % (len(track), len(picked)))
    prev_ts = None
    step = 0

    for rec in picked:
        url = rec["url"]
        if a.base:
            u = urllib.parse.urlsplit(url)
            base = urllib.parse.urlsplit(a.base)
            url = urllib.parse.urlunsplit(
                (base.scheme, base.netloc, u.path, u.query, u.fragment))

        body, hits, note = rewrite_body(rec["req_body"], track, fmap, step)
        headers = dict(rec.get("headers") or {})
        for h in a.auth or []:
            if ":" in h:
                k, v = h.split(":", 1)
                headers[k.strip()] = v.strip()
        for h in ("Content-Length", "Host", "Connection", "Accept-Encoding"):
            headers.pop(h, None)

        # 按原间隔回放
        if prev_ts is not None:
            gap = max(0.0, (rec["started_at"] - prev_ts) / max(1e-6, a.speed))
            gap = min(gap, a.max_gap)
            if gap > 0:
                time.sleep(gap)
        prev_ts = rec["started_at"]

        req = urllib.request.Request(
            url, data=body.encode("utf-8") if body else None,
            headers=headers, method=rec["method"])
        tag = "HIT " if hits else "    "
        try:
            with urllib.request.urlopen(req, timeout=a.timeout) as r:
                txt = r.read(300).decode("utf-8", "replace")
                print("%s[%d] %s %s -> %s  %s | %s"
                      % (tag, step, rec["method"], url, r.status, note, txt.replace("\n", " ")[:160]))
        except urllib.error.HTTPError as e:
            txt = e.read(300).decode("utf-8", "replace")
            print("%s[%d] %s %s -> HTTP %s  %s | %s"
                  % (tag, step, rec["method"], url, e.code, note, txt.replace("\n", " ")[:160]))
        except Exception as e:
            print("%s[%d] %s %s -> ERR %s" % (tag, step, rec["method"], url, e))

        step += 1
        if a.advance:
            # 每个命中点推进轨迹，未命中也推进，跟着时间走
            step = step
        if a.stop_on_error and hits == 0 and a.strict:
            sys.exit("未命中坐标字段，用 --map 指定")

    print("重放结束，共 %d 条" % step)


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "replay":
        ap = argparse.ArgumentParser(prog="net_tools.py replay")
        ap.add_argument("--dir", required=True)
        ap.add_argument("--track", required=True)
        ap.add_argument("--only", default=None, help="只重放 path 命中该正则的请求")
        ap.add_argument("--map", default=None, help='字段映射 JSON，如 {"lat":"latitude"}')
        ap.add_argument("--auth", action="append", help="覆盖/追加 header，可多次")
        ap.add_argument("--base", default=None, help="替换 scheme://host，如 https://API_HOST")
        ap.add_argument("--speed", type=float, default=1.0, help="时间压缩，<1 更快")
        ap.add_argument("--max-gap", type=float, default=5.0)
        ap.add_argument("--timeout", type=float, default=15.0)
        ap.add_argument("--advance", action="store_true", help="按请求数推进轨迹点")
        ap.add_argument("--strict", action="store_true")
        ap.add_argument("--stop-on-error", action="store_true")
        cmd_replay(ap.parse_args(sys.argv[2:]))
    else:
        print(__doc__)
        print("addons =", len(addons))


if __name__ == "__main__":
    main()
