# -*- coding: utf-8 -*-
"""按日期批量补跑（每条公里数不同 + 配速不同），凑到 60 km。"""
import subprocess, sys, time, os

HERE = os.path.dirname(os.path.abspath(__file__))
RUN = os.path.join(HERE, 'run_upload.py')
PY = sys.executable

def off(dt_str):
    end = int(time.mktime(time.strptime(dt_str, '%Y-%m-%d %H:%M:%S')))
    return int(time.time()) - end

# (距离 m, 结束时间, 配速 m/s) —— 每段 3 km，尾差 1581，合计 16581 → 82000
PLAN = [
    (3000, '2026-12-12 07:30:00', 2.62),
    (3000, '2026-12-12 19:30:00', 2.78),
    (3000, '2026-12-11 07:30:00', 2.70),
    (3000, '2026-12-11 19:30:00', 2.85),
    (3000, '2026-12-10 07:30:00', 2.66),
    (1581, '2026-12-14 07:30:00', 2.74),
]

for m, dt, spd in PLAN:
    o = off(dt)
    print('---', dt, m, 'm', spd, 'm/s  offset', o)
    r = subprocess.run([PY, '-X', 'utf8', RUN, str(m), str(o), str(spd)],
                       capture_output=True, text=True, encoding='utf-8')
    out = (r.stdout or '').strip().splitlines()
    print(out[-1][:160] if out else '')
    if r.returncode != 0:
        print('ERR', (r.stderr or '')[-300:])
    time.sleep(0.4)
