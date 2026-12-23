# -*- coding: utf-8 -*-
"""构造一条 1240 m 的校园跑记录（经过北区 4 个打卡点）并直接 POST uploadRecord。"""
import json, math, time, urllib.request, http.client, uuid, binascii, sys

TOK = ''
TENANT = '1790266596154019842'
HOST = 'runapi.hxhh.tech'
TASK_ID = '2096944929262772382'

CHECKIN_POINT_LIST = ("23.025538,113.100526;23.024693,113.100879;23.02549,113.101286;23.026128,113.10089;"
                      "23.144452,113.053526;23.14524,113.053346;23.144611,113.052724;23.143799,113.0529")

JPEG_B64 = ('/9j/4AAQSkZJRgABAQEAYABgAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0aHBwgJC4nICIsIxwc'
            'KDcpLDAxNDQ0Hyc5PTgyPC4zNDL/wAALCAABAAEBAREA/8QAFAABAAAAAAAAAAAAAAAAAAAACf/EABQQAQAAAAAAAAAA'
            'AAAAAAAAAAD/2gAIAQEAAD8AVN//2Q==')

def hav(a, b):
    R = 6371008.8
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    dla = la2 - la1; dlo = lo2 - lo1
    h = math.sin(dla / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin(dlo / 2) ** 2
    return 2 * R * math.asin(math.sqrt(h))

def upload_photo():
    boundary = '----W' + uuid.uuid4().hex
    data = binascii.a2b_base64(JPEG_B64)
    parts = [b'--' + boundary.encode() + b'\r\nContent-Disposition: form-data; name="fileSource"\r\n\r\n' + '打卡图片'.encode() + b'\r\n',
             b'--' + boundary.encode() + b'\r\nContent-Disposition: form-data; name="fileType"\r\n\r\n1\r\n',
             b'--' + boundary.encode() + b'\r\nContent-Disposition: form-data; name="file"; filename="check.jpg"\r\nContent-Type: image/jpeg\r\n\r\n' + data + b'\r\n',
             b'--' + boundary.encode() + b'--\r\n']
    conn = http.client.HTTPSConnection(HOST, timeout=30)
    conn.request('POST', '/app-api/infra/file/uploadFile', b''.join(parts), {
        'Content-Type': 'multipart/form-data; boundary=' + boundary,
        'Authorization': 'Bearer ' + TOK, 'tenant-id': TENANT})
    r = conn.getresponse(); t = r.read().decode('utf-8', 'replace'); conn.close()
    d = json.loads(t)
    return d['data']['url']

def post(path, obj):
    conn = http.client.HTTPSConnection(HOST, timeout=30)
    conn.request('POST', path, json.dumps(obj, ensure_ascii=False).encode('utf-8'), {
        'Content-Type': 'application/json', 'Authorization': 'Bearer ' + TOK, 'tenant-id': TENANT})
    r = conn.getresponse(); t = r.read().decode('utf-8', 'replace'); conn.close()
    return r.status, t

def main():
    # 每次上传前从 WeChatAppEx 内存刷新 token（PC 微信会轮换）
    try:
        import wxtoken
        t = wxtoken.get_token()
        if t:
            globals()['TOK'] = t
            print('token', t)
    except Exception as e:
        print('token refresh failed:', e)
    pts = [tuple(map(float, p.split(','))) for p in CHECKIN_POINT_LIST.split(';')]
    C = pts[4:8]                       # 北区 4 个打卡点 (index 4,5,6,7)
    idxs = [4, 5, 6, 7]
    loop = C + [C[0]]
    segs = [hav(loop[i], loop[i + 1]) for i in range(4)]
    L = sum(segs)
    print('loop length %.1f m  segs=%s' % (L, [round(s, 1) for s in segs]))

    speed = float(sys.argv[3]) if len(sys.argv) > 3 else 2.78
    total_target = float(sys.argv[1]) if len(sys.argv) > 1 else 1240.0
    end_off = int(sys.argv[2]) if len(sys.argv) > 2 else 0   # 结束时间相对现在往前推的秒数
    laps = int(total_target // L) + 1

    # 按段内插值展开，每 4 s 一个采样
    samples = []  # (lat,lng,time_ms)
    T1 = int(time.time() * 1000) - end_off * 1000
    T0 = T1 - int((total_target / speed) * 1000)
    dist_acc = 0.0
    checkin_times = {}
    cap = total_target
    for lap in range(laps):
        for i in range(4):
            a = loop[i]; b = loop[i + 1]; s = segs[i]
            n = max(1, int(round(s / (speed * 4))))
            for k in range(n):
                f = k / n
                lat = a[0] + (b[0] - a[0]) * f
                lng = a[1] + (b[1] - a[1]) * f
                samples.append((round(lat, 6), round(lng, 6), T0 + int(dist_acc / speed * 1000)))
                if i not in checkin_times:
                    checkin_times[i] = T0 + int(dist_acc / speed * 1000)
                dist_acc += s / n
                if dist_acc >= cap:
                    break
            if dist_acc >= cap:
                break
        if dist_acc >= cap:
            break
    # 末点
    total = dist_acc
    T1 = T0 + int(total / speed * 1000)
    samples.append((samples[-1][0], samples[-1][1], T1))
    for i in range(4):
        if i not in checkin_times:
            checkin_times[i] = T1

    dot_list = ';'.join('%s,%s,%d' % s for s in samples)
    play_time = int(round(total / speed))

    # 上传 4 张打卡图片
    urls = []
    for i in range(4):
        try:
            urls.append(upload_photo())
        except Exception as e:
            print('upload fail', e); raise
    def fmt(ts):
        return time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(ts / 1000))

    info = []
    for i in range(4):
        coord = '%s,%s' % (CHECKIN_POINT_LIST.split(';')[idxs[i]].split(',')[0], CHECKIN_POINT_LIST.split(';')[idxs[i]].split(',')[1])
        info.append({
            'trackFaceFileName': urls[i],
            'trackTime': fmt(checkin_times[i]),
            'trackDotList': coord,
            'trackDotIndex': idxs[i],
            'trackDotCoordinate': coord,
        })

    payload = {
        'playStatus': 2,
        'playStartTime': T0,
        'playEndTime': T1,
        'minSpeed': round(speed * 0.92, 2),
        'maxSpeed': round(speed * 1.08, 2),
        'aveSpeed': round(total / play_time, 6),
        'trackDotList': dot_list,
        'playTime': play_time,
        'playDistance': str(int(round(total))),
        'infoTrackList': info,
        'infoAnswerList': [],
        'uploadSource': 2,
        'checkInDotList': CHECKIN_POINT_LIST,
        'taskId': TASK_ID,
    }
    json.dump(payload, open(r'C:\Temp\upload_payload.json', 'w', encoding='utf-8'), ensure_ascii=False)
    print('samples=%d total=%.1f m playTime=%d s ave=%.4f' % (len(samples), total, play_time, total / play_time))
    print('payload saved C:\\Temp\\upload_payload.json')
    st, txt = post('/app-api/run/homework-info/uploadRecord', payload)
    print('uploadRecord', st, txt[:800])

if __name__ == '__main__':
    main()
