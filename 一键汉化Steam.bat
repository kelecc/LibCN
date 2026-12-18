@echo off
cd /d "%~dp0"
echo.
echo  ==========================================
echo   Steam Library Chinese Patch
echo  ==========================================
echo.
echo  [1/2] Writing Chinese names into Steam library...
tasklist /FI "IMAGENAME eq steam.exe" 2>nul | find /I "steam.exe" >nul
if %errorlevel%==0 (
    echo        Steam is running, closing it first...
    taskkill /F /T /IM steam.exe >nul 2>&1
    timeout /t 3 /nobreak >nul
)
python "%~dp0src\patch_steam.py" --apply --launch
if errorlevel 1 (
    echo.
    echo  [FAIL] Could not patch the Steam library. See messages above.
    pause
    exit /b 1
)
echo.
echo  [OK] Done. To edit names manually, run libcn_gui.py
timeout /t 4 /nobreak >nul
exit /b 0
