# -*- coding: utf-8 -*-
"""Poll WeChatAppEx memory; write first currently-valid accessToken to the temp dir."""
import sys, os, time, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import wxtoken

OUT = os.path.join(tempfile.gettempdir(), 'valid_token.txt')
end = time.time() + 3600
while time.time() < end:
    try:
        t = wxtoken.get_token()
    except Exception:
        t = None
    if t:
        with open(OUT, 'w') as fh:
            fh.write(t)
        print(time.strftime('%H:%M:%S'), 'GOT', t, flush=True)
        break
    time.sleep(1.5)
else:
    print('timeout', flush=True)
