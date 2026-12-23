# verify.ps1 -- prove the system is serving the fake track
#
# Readings come from dumpsys location: per-provider coordinate, accuracy, speed,
# bearing and the mock flag. Two samples one interval apart show whether the
# coordinate is actually advancing.
#
# ASCII only: Windows PowerShell 5.1 decodes BOM-less UTF-8 as GBK and mangles
# quotes / braces when CJK text is present.

param(
    [string]$Serial = "",
    [int]$Rounds = 2,
    [int]$IntervalMs = 1200
)

$ErrorActionPreference = "Continue"

$SDK = "$env:LOCALAPPDATA\Android\Sdk"
$ADB = Join-Path $SDK "platform-tools\adb.exe"
$PKG = "com.rea.runloc"

if (-not (Test-Path $ADB)) { throw "adb not found: $ADB" }
$ADBARG = @()
if ($Serial) { $ADBARG = @("-s", $Serial) }
function A { & $ADB @ADBARG @args }

function Read-Fix {
    $dump = (A shell dumpsys location) -join "`n"
    $res = @{}
    foreach ($prov in @("gps", "network", "fused", "passive")) {
        $lineRx = [regex]("last location=Location\[" + $prov + "([^\]]*)\]")
        $m = $lineRx.Match($dump)
        if (-not $m.Success) { continue }
        $body = $m.Groups[1].Value
        $ll = [regex]::Match($body, "^\s*(-?\d+\.\d+),(-?\d+\.\d+)")
        if (-not $ll.Success) { continue }
        $accM = [regex]::Match($body, "hAcc=([\d.]+)")
        $velM = [regex]::Match($body, "vel=([\d.]+)")
        $brM = [regex]::Match($body, "bear=(-?[\d.]+)")
        $res[$prov] = [pscustomobject]@{
            Lat   = [double]$ll.Groups[1].Value
            Lng   = [double]$ll.Groups[2].Value
            Acc   = if ($accM.Success) { [double]$accM.Groups[1].Value } else { 0.0 }
            Speed = if ($velM.Success) { [double]$velM.Groups[1].Value } else { 0.0 }
            Bear  = if ($brM.Success) { [double]$brM.Groups[1].Value } else { 0.0 }
            Mock  = ($body -match "\bmock\b")
        }
    }
    return $res
}

Write-Host "=== service state ==="
$svc = (A shell dumpsys activity services $PKG) -join "`n"
$fg = [regex]::Match($svc, "isForeground=true\s+foregroundId=(\d+)\s+types=(\S+)")
if ($fg.Success) {
    Write-Host ("  MockService: foreground id=" + $fg.Groups[1].Value + "  types=" + $fg.Groups[2].Value + "  (0x8 = LOCATION)")
} elseif ($svc -match "ServiceRecord") {
    Write-Host "  MockService: created but NOT foreground"
} else {
    Write-Host "  MockService: not running -- open the app and tap START"
}

$snaps = @()
$tStart = Get-Date
for ($i = 0; $i -lt $Rounds; $i++) {
    if ($i -gt 0) { Start-Sleep -Milliseconds $IntervalMs }
    $snaps += ,(Read-Fix)
}
$tEnd = Get-Date
$actualSec = ($tEnd - $tStart).TotalSeconds

Write-Host ""
Write-Host "=== provider fixes ==="
Write-Host ("{0,-9} {1,-12} {2,-12} {3,7} {4,9} {5,8} {6,5}" -f "provider", "lat", "lng", "acc_m", "vel_mps", "bearing", "mock")
foreach ($prov in @("gps", "network", "fused", "passive")) {
    $f = $snaps[-1][$prov]
    if (-not $f) {
        Write-Host ("{0,-9} (no fix)" -f $prov)
        continue
    }
    $mockTxt = "no"
    if ($f.Mock) { $mockTxt = "YES" }
    $line = "{0,-9} {1,-12:F6} {2,-12:F6} {3,7:F1} {4,9:F2} {5,8:F1} {6,5}" -f $prov, $f.Lat, $f.Lng, $f.Acc, $f.Speed, $f.Bear, $mockTxt
    Write-Host $line
}

if ($snaps.Count -ge 2) {
    $a = $snaps[0]["gps"]
    $b = $snaps[-1]["gps"]
    if ($a -and $b) {
        $dLat = ($b.Lat - $a.Lat) * 111320.0
        $dLng = ($b.Lng - $a.Lng) * 111320.0 * [math]::Cos($a.Lat * [math]::PI / 180.0)
        $dm = [math]::Sqrt($dLat * $dLat + $dLng * $dLng)
        $dt = $actualSec
        if ($dt -le 0) { $dt = 1.0 }
        Write-Host ""
        Write-Host ("=== motion ===  moved {0:F2} m in {1:F2} s  ->  {2:F2} m/s (reported vel {3:F2})" -f $dm, $dt, ($dm / $dt), $b.Speed)
        if ($dm -lt 0.05) {
            Write-Host "  WARNING: coordinate not advancing. target distance reached, or service died."
        }
    }
}

Write-Host ""
Write-Host "=== recent location requests ==="
$log = (A shell dumpsys location)
$log | Select-String "=MI LMS= getLastLocation" | Select-Object -Last 6 | ForEach-Object { Write-Host ("  " + $_.Line.Trim()) }
