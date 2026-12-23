#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
wxapkg_decrypt.py -- PC 微信加密 wxapkg 解密 + 解包

算法（BlackTrace / pc_wxapkg_decrypt）
    key  = PBKDF2-HMAC-SHA1(password=appid, salt=b"saltiest", iters=1000, dklen=32)
    head = AES-256-CBC(key, iv=b"the iv: 16 bytes") decrypt data[6:6+1024]
    body = data[6+1024:] xor ord(appid[-2])
    plain = head + body

用法
    python wxapkg_decrypt.py <加密包> <appid> <输出目录>
    python wxapkg_decrypt.py __APP__.wxapkg wx191dae1aa71e26f7 out/mp
"""
import hashlib
import os
import struct
import sys

from Crypto.Cipher import AES

SALT = b"saltiest"
IV = b"the iv: 16 bytes"


def decrypt(data: bytes, appid: str) -> bytes:
    if data[:6] != b"V1MMWX":
        return data                      # 已经是明文包
    key = hashlib.pbkdf2_hmac("sha1", appid.encode("utf-8"), SALT, 1000, 32)
    head = AES.new(key, AES.MODE_CBC, IV).decrypt(data[6:6 + 1024])
    xk = ord(appid[-2]) if len(appid) >= 2 else 0x66
    body = bytearray(data[6 + 1024:])
    for i in range(len(body)):
        body[i] ^= xk
    # 明文只有前 1023 字节，第 1024 字节是 AES 填充
    return head[:1023] + bytes(body)


def unpack(data: bytes, outdir: str):
    if data[0] != 0xBE:
        raise SystemExit("bad wxapkg magic: 0x%02X (decrypt failed?)" % data[0])
    idx_len, body_len = struct.unpack(">II", data[5:13])
    if data[13] != 0xED:
        raise SystemExit("bad wxapkg marker")
    cnt = struct.unpack(">I", data[14:18])[0]
    p = 18
    entries = []
    for _ in range(cnt):
        nl = struct.unpack(">I", data[p:p + 4])[0]
        p += 4
        name = data[p:p + nl].decode("utf-8", "replace")
        p += nl
        off, size = struct.unpack(">II", data[p:p + 8])
        p += 8
        entries.append((name, off, size))

    os.makedirs(outdir, exist_ok=True)
    total = 0
    for name, off, size in entries:
        rel = name.lstrip("/").replace("\\", "/")
        path = os.path.join(outdir, rel.replace("/", os.sep))
        d = os.path.dirname(path)
        if d:
            os.makedirs(d, exist_ok=True)
        with open(path, "wb") as f:
            f.write(data[off:off + size])
        total += size
    return entries, total


def main():
    if len(sys.argv) < 4:
        print(__doc__)
        return 1
    src, appid, outdir = sys.argv[1], sys.argv[2], sys.argv[3]
    with open(src, "rb") as f:
        raw = f.read()
    print("input   : %s  (%d bytes, magic %r)" % (src, len(raw), raw[:6]))
    plain = decrypt(raw, appid)
    print("decrypted: %d bytes" % len(plain))
    entries, total = unpack(plain, outdir)
    print("files   : %d, %d bytes -> %s" % (len(entries), total, outdir))
    for name, off, size in entries[:25]:
        print("   %8d  %s" % (size, name))
    if len(entries) > 25:
        print("   ... %d more" % (len(entries) - 25))
    return 0


if __name__ == "__main__":
    sys.exit(main())
