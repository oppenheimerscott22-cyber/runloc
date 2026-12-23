# -*- coding: utf-8 -*-
"""构造一条校园跑记录（沿任务打卡点绕圈）并 POST uploadRecord。

用法: run_upload.py <米数> <结束时间前推秒数> [配速m/s]

任务相关参数由 run_tool.py 通过环境变量传进来（换机器/换任务都不用改代码）：
  FL_TOKEN           accessToken（不传就现场从 WeChatAppEx 内存取）
  FL_TASK_ID         任务 id（= runWorkId）
  FL_CHECKIN_POINTS  checkInPointList 原始字符串
  FL_CHECKIN_DOTS    checkInDotNumber
"""
import json, math, time, http.client, uuid, binascii, sys, os, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import wxtoken

TOK = os.environ.get('FL_TOKEN', '')
TENANT = wxtoken.TENANT
HOST = wxtoken.HOST
TASK_ID = os.environ.get('FL_TASK_ID', '2096944929262772382')

DEFAULT_POINTS = ("23.025538,113.100526;23.024693,113.100879;23.02549,113.101286;23.026128,113.10089;"
                  "23.144452,113.053526;23.14524,113.053346;23.144611,113.052724;23.143799,113.0529")
CHECKIN_POINT_LIST = os.environ.get('FL_CHECKIN_POINTS') or DEFAULT_POINTS
CHECKIN_DOTS = int(os.environ.get('FL_CHECKIN_DOTS') or 4)
PAYLOAD_PATH = os.path.join(tempfile.gettempdir(), 'upload_payload.json')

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
    global TOK
    # 每次上传前刷新 token（PC 微信会轮换）
    if not TOK:
        try:
            t = wxtoken.get_token()
            if t:
                TOK = t
        except Exception as e:
            print('token refresh failed:', e)
    if not TOK:
        print('没有有效 token：请先在 PC 企业微信联系人入口重新打开一次「汇海跑步」。')
        sys.exit(4)

    pts = [tuple(map(float, p.split(','))) for p in CHECKIN_POINT_LIST.split(';') if p.strip()]
    n_dots = max(1, min(CHECKIN_DOTS, len(pts)))
    idxs = list(range(len(pts) - n_dots, len(pts)))
    C = [pts[i] for i in idxs]
    loop = C + [C[0]]
    segs = [hav(loop[i], loop[i + 1]) for i in range(n_dots)]
    L = sum(segs) or 1.0
    print('loop length %.1f m  segs=%s' % (L, [round(s, 1) for s in segs]))

    speed = float(sys.argv[3]) if len(sys.argv) > 3 else 2.78
    total_target = float(sys.argv[1]) if len(sys.argv) > 1 else 1240.0
    end_off = int(sys.argv[2]) if len(sys.argv) > 2 else 0
    laps = int(total_target // L) + 1

    samples = []
    T1 = int(time.time() * 1000) - end_off * 1000
    T0 = T1 - int((total_target / speed) * 1000)
    dist_acc = 0.0
    checkin_times = {}
    cap = total_target
    for lap in range(laps):
        for i in range(n_dots):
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

    total = dist_acc
    T1 = T0 + int(total / speed * 1000)
    samples.append((samples[-1][0], samples[-1][1], T1))
    for i in range(n_dots):
        if i not in checkin_times:
            checkin_times[i] = T1

    dot_list = ';'.join('%s,%s,%d' % s for s in samples)
    play_time = int(round(total / speed))

    urls = [upload_photo() for _ in range(n_dots)]

    def fmt(ts):
        return time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(ts / 1000))

    info = []
    for i in range(n_dots):
        coord = '%s,%s' % (pts[idxs[i]][0], pts[idxs[i]][1])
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
    with open(PAYLOAD_PATH, 'w', encoding='utf-8') as fh:
        json.dump(payload, fh, ensure_ascii=False)
    print('samples=%d total=%.1f m playTime=%d s ave=%.4f' % (len(samples), total, play_time, total / play_time))
    print('payload saved ' + PAYLOAD_PATH)
    st, txt = post('/app-api/run/homework-info/uploadRecord', payload)
    print('uploadRecord', st, txt[:800])
    if '"code":0' not in txt:
        sys.exit(5)


if __name__ == '__main__':
    main()
