@echo off
setlocal
cd /d "%~dp0"

echo ==========================================
echo NCM Favorite Ball - API Service Diagnostic
echo ==========================================
echo.

echo [1] Portable Node
if exist ".runtime\node\node.exe" (
  echo OK: .runtime\node\node.exe
) else (
  echo MISSING: .runtime\node\node.exe
)

echo.
echo [2] api-enhanced
if exist "vendor\api-enhanced\app.js" (
  echo OK: vendor\api-enhanced\app.js
) else (
  echo MISSING: vendor\api-enhanced\app.js
)

echo.
echo [3] Port 3000
netstat -ano | findstr ":3000"

echo.
echo [4] Recent API log
if exist "data\api.log" (
  powershell -NoProfile -Command "Get-Content -Path 'data\api.log' -Tail 40"
) else (
  echo data\api.log does not exist.
)

echo.
echo ==========================================
echo You can copy this output when reporting a bug.
echo ==========================================
pause
endlocal
