# 小米 17（haotian / 2410DPN6CC）解锁 BL + Root 步骤

设备实测（2026-12-19，`adb -s 51282b96 shell getprop`）：

```
ro.product.device        = haotian
ro.product.model         = 2410DPN6CC
ro.soc.model             = SM8750        (骁龙 8 Elite)
ro.build.version.release = 17
ro.mi.os.version.name    = OS4.0
ro.build.version.incremental = OS4.0.4.0.XOBCNXM
ro.boot.flash.locked     = 1             (1 = 未解锁)
ro.boot.vbmeta.device_state = locked
ro.boot.verifiedbootstate   = green
developer_settings / adb_enabled = 1     (开发者选项、USB 调试已开)
```

---

## 0 · 解锁前必看：会清空数据，小程序登录会一起没

- 首次解锁 BL 会**强制清空全部用户数据**（短信、微信聊天记录、所有 App 数据）。
- 微信小程序「汇海跑步」的自动登录靠小程序 storage 里的 `accountPassword`（学号+密码）和 `crmToken`，都在 `/data/data/com.tencent.mm/...` 里 → **解锁后被清空**。
- 而这个学生号：短信登录报「用户不存在」（学生会员未绑定手机号），学号密码已忘、只剩 **2 次**尝试。
- 所以顺序建议：**先找<班主任>老师重置学号密码**（或找老师要一个能用的号），再解锁；否则解锁后小程序只能停在登录页。
- 可选：解锁前用微信「聊天记录迁移」把聊天迁到 PC 版，但小程序本地 storage 不会随聊天迁移，别指望它。

---

## 1 · 手机端：打开解锁资格（5 分钟）

1. 插入 SIM 卡，数据网络打开，登录你的小米账号（设置 → 小米账号）。
2. 设置 → 我的设备 → 全部参数与信息 → 连点「OS 版本」7 次 → 提示已开启开发者选项。
3. 设置 → 更多设置 → 开发者选项 →
   - 打开「OEM 解锁」（如果灰着，先登录小米账号并联网）
   - 打开「USB 调试」「USB 调试（安全设置）」
4. 设置 → 更多设置 → **设备解锁状态** → 点「绑定账号和设备」→ 按提示联网确认绑定成功。
   - 这一步完成才会开始计等待期（HyperOS 通常要 **168 小时 / 7 天**，以页面显示为准）。
5. 记下页面上的「解锁资格」状态与到期时间。

---

## 2 · 小米社区：申请 + 答题

1. 装/开 **小米社区** App（`com.xiaomi.vipaccount`），用同一小米账号登录。
2. 进「我的 → 我的服务（或服务中心）→ BL 解锁申请」（入口名字随版本略有差异，搜「解锁」即可）。
3. 条件（HyperOS 2/3 起的规则，HyperOS 4 以页面为准）：
   - 小米社区账号等级 ≥ 5 级（签到、发帖、回帖攒成长值）
   - 账号实名认证、绑定手机号
   - 该账号名下可解锁设备数量未满
4. 做解锁**答题**：题目是刷机/风险常识，通常需 ≥ 80 分才过；答错有冷却时间（10 分钟~1 小时）。
5. 通过后，页面提示等待（如「7 天后可解锁」）。等够时间回到第 1 步页面确认「已具备解锁资格」。

---

## 3 · PC 上解锁（MiUnlock 小米解锁工具）

1. PC 下载「小米解锁工具」`miflash_unlock`（小米社区/官网，解压即用），登录**同一个小米账号**（扫码）。
2. 手机关机 → 按住 **音量下 + 电源** 进 Fastboot（屏幕出现 FASTBOOT 兔子）。
3. USB 连 PC，工具识别到设备 → 点「解锁手机」→ 弹「会清除全部数据」→ 确认。
4. 等 1~3 分钟，手机自动重启并清数据。
5. 验证（手机开机后打开 USB 调试）：

```powershell
& adb -s 51282b96 shell getprop ro.boot.flash.locked   # 期望 0
& adb -s 51282b96 reboot bootloader
fastboot getvar unlocked                               # 期望 yes
fastboot reboot
```

