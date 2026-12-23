# -*- coding: utf-8 -*-
"""从 WeChatAppEx 进程内存里取当前的 accessToken（会在刷新后变化），逐个校验。

host / tenant_id 读上层目录的 config.json，换机器/换租户不用改代码。
"""
import ctypes, ctypes.wintypes as wt, re, json, http.client, os

_HERE = os.path.dirname(os.path.abspath(__file__))
_CFG_PATH = os.path.join(_HERE, os.pardir, 'config.json')


def _load_cfg():
    try:
        with open(_CFG_PATH, encoding='utf-8') as fh:
            return json.load(fh)
    except Exception:
        return {}


CFG = _load_cfg()
HOST = CFG.get('host', 'runapi.hxhh.tech')
TENANT = CFG.get('tenant_id', '1790266596154019842')

k32 = ctypes.WinDLL('kernel32', use_last_error=True)
PROCESS_QUERY_INFORMATION = 0x0400
PROCESS_VM_READ = 0x0010
MEM_COMMIT = 0x1000
READABLE = 0x02 | 0x04 | 0x08 | 0x20 | 0x40 | 0x80

class MBI(ctypes.Structure):
    _fields_ = [('BaseAddress', ctypes.c_void_p), ('AllocationBase', ctypes.c_void_p),
                ('AllocationProtect', wt.DWORD), ('RegionSize', ctypes.c_size_t),
                ('State', wt.DWORD), ('Protect', wt.DWORD), ('Type', wt.DWORD)]

k32.OpenProcess.restype = wt.HANDLE
k32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
k32.VirtualQueryEx.restype = ctypes.c_size_t
k32.VirtualQueryEx.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.POINTER(MBI), ctypes.c_size_t]
k32.ReadProcessMemory.restype = wt.BOOL
k32.ReadProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]

def _pids():
    import subprocess
    out = subprocess.run(['tasklist', '/FI', 'IMAGENAME eq WeChatAppEx.exe', '/FO', 'CSV', '/NH'],
                         capture_output=True, text=True, errors='ignore').stdout
    return [int(x.split(',')[1].strip('"')) for x in out.splitlines() if x.startswith('"WeChatAppEx')]

def candidates():
    seen = []
    for pid in _pids():
        h = k32.OpenProcess(PROCESS_QUERY_INFORMATION | PROCESS_VM_READ, False, pid)
        if not h: continue
        addr = 0; mbi = MBI()
        while k32.VirtualQueryEx(h, ctypes.c_void_p(addr), ctypes.byref(mbi), ctypes.sizeof(mbi)):
            base = mbi.BaseAddress or 0; size = mbi.RegionSize
            if mbi.State == MEM_COMMIT and (mbi.Protect & READABLE) and not (mbi.Protect & 0x100) and size <= 64*1024*1024:
                buf = ctypes.create_string_buffer(size); read = ctypes.c_size_t(0)
                if k32.ReadProcessMemory(h, ctypes.c_void_p(base), buf, size, ctypes.byref(read)) and read.value:
                    data = buf.raw[:read.value]
                    for m in re.finditer(rb'accessToken[^0-9a-f]{0,48}([0-9a-f]{32})', data):
                        t = m.group(1).decode()
                        if t not in seen: seen.append(t)
            addr = base + size
            if addr == 0 or addr > 0x7fffffffffff: break
        k32.CloseHandle(h)
    return seen

def valid(tok):
    try:
        conn = http.client.HTTPSConnection(HOST, timeout=15)
        conn.request('GET', '/app-api/member/user/get', None,
                     {'Authorization': 'Bearer ' + tok, 'tenant-id': TENANT})
        r = conn.getresponse(); t = r.read().decode('utf-8', 'replace'); conn.close()
        return '"code":0' in t
    except Exception:
        return False

def get_token():
    for t in candidates():
        if valid(t):
            return t
    return None

if __name__ == '__main__':
    print(get_token())
