#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
probe_run_api.py -- 用登录返回的 modules[] 探测跑步模块的接口

用法:
  python probe_run_api.py --json login_resp.json
  (login_resp.json 是 POST /app-api/member/auth/username-login 的完整响应)
"""
import argparse
import json
import sys
import urllib.error
import urllib.request


def req(url, method, body, headers):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    r = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(r, timeout=15) as resp:
            return resp.status, resp.read(500).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read(500).decode("utf-8", "replace")
    except Exception as e:
        return 0, str(e)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", required=True)
    a = ap.parse_args()

    with open(a.json, encoding="utf-8") as f:
        d = json.load(f)

    data = d.get("data") or {}
    mods = data.get("modules") or []
    run = None
    for m in mods:
        if m.get("name") == "跑步":
            run = m
            break

    if not run:
        print("modules 里没有 跑步:", [m.get("name") for m in mods])
        sys.exit(1)

    base = (run.get("apiBaseUrl") or "").rstrip("/") + "/app-api"
    tok = (run.get("token") or {}).get("accessToken", "")
    print("apiBaseUrl :", run.get("apiBaseUrl"))
    print("base       :", base)
    print("accessToken:", tok[:24], "...")
    print()

    h = {
        "tenant-id": str(run.get("tenantId") or data.get("tenantId") or ""),
        "Authorization": "Bearer " + tok,
        "Content-Type": "application/json",
    }

    # 跑步模块的接口路径来自 running/ 分包（尚未落地），先试一批常见命名
    cands = [
        ("POST", "/run/task/page"),
        ("GET",  "/run/task/list"),
        ("POST", "/run/record/page"),
        ("GET",  "/run/plan/list"),
        ("POST", "/run/upload-file/uploadFile"),
        ("POST", "/run/match/page"),
        ("GET",  "/run/task/getRunningTask"),
        ("GET",  "/run/user/task"),
    ]
    for m, c in cands:
        st, body = req(base + c, m, {} if m == "POST" else None, h)
        print("%-6s %-34s %s  %s" % (m, c, st, body[:120].replace("\n", " ")))


if __name__ == "__main__":
    main()
