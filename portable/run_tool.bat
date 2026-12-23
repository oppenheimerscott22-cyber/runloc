@echo off
setlocal EnableExtensions
chcp 65001 >nul
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "PY="

rem 1) py launcher
py -3 --version >nul 2>&1
if not errorlevel 1 set "PY=py -3"

rem 2) python on PATH, skipping the WindowsApps store stub
if not defined PY (
  for /f "delims=" %%P in ('where python 2^>nul') do (
    if not defined PY (
      echo "%%~fP" | find /i "WindowsApps" >nul
      if errorlevel 1 set "PY=%%~fP"
    )
  )
)

rem 3) common install locations (per-user / all-users)
if not defined PY (
  for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python3*" "%ProgramFiles%\Python3*" "%LOCALAPPDATA%\Python\pythoncore-*") do (
    if not defined PY if exist "%%~fD\python.exe" set "PY=%%~fD\python.exe"
  )
)

rem 4) python dropped next to this bat (python\python.exe)
if not defined PY if exist "%~dp0python\python.exe" set "PY=%~dp0python\python.exe"

if not defined PY (
  echo [ERROR] Python 3 not found. Install Python 3.8+ with "Add to PATH", or put python.exe into "%~dp0python\".
  pause
  exit /b 9
)

%PY% -X utf8 "%~dp0tools\run_tool.py" %*
set "RC=%ERRORLEVEL%"
if "%~1"=="" (echo. & pause)
exit /b %RC%
