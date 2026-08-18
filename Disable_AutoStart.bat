@echo off
setlocal
cd /d "%~dp0"
set "PY=%~dp0.runtime\python\python.exe"
if not exist "%PY%" goto NO_PY
"%PY%" -m app.autostart disable
echo Auto-start watcher disabled.
pause
goto END
:NO_PY
echo Portable Python was not found.
pause
:END
endlocal