---

## 4 · Root：Magisk 修补 init_boot（SM8750 / Android 17 走 init_boot）

### 4.1 取同版本固件里的 init_boot.img

- 固件版本必须**完全一致**：`OS4.0.4.0.XOBCNXM`（haotian，国行）。
- 来源：小米官方 ROM 下载页，或 xiaomifirmwareupdater.com → miui/haotian → 选 `OS4.0.4.0.XOBCNXM` 的 **fastboot 包**（`.tgz`）。
- 解出 `init_boot.img`（包内是 `payload.bin`）：

```powershell
# payload-dumper-go 需先装，或到 github：ssut/payload-dumper-go releases 下 Windows 版
payload-dumper-go.exe -p init_boot payload.bin -o out
# 得到 out\init_boot.img
```

> 备用分区：`boot.img` 同包可提（APatch / KernelSU 要用 boot；Magisk 在 Android 13+ 的 GKI 设备上刷 `init_boot`）。

### 4.2 Magisk 修补

1. 手机装 Magisk App：<https://github.com/topjohnwu/Magisk/releases> 取 `Magisk-vXX.apk`。
2. App → 「安装」→ 「选择并修补一个文件」→ 选刚才 `init_boot.img` → 生成 `Download/magisk_patched-XXXXX.img`。
3. 拉回 PC 并刷入：

```powershell
& adb -s 51282b96 pull /sdcard/Download/magisk_patched-XXXXX.img C:\Temp\
& adb -s 51282b96 reboot bootloader
fastboot flash init_boot C:\Temp\magisk_patched-XXXXX.img
fastboot reboot
```

4. 开机后 Magisk App 应显示「已安装 XX」。设置里打开 **Zygisk → 重启**（LSPosed 依赖 Zygisk）。

### 4.3 备选

- **KernelSU Next**：GKI 内核（SM8750 6.6），用同版本 boot.img 或 AnyKernel3 包刷入，手机装 KernelSU Next 管理器即可。
- **APatch**：直接用 `boot.img` 打补丁，带超级密码，适合不想动 init_boot 的。

---

## 5 · LSPosed + 现成模块跑起来

1. 装 **LSPosed**（Zygisk 版；Magisk 已开 Zygisk）→ 重启。
2. 装现成模块：`D:\新建文件夹 (2)\runloc\out\runloc-lsposed-v2.0.apk`（16.5 KB）。
3. LSPosed 管理器 → 模块 → 启用「runloc」→ 作用域勾 `com.tencent.mm`（微信）→ 重启微信。
4. 打开 `com.rea.runloc` 开 mock（1Hz，参见 `交接单.md` §3），进小程序跑步页。LSPosed 模块会改 `Location.isMock()` / getter（v2.0 已实现 L1~L4，L5 GnssMeasurementsEvent 尚未实现，若仍被过滤补 L5）。
5. 验证 root：

```powershell
& adb -s 51282b96 shell su -c id                        # uid=0(root)
& adb -s 51282b96 shell "su -c 'ls /data/data/com.tencent.mm'"
```

---

## 6 · Root 之后顺手能干的另一件事（拿 token 走协议）

拿到 root 后，微信的小程序 storage 可读：

```powershell
& adb -s 51282b96 shell "su -c 'ls -la /data/data/com.tencent.mm/MicroMsg/*/appbrand'"
# 在 appbrand 下找 wx191dae1aa71e26f7 的 storage（mmkv / sharedprefs），grep crmToken / accessToken / accountPassword
& adb -s 51282b96 shell "su -c 'grep -rl accessToken /data/data/com.tencent.mm/ 2>/dev/null | head'"
```

拿到 `accessToken` 与 `apiBaseUrl`（`https://runapi.hxhh.tech/app-api`）后，按 `交接单.md` §7-A 直接拉 `app-api/v3/api-docs`、找打卡/轨迹接口，用 `tools\track_gen.py` 造轨迹直发，不必再跟 GPS/mock 过滤纠缠。
