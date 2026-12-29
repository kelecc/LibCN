@echo off
cd /d "%~dp0"
echo.
echo  ==========================================
echo   Epic Library Chinese Patch
echo  ==========================================
echo.
echo  Writing Chinese names into Epic cache and starting Epic...
tasklist /FI "IMAGENAME eq EpicGamesLauncher.exe" 2>nul | find /I "EpicGamesLauncher.exe" >nul
if %errorlevel%==0 (
    echo        Epic is running, closing it first...
    taskkill /F /T /IM EpicGamesLauncher.exe >nul 2>&1
    timeout /t 3 /nobreak >nul
)
python "%~dp0src\patch_cache.py" --apply --launch
if errorlevel 1 (
    echo.
    echo  [FAIL] Could not patch the cache. See messages above.
    pause
    exit /b 1
)
echo.
echo  [OK] Done. To edit names manually, run libcn_gui.py
timeout /t 4 /nobreak >nul
exit /b 0
