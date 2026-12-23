# -*- coding: utf-8 -*-
"""Poll WeChatAppEx memory; write first currently-valid accessToken to C:\\Temp\\valid_token.txt"""
import sys, os, time, traceback
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import wxtoken

end = time.time() + 3600
while time.time() < end:
    try:
        t = wxtoken.get_token()
    except Exception:
        t = None
    if t:
        open(r'C:\Temp\valid_token.txt', 'w').write(t)
        print(time.strftime('%H:%M:%S'), 'GOT', t, flush=True)
        break
    time.sleep(1.5)
else:
    print('timeout', flush=True)
