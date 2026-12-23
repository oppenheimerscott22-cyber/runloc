# runloc —— 汇海跑步 / 小海悦动 校园跑工具集

针对「汇海跑步（校园惠跑 / 小海悦动）」小程序的一套本地工具：定位模拟（无 root APK / LSPosed / Frida）与成绩直传（PC 微信 token → 后端 `uploadRecord`）。

> 仅供学习与本地研究使用。文档中的学号、姓名、手机号、账号 ID 等已替换为占位符（`<姓名>`、`20XXXXXXXXXX`、`<手机号>`…）。

## 目录

```
portable/                     ★ 成绩直传工具（便携版，任意 Windows 电脑可用）
  run_tool.bat                入口：自动找 Python（py -3 / PATH / 常见目录 / 同目录 python\）
  config.json                 host / tenant_id / task_name / daily_cap / chunk_default
  tools/run_tool.py           主程序：status / token / fill / one
  tools/run_upload.py         构造并上传一条记录
  tools/wxtoken.py            扫 WeChatAppEx.exe 内存取 accessToken
  tools/watch_token.py        轮询等 token
  使用说明.txt
run_tool-portable.zip         便携版打包（拷到别的电脑解压即用）
run_tool.bat                  本机版入口（对应 tools/）
tools/                        本机版脚本（含 net_tools.py 抓包/回放、track_gen.py 轨迹生成等）
apk/                          无 root 定位模拟 APK 源码（com.rea.runloc，minSdk 24）
frida/hook_loc.js             Frida 4 层 hook 脚本
lsposed/                      LSPosed 模块源码（Hook.java）
*.md                          各阶段交接单与说明
```

## 快速开始（便携版直传）

1. 电脑登录 PC 微信，从**企业微信联系人入口**打开一次「汇海跑步」小程序，停在小程序页。
2. 双击 `portable\run_tool.bat`。
3. 菜单：`1 查看进度` → `3 刷到指定公里数` → 输入目标（如 `82`）。

命令行等价：

```powershell
run_tool.bat status
run_tool.bat token
run_tool.bat fill 82
run_tool.bat fill 82 --chunk 3000
run_tool.bat one 3000 2026-12-12
```

配置在 `portable/config.json`：`host`、`tenant_id`、`task_name`、`daily_cap`、`chunk_default`。

## 定位模拟（Android）

| 路线 | 目录 | 前置 |
|---|---|---|
| 无 root APK `com.rea.runloc` | `apk/`（`build.ps1` aapt2+javac+d8 直编） | 开发者选项里选模拟位置应用，或 `adb shell appops set com.rea.runloc android:mock_location allow` |
| LSPosed 模块 | `lsposed/`（`build.ps1`） | root + LSPosed，作用域勾 微信 + `com.huihai.touristrunning` |
| Frida | `frida/hook_loc.js` | root + frida-server |

## 工具一览（tools/）

| 文件 | 作用 |
|---|---|
| `run_tool.py` | 成绩直传主程序（status / token / fill / one） |
| `run_upload.py` | 构造一条记录并 POST `uploadRecord` |
| `wxtoken.py` | 从 `WeChatAppEx.exe` 内存里取有效 `accessToken` |
| `watch_token.py` | 轮询等 token |
| `batch_upload.py` | 旧的批量清单脚本 |
| `net_tools.py` | mitmproxy addon + 协议回放 |
| `track_gen.py` | 轨迹生成器（直行 / 操场绕圈 / 回放格式） |
| `wxapkg_decrypt.py` | 小程序包解密解包 |
| `probe_*.py` / `scan_wxmem*.py` | 探测脚本 |

## 已知规则（工具内置）

- 每天最多 2 条有效记录（按 `playStartTime` 的日期算），超出判 `playStatus 7`。
- 单条最多计 `taskDistanceMax`（本任务 6000 m）。
- 任务名、taskId、打卡点 `checkInPointList`、`checkInDotNumber` 运行时从任务列表实时读，不写死。
