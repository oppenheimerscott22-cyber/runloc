# -*- coding: utf-8 -*-
"""上传打卡照片 (infra/file/uploadFile) 并打印返回 URL。"""
import json, sys, urllib.request, http.client, uuid, binascii

TOK = ''
TENANT = '1790266596154019842'

JPEG_B64 = (
    '/9j/4AAQSkZJRgABAQEAYABgAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0aHBwgJC4nICIsIxwc'
    'KDcpLDAxNDQ0Hyc5PTgyPC4zNDL/wAALCAABAAEBAREA/8QAFAABAAAAAAAAAAAAAAAAAAAACf/EABQQAQAAAAAAAAAA'
    'AAAAAAAAAAD/2gAIAQEAAD8AVN//2Q=='
)

def upload(host, token, data):
    boundary = '----W' + uuid.uuid4().hex
    parts = []
    parts.append(b'--' + boundary.encode() + b'\r\nContent-Disposition: form-data; name="fileSource"\r\n\r\n' + '打卡图片'.encode('utf-8') + b'\r\n')
    parts.append(b'--' + boundary.encode() + b'\r\nContent-Disposition: form-data; name="fileType"\r\n\r\n1\r\n')
    parts.append(b'--' + boundary.encode() + b'\r\nContent-Disposition: form-data; name="file"; filename="check.jpg"\r\nContent-Type: image/jpeg\r\n\r\n' + data + b'\r\n')
    parts.append(b'--' + boundary.encode() + b'--\r\n')
    body = b''.join(parts)
    conn = http.client.HTTPSConnection(host, timeout=30)
    conn.request('POST', '/app-api/infra/file/uploadFile', body, {
        'Content-Type': 'multipart/form-data; boundary=' + boundary,
        'Authorization': 'Bearer ' + token,
        'tenant-id': TENANT,
    })
    r = conn.getresponse()
    txt = r.read().decode('utf-8', 'replace')
    conn.close()
    return r.status, txt

if __name__ == '__main__':
    data = binascii.a2b_base64(JPEG_B64)
    for host in ('runapi.hxhh.tech', 'crmapi.hxhh.tech'):
        try:
            st, txt = upload(host, TOK, data)
            print(host, st, txt[:400])
        except Exception as e:
            print(host, 'ERR', e)
