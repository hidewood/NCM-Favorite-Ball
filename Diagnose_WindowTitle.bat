@echo off
setlocal
cd /d "%~dp0"
set "PY=%~dp0.runtime\python\python.exe"
if not exist "%PY%" goto NO_PY
"%PY%" "%~dp0diagnose_window_title.py"
echo.
pause
goto END
:NO_PY
echo Portable Python was not found.
pause
:END
endlocal
