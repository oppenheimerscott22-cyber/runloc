# runloc —— 汇海跑步 / 小海悦动 校园跑工具集

针对「汇海跑步（校园惠跑 / 小海悦动）」微信小程序（`com.huihai.touristrunning` 原生 App 同源）的一套本地工具：

- **定位模拟**：无 root APK、LSPosed 模块、Frida 脚本
- **成绩直传**：从 PC 微信 `WeChatAppEx.exe` 内存取 `accessToken`，直接调后端 `uploadRecord`

> 只用于本地学习和研究。README 与文档里的学号、姓名、手机号、账号 ID 等已替换成占位符（`<姓名>`、`20XXXXXXXXXX`、`<手机号>`、`<USER_ID>` …）。

---

## 一、仓库结构

```
README.md                    本文件
portable/                    ★ 成绩直传工具 · 便携版（任意 Windows 电脑可用）
  run_tool.bat                入口：自动找 Python（py -3 / PATH / 常见安装目录 / 同目录 python\）
  config.json                 host / tenant_id / task_name / daily_cap / chunk_default
  使用说明.txt
  tools/run_tool.py           主程序：status / token / fill / one
  tools/run_upload.py         构造一条记录并 POST uploadRecord
  tools/wxtoken.py            扫 WeChatAppEx.exe 内存取 accessToken
  tools/watch_token.py        轮询等 token，写 %TEMP%\valid_token.txt
run_tool-portable.zip        便携版打包（拷到别的电脑解压即用）
run_tool.bat                 本机版入口（对应 tools/）
tools/                       本机版脚本（含抓包/回放、轨迹生成、wxapkg 解包等）
  run_tool.py / run_upload.py / wxtoken.py / watch_token.py
  net_tools.py                 mitmproxy addon + 协议回放
  track_gen.py                 轨迹生成器
  wxapkg_decrypt.py            小程序包解密解包
  batch_upload.py / probe_*.py / scan_wxmem*.py
apk/                         无 root 定位模拟 APK 源码（com.rea.runloc，minSdk 24，targetSdk 34）
  src/com/rea/runloc/{MainActivity,MockService,TrackEngine}.java
  res/AndroidManifest.xml
  build.ps1 / install.ps1 / verify.ps1
frida/hook_loc.js            Frida 多层 hook 脚本 + 轨迹驱动 + RPC 热调
lsposed/                     LSPosed 模块源码（Hook.java）
  app/src/main/java/com/rea/runloc/Hook.java
  build.ps1
*.md                         各阶段交接单：定位伪造、协议上传、调试记录、解锁 BL 等
```

---

## 二、路线 A：成绩直传（便携版，推荐）

**原理**：PC 微信小程序进程 `WeChatAppEx.exe` 的内存里有当前账号的 `accessToken`；拿到后带
`Authorization: Bearer <token>` + `tenant-id` 直接调 `https://runapi.hxhh.tech` 的上传接口。

### 前置

1. Windows 电脑装好 PC 微信，登学生账号。
2. 从**企业微信联系人入口**打开一次「汇海跑步」小程序，停在小程序页，别关。
   （每次重新登录都会签发新 token，旧 token 立刻 401。）
3. Python 3.8+，三种情况都能被 `run_tool.bat` 自动找到：
   - 装了并加了 PATH（`py -3` / `python`）；
   - 没加 PATH：会去找 `%LOCALAPPDATA%\Programs\Python\Python3*`、`%LOCALAPPDATA%\Python\pythoncore-*`、`%ProgramFiles%\Python3*`；
   - 都没有：把 embeddable python 解压到 `portable\python\`（即 `portable\python\python.exe`）。

### 使用

双击 `portable\run_tool.bat`，菜单：

```
  汇海跑步 · 成绩直传工具（便携版）
  1. 查看进度 (status)
  2. 读取 token
  3. 刷到指定公里数 (fill)
  4. 手动传一条 (one)
  0. 退出
