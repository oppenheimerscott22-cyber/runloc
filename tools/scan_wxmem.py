# -*- coding: utf-8 -*-
"""Scan WeChatAppEx process memory for 汇海跑步 tokens (accessToken / crmToken / runapi)."""
import ctypes, ctypes.wintypes as wt, sys, re

k32 = ctypes.WinDLL('kernel32', use_last_error=True)

PROCESS_QUERY_INFORMATION = 0x0400
PROCESS_VM_READ = 0x0010
MEM_COMMIT = 0x1000
PAGE_NOACCESS = 0x01
PAGE_GUARD = 0x100
PAGE_READONLY = 0x02
PAGE_READWRITE = 0x04
PAGE_WRITECOPY = 0x08
PAGE_EXECUTE_READ = 0x20
PAGE_EXECUTE_READWRITE = 0x40
PAGE_EXECUTE_WRITECOPY = 0x80
READABLE = (PAGE_READONLY | PAGE_READWRITE | PAGE_WRITECOPY | PAGE_EXECUTE_READ | PAGE_EXECUTE_READWRITE | PAGE_EXECUTE_WRITECOPY)

class MEMORY_BASIC_INFORMATION(ctypes.Structure):
    _fields_ = [('BaseAddress', ctypes.c_void_p),
                ('AllocationBase', ctypes.c_void_p),
                ('AllocationProtect', wt.DWORD),
                ('RegionSize', ctypes.c_size_t),
                ('State', wt.DWORD),
                ('Protect', wt.DWORD),
                ('Type', wt.DWORD)]

k32.OpenProcess.restype = wt.HANDLE
k32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
k32.VirtualQueryEx.restype = ctypes.c_size_t
k32.VirtualQueryEx.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.POINTER(MEMORY_BASIC_INFORMATION), ctypes.c_size_t]
k32.ReadProcessMemory.restype = wt.BOOL
k32.ReadProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
k32.CloseHandle.argtypes = [wt.HANDLE]

def scan(pid, needles):
    h = k32.OpenProcess(PROCESS_QUERY_INFORMATION | PROCESS_VM_READ, False, pid)
    if not h:
        print('open fail', pid, ctypes.get_last_error()); return
    addr = 0
    mbi = MEMORY_BASIC_INFORMATION()
    found = 0
    total = 0
    while k32.VirtualQueryEx(h, ctypes.c_void_p(addr), ctypes.byref(mbi), ctypes.sizeof(mbi)):
        base = mbi.BaseAddress or 0
        size = mbi.RegionSize
        if mbi.State == MEM_COMMIT and (mbi.Protect & READABLE) and not (mbi.Protect & PAGE_GUARD) and size <= 64 * 1024 * 1024:
            buf = ctypes.create_string_buffer(size)
            read = ctypes.c_size_t(0)
            if k32.ReadProcessMemory(h, ctypes.c_void_p(base), buf, size, ctypes.byref(read)) and read.value > 0:
                data = buf.raw[:read.value]
                total += len(data)
                for nd in needles:
                    for m in re.finditer(re.escape(nd), data):
                        s = max(0, m.start() - 60); e = min(len(data), m.end() + 300)
                        print('HIT pid=%d needle=%s addr=0x%x' % (pid, nd.decode(), base + m.start()))
                        print(repr(data[s:e][:400]))
                        found += 1
                        if found > 40: break
                    if found > 40: break
        addr = base + size
        if addr == 0 or addr > 0x7fffffffffff: break
    k32.CloseHandle(h)
    print('pid %d scanned %.1f MB, hits=%d' % (pid, total / 1048576.0, found))

if __name__ == '__main__':
    needles = [b'accessToken', b'crmToken', b'runapi.hxhh', b'20XXXXXXXXXX']
    pids = [int(x) for x in sys.argv[1:]]
    for p in pids:
        scan(p, needles)
