# -*- coding: utf-8 -*-
"""
汇海跑步 · 成绩直传工具
=========================
从 PC 微信 WeChatAppEx 内存读登录 token，直接调 runapi 上传跑步记录。

用法:
  python run_tool.py status                 # 看待刷进度 / 每天还能放几条
  python run_tool.py token                  # 看当前有效 token
  python run_tool.py fill 82                # 自动补到 82 km（每段默认 3000 m）
  python run_tool.py fill 82 --chunk 3000
  python run_tool.py one 3000 2026-12-12    # 手动传一条（默认 2.7 m/s）
  python run_tool.py                        # 菜单
"""
import argparse
import datetime
import http.client
import json
import os
import random
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import wxtoken

HOST = 'runapi.hxhh.tech'
TENANT = '1790266596154019842'
TASK_ID = '2096944929262772382'
RUN_UPLOAD = os.path.join(HERE, 'run_upload.py')
MAX_PER_RECORD = 6000      # 单条最多计 6000 m
DAILY_CAP = 2              # 每天最多 2 条有效
CHUNK_DEFAULT = 3000

P = lambda *a: print(*a, flush=True)


def get_tok():
    return wxtoken.get_token()


def post(tok, path, obj):
    c = http.client.HTTPSConnection(HOST, timeout=25)
    c.request('POST', path, json.dumps(obj).encode('utf-8'),
              {'Content-Type': 'application/json',
               'Authorization': 'Bearer ' + tok,
               'tenant-id': TENANT})
    r = c.getresponse()
    t = r.read().decode('utf-8', 'replace')
    c.close()
    return json.loads(t)


def get_task(tok):
    d = post(tok, '/app-api/run/homework-task/pageV2', {'pageNo': 1, 'pageSize': 10})
    for it in d['data']['list']:
        if it.get('taskname') == '2026年秋季校园跑':
            return it
    return d['data']['list'][0]


def get_records(tok):
    d = post(tok, '/app-api/run/homework-info/page',
             {'pageNo': 1, 'pageSize': 100, 'taskId': TASK_ID})
    return d['data']['list']


def valid_by_date(recs):
    c = {}
    for r in recs:
        if r.get('playStatus') == 2:
            day = str(r.get('playStartTime'))[:10]
            c[day] = c.get(day, 0) + 1
    return c


def cmd_status(_a=None):
    tok = get_tok()
    if not tok:
        P('没有有效 token：请先在 PC 企业微信联系人入口重新打开一次「汇海跑步」。')
        return 1
    it = get_task(tok)
    recs = get_records(tok)
    vb = valid_by_date(recs)
    P('task    : %s' % it['taskname'])
    P('总里程  : %.0f m  (%s km)' % (it['completeDistance'], round(it['completeDistance'] / 1000, 2)))
    P('有效条数: %s   总记录: %s   rank: %s' % (it['completeRecordCount'], it['recordCount'], it.get('rank')))
    P('')
    P('各日期有效条数（每天上限 %d）:' % DAILY_CAP)
    for day in sorted(vb):
        P('  %s  %d 条 %s' % (day, vb[day], '(已满)' if vb[day] >= DAILY_CAP else ''))
    P('')
    P('可再放的日期:')
    d = datetime.date.today()
    n = 0
    while n < 10:
        ds = d.isoformat()
        u = vb.get(ds, 0)
        if u < DAILY_CAP:
            P('  %s  还能 %d 条' % (ds, DAILY_CAP - u))
            n += 1
        d -= datetime.timedelta(days=1)
    return 0


def cmd_token(_a=None):
    P(get_tok())
    return 0


def _slots_from(vb, need_slots):
    """从今天往前找还没满的日期，返回 [(date, 当天第几条)]。"""
    out = []
    d = datetime.date.today()
    while len(out) < need_slots and d >= datetime.date(2020, 1, 1):
        ds = d.isoformat()
        u = vb.get(ds, 0)
        while u < DAILY_CAP and len(out) < need_slots:
            out.append((ds, u))
            u += 1
        d -= datetime.timedelta(days=1)
    return out


def _make_distances(need, chunk):
    """把 need 米拆成多段，每段 <= min(chunk, 6000)。尾差 <1200 就并进上一段。"""
    chunk = max(1000, min(int(chunk), MAX_PER_RECORD))
    parts = []
    left = need
    while left > 0:
        parts.append(chunk if left > chunk else left)
        left -= parts[-1]
    if len(parts) >= 2 and parts[-1] < 1200 and parts[-2] + parts[-1] <= MAX_PER_RECORD:
        parts[-2] += parts[-1]
        parts.pop()
    return parts


