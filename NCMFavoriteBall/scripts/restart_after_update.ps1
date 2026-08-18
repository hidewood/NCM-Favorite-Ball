$ErrorActionPreference = "SilentlyContinue"

$Root = Split-Path -Parent $PSScriptRoot
$Launcher = Join-Path $Root "launcher.py"

$Processes = Get-CimInstance Win32_Process |
    Where-Object {
        ($_.Name -eq "pythonw.exe" -or $_.Name -eq "python.exe") -and
        $_.CommandLine -and
        $_.CommandLine.Contains($Launcher)
    }

foreach ($Proc in $Processes) {
    Stop-Process -Id $Proc.ProcessId -Force
}

Start-Sleep -Milliseconds 500

$Ready = Join-Path $Root "data\app.ready"
if (Test-Path $Ready) {
    Remove-Item $Ready -Force
}

$StartBat = Join-Path $Root "Start_NCMFavoriteBall.bat"
Start-Process -FilePath $StartBat -WorkingDirectory $Root
