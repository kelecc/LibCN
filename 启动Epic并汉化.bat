@echo off
cd /d "%~dp0"

set "EPIC_EXE=%LOCALAPPDATA%\Epic Games\Launcher\EpicGamesLauncher.exe"
set "WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS=--remote-debugging-port=9333"

echo.
echo  ==========================================
echo   Epic Library Chinese Patch
echo  ==========================================
echo.

tasklist /FI "IMAGENAME eq EpicGamesLauncher.exe" 2>nul | find /I "EpicGamesLauncher.exe" >nul
if %errorlevel%==0 (
    echo [1/2] Epic is running, inject directly...
) else (
    echo [1/2] Starting Epic with debug port...
    powershell -NoProfile -WindowStyle Hidden -Command "Start-Process -FilePath '%EPIC_EXE%'; Start-Sleep -Seconds 3"
)

echo [2/2] Waiting for UI and injecting...
node inject_once.js
if %errorlevel%==0 (
    echo.
    echo  [OK] Chinese names applied. You can close this window.
    echo       Injection disappears when Epic closes. No process stays.
) else (
    echo.
    echo  [FAIL] Injection failed, code %errorlevel%
    echo         If Epic is running, just run this script again.
    pause
)
exit