def _run_one(meters, date_str, slot_idx, speed):
    hh = '07:30:00' if slot_idx == 0 else '19:30:00'
    end = datetime.datetime.strptime(date_str + ' ' + hh, '%Y-%m-%d %H:%M:%S')
    off = int(time.time() - end.timestamp())
    r = subprocess.run([sys.executable, '-X', 'utf8', RUN_UPLOAD, str(meters), str(off), str(speed)],
                       capture_output=True, text=True, encoding='utf-8')
    out = (r.stdout or '').strip().splitlines()
    tail = out[-1] if out else ''
    ok = ('"code":0' in tail) and ('uploadRecord' in tail)
    P('  %s %s  %6d m  %.2f m/s  ->  %s' % (date_str, hh[:5], meters, speed, 'OK' if ok else 'FAIL'))
    if not ok:
        P('     ' + (tail[:200] or (r.stderr or '')[-200:]))
    time.sleep(0.3)
    return ok


def cmd_fill(args):
    tok = get_tok()
    if not tok:
        P('没有有效 token：请先在 PC 企业微信联系人入口重新打开一次「汇海跑步」。')
        return 1
    it = get_task(tok)
    total = float(it['completeDistance'])
    target = float(args.target_km) * 1000.0
    need = int(round(target - total))
    P('当前 %.0f m，目标 %.0f m，还差 %d m' % (total, target, need))
    if need <= 0:
        P('已经达到目标。')
        return 0
    chunk = args.chunk or CHUNK_DEFAULT
    parts = _make_distances(need, chunk)
    recs = get_records(tok)
    vb = valid_by_date(recs)
    slots = _slots_from(vb, len(parts))
    if len(slots) < len(parts):
        P('还差 %d 条，可用的日期额度不足（只有 %d 条）。' % (len(parts), len(slots)))
        return 2
    P('计划 %d 条：%s' % (len(parts), parts))
    for i, (m, (ds, si)) in enumerate(zip(parts, slots)):
        P('[%d/%d]' % (i + 1, len(parts)))
        spd = round(random.uniform(2.55, 3.0), 2)
        if not _run_one(m, ds, si, spd):
            P('中途失败，停。')
            return 3
    tok = get_tok()
    if tok:
        it = get_task(tok)
        P('完成：总里程 %.0f m，有效 %s 条' % (it['completeDistance'], it['completeRecordCount']))
    return 0


def cmd_one(args):
    tok = get_tok()
    if not tok:
        P('没有有效 token：请先在 PC 企业微信联系人入口重新打开一次「汇海跑步」。')
        return 1
    it = get_task(tok)
    recs = get_records(tok)
    vb = valid_by_date(recs)
    ds = args.date or datetime.date.today().isoformat()
    si = vb.get(ds, 0)
    if si >= DAILY_CAP:
        P('%s 已满（%d 条有效），换一天。' % (ds, si))
        return 2
    spd = args.speed or round(random.uniform(2.55, 3.0), 2)
    ok = _run_one(int(args.meters), ds, si, spd)
    if ok:
        tok = get_tok()
        if tok:
            it = get_task(tok)
            P('完成：总里程 %.0f m，有效 %s 条' % (it['completeDistance'], it['completeRecordCount']))
    return 0 if ok else 3


def menu():
    P('=' * 44)
    P('  汇海跑步 · 成绩直传工具')
    P('=' * 44)
    P('  1. 查看进度 (status)')
    P('  2. 读取 token')
    P('  3. 刷到指定公里数 (fill)')
    P('  4. 手动传一条 (one)')
    P('  0. 退出')
    P('')
    c = input('选: ').strip()
    if c == '1':
        return cmd_status()
    if c == '2':
        return cmd_token()
    if c == '3':
        t = input('目标公里数 (如 82): ').strip()
        ck = input('每段米数 (回车=3000): ').strip() or '3000'
        return cmd_fill(argparse.Namespace(target_km=t, chunk=int(ck)))
    if c == '4':
        m = input('米数: ').strip()
        d = input('日期 yyyy-mm-dd (回车=今天): ').strip() or None
        return cmd_one(argparse.Namespace(meters=m, date=d, speed=None))
    return 0


def main():
    if len(sys.argv) == 1:
        return menu()
    ap = argparse.ArgumentParser(prog='run_tool.py')
    sub = ap.add_subparsers(dest='cmd')
    sub.add_parser('status').set_defaults(fn=cmd_status)
    sub.add_parser('token').set_defaults(fn=cmd_token)
    f = sub.add_parser('fill')
    f.add_argument('target_km')
    f.add_argument('--chunk', type=int, default=0)
    f.set_defaults(fn=cmd_fill)
    o = sub.add_parser('one')
    o.add_argument('meters')
    o.add_argument('date', nargs='?', default=None)
    o.add_argument('--speed', type=float, default=None)
    o.set_defaults(fn=cmd_one)
    a = ap.parse_args()
    if not hasattr(a, 'fn'):
        ap.print_help()
        return 0
    return a.fn(a)


if __name__ == '__main__':
    sys.exit(main())
