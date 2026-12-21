@echo off
cd /d "%~dp0"
echo.
echo  ==========================================
echo   Steam Library Chinese Patch
echo  ==========================================
echo.
echo  [1/2] Writing Chinese names into Steam library...
python "%~dp0src\patch_steam.py" --close --apply --launch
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