```

1. 先按 `1 查看进度`：能打出总里程 / 有效条数 = token 有效；提示「没有有效 token」就回到第 2 步重进一次小程序。
2. 按 `3` → 输入目标公里数（如 `82`）→ 每段米数（回车 = 3000）。
   程序按天自动拆分：每天最多 2 条、单条最多 `taskDistanceMax`（本任务 6000 m），从今天往前找没满的日期，第一条第 07:30 结束、第二条第 19:30 结束，传完重查总里程。
3. `4 手动传一条`：输入米数 + 日期（`2026-12-12`，回车 = 今天）。

命令行等价：

```powershell
run_tool.bat status
run_tool.bat token
run_tool.bat fill 82
run_tool.bat fill 82 --chunk 4000
run_tool.bat one 3000 2026-12-12
```

### config.json

```json
{
  "host": "runapi.hxhh.tech",
  "tenant_id": "1790266596154019842",
  "task_name": "2026年秋季校园跑",
  "daily_cap": 2,
  "chunk_default": 3000
}
```

`task_name` 在任务列表里按名字匹配，找不到就取第一条；`taskId`、`checkInPointList`、`checkInDotNumber`、`taskDistanceMax` 都是运行时从 `/app-api/run/homework-task/pageV2` 的任务对象里读的，不写死。

### 接口与 payload

| 方法 | 路径（`runapi.hxhh.tech`） | 用途 |
|---|---|---|
| GET | `/app-api/member/user/get` | 校验 token |
| POST | `/app-api/run/homework-task/pageV2` | 任务列表 → 总里程 / 有效条数 / rank |
| POST | `/app-api/run/homework-info/page` | 我的记录（`playStatus` / `remark`） |
| POST | `/app-api/infra/file/uploadFile` | 打卡照片 → `data.url` |
| POST | `/app-api/run/homework-info/uploadRecord` | 上传一条跑步记录 |

`uploadRecord` 字段：`playStatus:2`、`playStartTime/playEndTime`（毫秒）、`minSpeed/maxSpeed/aveSpeed`、
`trackDotList`（`lat,lng,毫秒;` 约每 4 s 一点）、`playTime`、`playDistance`、`infoTrackList`（4 个打卡点各配一张图）、
`uploadSource:2`、`checkInDotList`、`taskId`。

### 已知规则

- 每天最多 2 条有效记录（按 `playStartTime` 的日期算），超出判 `playStatus 7`（`无效，原因：超出每日上限次数【2】`）。
- 单条最多计 `taskDistanceMax`（6000 m），超出的部分不计。
- 速度 2.55~3.06 m/s 都接受；照片 1×1 JPEG 后端不校验内容。
- `playStatus:2` 必须带；有效记录 `remark` 为 null。
- 记录是否有效看 `/run/homework-info/page` 的 `playStatus`：2 有效、7 无效、0 未完成。

### 常见提示

| 提示 | 意思 / 处理 |
|---|---|
| `没有有效 token：请先在 PC 企业微信联系人入口重新打开一次「汇海跑步」` | 小程序没开或 token 已被顶掉，重进一次小程序再试 |
| `还差 N 条，可用的日期额度不足` | 往前翻可用的日期额度不够，等明天或减小目标 |
| `当前 X m，目标 Y m，还差 N m` | 正常，开始按计划传 |
| token 打印出来全 401 | 重新登录小程序；`refreshToken` 救不回旧 token |

---

## 三、路线 B：无 root 定位模拟 APK（`apk/`）

包名 `com.rea.runloc`，minSdk 24，targetSdk 34，自签名（v2+v3）。

### 构建（Windows，PowerShell 5.1）

前置：JDK 17 在 `C:\Program Files\Java\jdk-17`，Android SDK（build-tools 34.0.0、platforms/android-34）在 `%LOCALAPPDATA%\Android\Sdk`。

```powershell
cd apk
.\build.ps1        # aapt2 → javac → d8 → aapt add → zipalign → apksigner，产物在 ..\out\runloc-*.apk
```

### 安装 + 授权 + 启动

```powershell
cd apk
.\install.ps1                  # 检测设备 → 安装 → appops 授权 mock_location + 定位权限 → 启动
.\install.ps1 -Stop            # 停止服务
.\verify.ps1                   # 看 provider 的 mock 点和位移
```

手动等价：

```powershell
adb install -r runloc.apk
adb shell appops set com.rea.runloc android:mock_location allow
adb shell pm grant com.rea.runloc android.permission.ACCESS_FINE_LOCATION
```

小米 / HyperOS：`adb install` 被 `INSTALL_FAILED_USER_RESTRICTED` 拦时，`install.ps1` 走 `pm install-create/write/commit` 三段式；或手动开 开发者选项 → USB 安装。

### App 里怎么用

1. 填四个数：起点纬度 / 经度、目标里程 km、配速 min/km、是否操场绕圈（可点「用当前位置作起点」）
2. 点「开始」→ 前台服务 1 Hz 推点（gps / network / fused 三个 provider 全接管）
3. 跑满里程自动停（速度 0、坐标停在终点）
4. 停止：点「停止」或 `.\install.ps1 -Stop`

注意：走的是 `addTestProvider`，`Location.isMock()` 为 true（小程序 JS 层读不到这个字段；接了原生 SDK 校验时改用路线 C）。基带/WiFi/传感器要真值，人带着手机走。

---

## 四、路线 C：LSPosed 模块（`lsposed/`）

作用域勾选：`com.tencent.mm`（微信）+ `com.huihai.touristrunning`。

```powershell
cd lsposed
.\build.ps1                     # → ..\out\runloc-lsposed-v2.0.apk
adb install -r ..\out\runloc-lsposed-v2.0.apk
```

Hook.java 顶部常量（改完重编）：

```java
static double START_LAT = 23.144281;         // GCJ-02
static double START_LNG = 113.046858;
static double BASE_PACE_MIN_PER_KM = 6.0;    // 配速
static boolean FAKE_SENSORS = false;         // 人真走时保持 false
```

覆盖层：`Location` 全部 getter + `isMock/isFromProvider/distanceTo`、`LocationManager`、
`SystemSensorManager.dispatchSensorEvent`（步频）、`GnssStatus`、`GnssMeasurementsEvent`。

---

## 五、路线 D：Frida（`frida/hook_loc.js`）

```bash
adb push frida-server /data/local/tmp/ && adb shell "su -c '/data/local/tmp/frida-server &'"
adb push out/track_frida.json /data/local/tmp/track.json
frida -U -f com.tencent.mm -l frida/hook_loc.js --no-pause \
  -e "rpc.exports.set({trackFile:'/data/local/tmp/track.json'})"
