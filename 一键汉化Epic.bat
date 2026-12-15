@echo off
cd /d "%~dp0"
echo.
echo  ==========================================
echo   Epic Library Chinese Patch
echo  ==========================================
echo.
echo  [1/2] Writing Chinese names into Epic cache...
tasklist /FI "IMAGENAME eq EpicGamesLauncher.exe" 2>nul | find /I "EpicGamesLauncher.exe" >nul
if %errorlevel%==0 (
    echo        Epic is running, closing it first...
    powershell -NoProfile -WindowStyle Hidden -Command "Get-Process EpicGamesLauncher,msedgewebview2 -ErrorAction SilentlyContinue | Stop-Process -Force; Start-Sleep -Seconds 5"
)
python patch_cache.py --apply
echo.
echo  [2/2] Starting Epic...
powershell -NoProfile -WindowStyle Hidden -Command "Start-Process -FilePath '%LOCALAPPDATA%\Epic Games\Launcher\EpicGamesLauncher.exe'"
echo.
echo  [OK] Done. To edit names manually, run epiccn_gui.py
timeout /t 4 /nobreak >nul
exit
