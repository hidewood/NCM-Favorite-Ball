$ErrorActionPreference = "Continue"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$Python = Join-Path $Root ".runtime\python\python.exe"

Write-Host "=== NCM Favorite Ball Diagnose ==="
Write-Host "Root: $Root"
Write-Host "Python exists:" (Test-Path $Python)
Write-Host "Node exists:" (Test-Path (Join-Path $Root ".runtime\node\node.exe"))
Write-Host "API exists:" (Test-Path (Join-Path $Root "vendor\api-enhanced\app.js"))
Write-Host ""

if (Test-Path $Python) {
    & $Python -c "from app.config import Config; from app.cloudmusic_control import find_executable,diagnostic_state; from app.process_watcher import is_netease_running; c=Config(); print('cloudmusic_exe =', find_executable(c)); print('netease_running =', is_netease_running()); print('cdp =', diagnostic_state(c)); print('cookie_saved =', bool(c.get_cookie()))"
    Write-Host ""
    & $Python -c "from app.config import Config; from app.media_session import get_now_playing; c=Config(); print(get_now_playing(c))"
}


Write-Host ""
$readyPath = Join-Path $Root "data\app.ready"
Write-Host "GUI ready file:" (Test-Path $readyPath)
if (Test-Path $readyPath) {
    Write-Host "GUI ready content:"
    Get-Content $readyPath
}

Write-Host ""
Write-Host "Python sys.path:"
if (Test-Path $Python) {
    & $Python -c "import sys; print(*sys.path, sep='\n')"
}

Write-Host ""
Write-Host "App startup log:"
$startupLog = Join-Path $Root "data\app_startup.log"
if (Test-Path $startupLog) {
    Get-Content $startupLog -Tail 50
} else {
    Write-Host "(no startup log)"
}

Write-Host ""
Write-Host "API log tail:"
$log = Join-Path $Root "data\api.log"
if (Test-Path $log) {
    Get-Content $log -Tail 30
} else {
    Write-Host "(no log)"
}
Read-Host "Press Enter to close"
