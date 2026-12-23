# build.ps1 -- runloc APK builder (no Gradle)
# aapt2/d8/apksigner cannot open non-ASCII paths on this box, so everything is
# compiled under C:\Temp\runloc-build and only the signed APK is copied back.

# native tools write progress to stderr; keep going and rely on $LASTEXITCODE
$ErrorActionPreference = "Continue"

$SDK   = "$env:LOCALAPPDATA\Android\Sdk"
$BT    = Join-Path $SDK "build-tools\34.0.0"
$JAR   = Join-Path $SDK "platforms\android-34\android.jar"
$JDK   = "C:\Program Files\Java\jdk-17"
$JAVAC = Join-Path $JDK "bin\javac.exe"
$KEYT  = Join-Path $JDK "bin\keytool.exe"

$ROOT  = $PSScriptRoot
$W     = "C:\Temp\runloc-build"
$OUT   = Join-Path $ROOT "..\out"

Write-Host "=== 0. stage to ASCII path ==="
if (Test-Path $W) { Remove-Item $W -Recurse -Force }
New-Item -ItemType Directory -Force -Path $W | Out-Null
Copy-Item "$ROOT\src" -Destination $W -Recurse -Force
Copy-Item "$ROOT\res" -Destination $W -Recurse -Force
Copy-Item "$ROOT\AndroidManifest.xml" -Destination $W -Force
if (-not (Test-Path $OUT)) { New-Item -ItemType Directory -Force -Path $OUT | Out-Null }

$B = Join-Path $W "build"
New-Item -ItemType Directory -Force -Path $B, "$B\gen", "$B\classes", "$B\dex" | Out-Null

Write-Host "=== 1. aapt2 compile res ==="
& "$BT\aapt2.exe" compile --dir "$W\res" -o "$B\res.zip"
if ($LASTEXITCODE -ne 0) { throw "aapt2 compile failed" }

Write-Host "=== 2. aapt2 link ==="
& "$BT\aapt2.exe" link `
    -o "$B\base.apk" `
    -I $JAR `
    --manifest "$W\AndroidManifest.xml" `
    -R "$B\res.zip" `
    --java "$B\gen" `
    --min-sdk-version 24 `
    --target-sdk-version 34 `
    --version-code 5 `
    --version-name "1.4" `
    --auto-add-overlay
if ($LASTEXITCODE -ne 0) { throw "aapt2 link failed" }

Write-Host "=== 3. javac ==="
$srcs = @()
$srcs += (Get-ChildItem "$W\src" -Recurse -Filter *.java | ForEach-Object { $_.FullName })
$srcs += (Get-ChildItem "$B\gen" -Recurse -Filter *.java | ForEach-Object { $_.FullName })
& $JAVAC -source 8 -target 8 -encoding UTF-8 -nowarn -Xlint:none `
    -cp $JAR -d "$B\classes" @srcs
if ($LASTEXITCODE -ne 0) { throw "javac failed" }

Write-Host "=== 4. d8 ==="
$cls = (Get-ChildItem "$B\classes" -Recurse -Filter *.class | ForEach-Object { $_.FullName })
& "$BT\d8.bat" --release --min-api 24 --lib $JAR --output "$B\dex" @cls
if ($LASTEXITCODE -ne 0) { throw "d8 failed" }
if (-not (Test-Path "$B\dex\classes.dex")) { throw "classes.dex not produced" }

Write-Host "=== 5. add classes.dex ==="
Push-Location "$B\dex"
& "$BT\aapt.exe" add "$B\base.apk" "classes.dex"
$rc = $LASTEXITCODE
Pop-Location
if ($rc -ne 0) { throw "aapt add failed" }

Write-Host "=== 6. zipalign ==="
& "$BT\zipalign.exe" -f -p 4 "$B\base.apk" "$B\aligned.apk"
if ($LASTEXITCODE -ne 0) { throw "zipalign failed" }

Write-Host "=== 7. keystore ==="
# keystore must survive rebuilds, otherwise every build gets a new signature and
# "adb install -r" fails with INSTALL_FAILED_UPDATE_INCOMPATIBLE
$ksStore = "C:\Temp\runloc-keystore"
if (-not (Test-Path $ksStore)) { New-Item -ItemType Directory -Force -Path $ksStore | Out-Null }
$ksPersist = Join-Path $ksStore "runloc.keystore"
if (-not (Test-Path $ksPersist)) {
    & $KEYT -genkeypair -v `
        -keystore $ksPersist `
        -storepass android -keypass android `
        -alias runloc -keyalg RSA -keysize 2048 -validity 10950 `
        -dname "CN=runloc, O=lab, C=CN" 2>&1 | Out-Null
}
$ks = Join-Path $B "runloc.keystore"
Copy-Item $ksPersist $ks -Force

Write-Host "=== 8. sign ==="
$signed = Join-Path $B "runloc-signed.apk"
if (Test-Path $signed) { Remove-Item $signed -Force }
& "$BT\apksigner.bat" sign `
    --ks $ks --ks-pass pass:android --key-pass pass:android `
    --v1-signing-enabled true --v2-signing-enabled true --v3-signing-enabled true `
    --min-sdk-version 24 `
    --out $signed "$B\aligned.apk"
if ($LASTEXITCODE -ne 0) { throw "apksigner failed" }

Write-Host "=== 9. verify ==="
& "$BT\apksigner.bat" verify --verbose --min-sdk-version 24 $signed

$final = Join-Path $OUT "runloc-v1.4.apk"
if (Test-Path $final) { Remove-Item $final -Force }
Copy-Item $signed $final -Force

$f = Get-Item $final
Write-Host ""
Write-Host ("OK  {0}  {1} KB  sha256={2}" -f $f.FullName, [int]($f.Length/1KB),
    (Get-FileHash $f.FullName -Algorithm SHA256).Hash.ToLower())
