# install.ps1 -- one-shot deploy: install + grant + launch
#
# Xiaomi/HyperOS blocks "adb install" with INSTALL_FAILED_USER_RESTRICTED unless
# the user manually enables 开发者选项 → USB 安装. This script goes through
# pm install-create / install-write / install-commit instead, which is not gated
# by that switch.
#
# Usage:
#   .\install.ps1                 # install out\runloc-v1.1.apk, grant, launch
#   .\install.ps1 -Apk <path>     # specific apk
#   .\install.ps1 -Stop           # just stop the service

param(
    [string]$Apk = "",
    [string]$Serial = "",
    [switch]$Stop
)

$ErrorActionPreference = "Continue"

$SDK = "$env:LOCALAPPDATA\Android\Sdk"
$ADB = Join-Path $SDK "platform-tools\adb.exe"
$ROOT = $PSScriptRoot
$PKG = "com.rea.runloc"

if (-not (Test-Path $ADB)) { throw "adb not found: $ADB" }
if (-not $Apk) { $Apk = Join-Path $ROOT "..\out\runloc-v1.1.apk" }
if (-not (Test-Path $Apk)) { throw "apk not found: $Apk" }

$ADBARG = @()
if ($Serial) { $ADBARG = @("-s", $Serial) }

function A { & $ADB @ADBARG @args }

Write-Host "=== device ==="
$devs = (A devices) | Select-String "^\S+\s+device$"
if (-not $devs) { throw "no authorized device. unlock the phone and accept the USB debugging prompt." }
$devs | ForEach-Object { Write-Host "  $_" }

$model = (A shell getprop ro.product.model).Trim()
$rel = (A shell getprop ro.build.version.release).Trim()
$sdkv = (A shell getprop ro.build.version.sdk).Trim()
Write-Host "  $model  Android $rel (SDK $sdkv)"

if ($Stop) {
    A shell am force-stop $PKG
    A shell appops set $PKG android:mock_location default
    Write-Host "stopped + revoked mock_location op"
    return
}

$size = (Get-Item $Apk).Length
Write-Host "=== install ($([int]($size/1KB)) KB) ==="

# preferred path: PackageInstaller session, works on HyperOS with USB-install off
A push $Apk /data/local/tmp/runloc.apk | Out-Null
$create = A shell pm install-create -r -t -S $size
$create | Write-Host
$sid = ($create | Select-String -Pattern "\[(\d+)\]").Matches.Groups[1].Value
if ($sid) {
    A shell pm install-write $sid base /data/local/tmp/runloc.apk | Write-Host
    $commit = A shell pm install-commit $sid
    $commit | Write-Host
} else {
    Write-Host "session create failed, fallback to adb install"
    A install -r -t $Apk | Write-Host
}

$installed = (A shell pm list packages $PKG) -match $PKG
if (-not $installed) {
    Write-Host ""
    Write-Host "install failed. On Xiaomi: 设置 → 更多设置 → 开发者选项 → USB 安装 → 打开"
    Write-Host "or push the apk to /sdcard/Download and tap it in the file manager."
    return
}

Write-Host "=== grant ==="
A shell appops set $PKG android:mock_location allow
A shell pm grant $PKG android.permission.ACCESS_FINE_LOCATION     2>$null
A shell pm grant $PKG android.permission.ACCESS_COARSE_LOCATION   2>$null
A shell pm grant $PKG android.permission.POST_NOTIFICATIONS       2>$null
$op = (A shell appops get $PKG android:mock_location) -join " "
Write-Host "  $op"

Write-Host "=== launch ==="
A shell am force-stop $PKG
A shell am start -n "$PKG/.MainActivity" | Write-Host
Write-Host ""
Write-Host "App is up. Fill start lat/lng + km + pace, tap 开始."
Write-Host "Verify from PC:  .\verify.ps1"
