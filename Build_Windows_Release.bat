@echo off
setlocal
cd /d "%~dp0"
python -m pip install --upgrade "pyinstaller>=6.15,<7"
if errorlevel 1 goto FAILED
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\build_release.ps1"
if errorlevel 1 goto FAILED
echo.
echo Build finished. See release folder.
pause
goto END
:FAILED
echo.
echo Build failed.
pause
:END
endlocal
