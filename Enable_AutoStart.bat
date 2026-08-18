@echo off
setlocal
cd /d "%~dp0"
set "PY=%~dp0.runtime\python\python.exe"
if not exist "%PY%" goto NO_PY
"%PY%" -m app.autostart enable
if errorlevel 1 goto FAILED
echo Auto-start watcher enabled.
pause
goto END
:NO_PY
echo Portable Python was not found. Start the app once first.
pause
goto END
:FAILED
echo Failed to enable auto-start.
pause
:END
endlocal
