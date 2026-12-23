# 跑步助手 APK · 使用说明（v1.1 实机验证版）

产物：`out\runloc-v1.1.apk`　24 975 B　sha256 `b17caab50a001f76bfd7388fbdbec551b772e671bbf2bb07af73438e7fc84c25`

包名 `com.rea.runloc`　minSdk 24　targetSdk 34　自签名 v2+v3

---

## v1.0 → v1.1 修了什么

**「开发者选项 → 选择模拟位置信息应用」列表里看不到 App。**

根因：manifest 没有声明 `android.permission.ACCESS_MOCK_LOCATION`。

这条权限在 API 23 之后已经废弃，实际授权走 AppOps，但小米 / 华为 / OPPO 等 ROM 的"模拟位置应用"列表**仍然按 manifest 是否声明它来筛**。没声明 = 列表里根本没有这个 App，用户在界面上选不到。

v1.1 已在 manifest 里补上：

```xml
<uses-permission android:name="android.permission.ACCESS_MOCK_LOCATION" />
```

补上之后列表里就出现了。不过更省事的是直接用 adb 授权，跳过 UI：

```powershell
adb shell appops set com.rea.runloc android:mock_location allow
```

---

## 部署：一条命令

```powershell
cd "D:\新建文件夹 (2)\runloc\apk"
.\install.ps1
```

它做四件事：检测设备 → 安装 → 授权 `mock_location` + 定位权限 → 启动 App。

之后在手机上填四个数点「开始」：

| 输入 | 说明 |
| --- | --- |
| 起点纬度 / 经度 | 校园内坐标，默认 `23.129100 / 113.264400`。点「用当前位置作起点」可在校园里现场取 |
| 目标里程 km | 默认 3.0 |
| 配速 min/km | 默认 6.0（3 km 走 18 分钟） |
| 操场绕圈 | 勾上走标准 400 m 跑道几何，不勾是自由路网 |

验证（在 PC 上跑）：

```powershell
.\verify.ps1
```

输出示例（实机）：

```
=== service state ===
  MockService: foreground id=1  types=0x00000008  (0x8 = LOCATION)

=== provider fixes ===
provider  lat          lng            acc_m   vel_mps  bearing  mock
gps       23.127833    113.263941       4.0      2.93    196.6   YES
network   23.127833    113.263941       4.0      2.93    196.6   YES
fused     23.127833    113.263941       4.0      2.93    196.6   YES
passive   (no fix)

=== motion ===  moved 5.13 m in 1.40 s  ->  3.66 m/s (reported vel 2.93)
```

三个 provider 全部被接管，坐标在推进。

停止 / 撤销授权：

```powershell
.\install.ps1 -Stop
```

---

## 小米 / HyperOS 专用的两个坑

**1 · `adb install` 报 `INSTALL_FAILED_USER_RESTRICTED: Install canceled by user`**

即使开发者选项全开、`persist.security.adbinstall=1`，HyperOS 依然可能拒绝 `adb install`。这和屏幕锁、USB 调试授权都无关，是 MIUI 安装器自己的开关。

两条路：

- `install.ps1` 走的是 `pm install-create` / `pm install-write` / `pm install-commit` 三段式，这条路不被那个开关拦，实测可用。
- 或者手动开：设置 → 更多设置 → 开发者选项 → **USB 安装**（打开）。或者把 APK 推到 `/sdcard/Download/` 用文件管理器点开装。

**2 · 每次重建后重装报签名不一致**

v1.0 的 build.ps1 把 keystore 生成在临时目录里，每次构建都是新密钥，`adb install -r` 必然报 `signatures do not match`。v1.1 已把 keystore 固定到 `C:\Temp\runloc-keystore\runloc.keystore`，重复构建签名保持一致。

---

## 实测记录

设备：Xiaomi 2410DPN6CC（Xiaomi 17 / HyperOS V816 / Android 17 / SDK 37）

| 项目 | 结果 |
| --- | --- |
| 安装 | `pm install-create/write/commit` 三段式成功；`adb install` 被 USER_RESTRICTED 拦 |
| `appops get android:mock_location` | `MOCK_LOCATION: allow` |
| `dumpsys package` | `ACCESS_MOCK_LOCATION` 已声明，`ACCESS_FINE_LOCATION granted=true` |
| 前台服务 | `isForeground=true foregroundId=1 types=0x00000008`（LOCATION） |
| `dumpsys location` gps | `Location[gps 23.127833,113.263941 hAcc=4.0 vel=2.93 bear=196.6 mock]` |
| `dumpsys location` network | 同上，`[mock]` |
| `dumpsys location` fused | 同上，`[mock]` |
| 坐标推进 | 1.4 s 内位移 5.13 m（含 GPS 白噪） |
| UI | 状态条「运行中」，底部实时 `lat / lng / speed / dist` 正常刷新 |

未覆盖：`passive` provider 没有独立的 last fix（它由其他 provider 顺带喂，`dumpsys` 里不落单独记录），不影响任何按 `gps` / `fused` 取点的应用。

---

## 使用注意

**真的在跑的时候**：把手机带着，让加速度计、陀螺仪、基站、WiFi 都是真值，只有 GPS 位置是伪造的。这是最难被识破的组合。

**不用管 `isMock` 标记**：`dumpsys` 里能看到 `mock` 字样，但小程序 JS 层拿不到这个字段。只有后端接了原生 SDK 才可能读到——真被拦了就换 `lsposed\` 那套改 getter 的方案。

**微信缓存定位**：小程序有时会缓存上一次定位。杀掉微信重开：

```powershell
adb shell am force-stop com.tencent.mm
```

**到里程自动停**：跑到目标里程后速度降到 0、坐标停在终点，Service 继续挂着但不推进。要再跑一次就点停止再点开始。

**后台被杀**：设置 → 应用管理 → 跑步助手 → 省电策略 → 无限制。

---

## 卸载

```powershell
.\install.ps1 -Stop
adb uninstall com.rea.runloc
```

先 Stop 再卸载。即使直接卸载，App 下次启动也会兜底清掉残留的 test provider，重启手机也能恢复。

---

## 构建

```powershell
$env:JAVA_HOME = "C:\Program Files\Java\jdk-17"
.\build.ps1
```

脚本把源码暂存到 `C:\Temp\runloc-build` 再编译——aapt2 / d8 / apksigner 在本机打不开含中文和空格的路径，这是唯一的绕法。keystore 单独存在 `C:\Temp\runloc-keystore`，重建不换签名。

验证链：`aapt2 compile` → `aapt2 link` → `javac` → `d8` → `aapt add` → `zipalign` → `apksigner`，`apksigner verify` 输出 v2 ✓ v3 ✓。
