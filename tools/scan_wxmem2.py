# -*- coding: utf-8 -*-
"""Dump percent-encoded module/token blobs from WeChatAppEx memory and decode them."""
import ctypes, ctypes.wintypes as wt, re, sys, urllib.parse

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

def unq(s):
    for _ in range(8):
        t = urllib.parse.unquote(s)
        if t == s: break
        s = t
    return s

def scan(pid):
    h = k32.OpenProcess(PROCESS_QUERY_INFORMATION | PROCESS_VM_READ, False, pid)
    if not h:
        print('open fail', pid); return
    addr = 0; mbi = MBI(); seen = set()
    while k32.VirtualQueryEx(h, ctypes.c_void_p(addr), ctypes.byref(mbi), ctypes.sizeof(mbi)):
        base = mbi.BaseAddress or 0; size = mbi.RegionSize
        if mbi.State == MEM_COMMIT and (mbi.Protect & READABLE) and not (mbi.Protect & 0x100) and size <= 64*1024*1024:
            buf = ctypes.create_string_buffer(size); read = ctypes.c_size_t(0)
            if k32.ReadProcessMemory(h, ctypes.c_void_p(base), buf, size, ctypes.byref(read)) and read.value:
                data = buf.raw[:read.value]
                for m in re.finditer(rb'apiBaseUrl', data):
                    s = data[max(0, m.start()-800): m.start()+2500].decode('latin1')
                    d = unq(s)
                    key = d[d.find('跑步')-50:d.find('跑步')+450] if '跑步' in d else ''
                    if 'runapi' in d and key not in seen:
                        seen.add(key)
                        print('=== pid', pid, 'addr', hex(base + m.start()))
                        print(d[-2400:])
        addr = base + size
        if addr == 0 or addr > 0x7fffffffffff: break

if __name__ == '__main__':
    scan(int(sys.argv[1]))