```

REPL 热调：`set({ lat: 23.13, lng: 113.26 })`、`set({ speed: 3.2 })`、`status()`。

---

## 六、抓包 / 回放 / 轨迹 / 解包（`tools/`）

| 文件 | 作用 |
|---|---|
| `net_tools.py` | mitmproxy addon（按 URL 分文件落盘）+ `replay` 子命令按真实节奏回放 |
| `track_gen.py` | 轨迹生成：`--lat --lng --km --pace --seed --format frida|track|replay`，`--loop` 操场绕圈，`--crs wgs` |
| `wxapkg_decrypt.py` | PC 微信 `V1MMWX` 加密的 `.wxapkg` 解密解包 |
| `batch_upload.py` | 旧的批量清单脚本（PLAN 列表可改） |
| `probe_upload.py` / `probe_run_api.py` | 单独测上传 / 接口探测 |
| `scan_wxmem*.py` | 早期手工扫 token / 扫模块 JSON |

```powershell
# 抓包
mitmdump -p 8080 --set capdir="out\cap" -s tools\net_tools.py
# 轨迹
python tools\track_gen.py --lat 23.144281 --lng 113.046858 --km 3 --pace 6.0 --seed 42 --format frida -o out\track_frida.json
```

---

## 七、环境小抄

- 裸 `python` 可能指向 WindowsApps 商店存根；用 `py -3` 或装好的 python.exe，`run_tool.bat` 已自动跳过商店存根。
- 构建脚本（aapt2/d8/apksigner）吃不了含中文和空格的路径，`build.ps1` 会先暂存到 `C:\Temp\runloc-build`（或 `runloc-lsposed-build`）再编译；keystore 固定 `C:\Temp\runloc-keystore\runloc.keystore`。
- PS 5.1 写文件：`Set-Content -Encoding utf8` 会带 BOM，Python 脚本一律 UTF-8 无 BOM。

---

## 八、说明

- 项目里的学号、姓名、手机号、userId、studentId、微信用户目录 hash 都已替换为占位符；`tools/run_upload.py`、`tools/probe_upload.py` 不再带固定 token。
- 文档里部分「已知规则」「实测结果」来自 2026-12 的实机测试，接口和字段以服务端为准。
- 仅用于学习研究，提交虚假记录对账号和本人有风险，后果自负。
