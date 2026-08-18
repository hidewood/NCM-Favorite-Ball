@echo off
setlocal
cd /d "%~dp0"
set "PS=%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe"
if not exist "%PS%" goto NO_POWERSHELL
"%PS%" -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\bootstrap.ps1"
set RC=%ERRORLEVEL%
if %RC% EQU 0 goto END
echo.
echo NCM Favorite Ball failed to start. Error code: %RC%
echo Please keep this window and send the output to ChatGPT.
pause
goto END
:NO_POWERSHELL
echo Windows PowerShell was not found.
pause
:END
endlocal
