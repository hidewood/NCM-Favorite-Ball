$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$PythonW = Join-Path $Root ".runtime\python\pythonw.exe"
$Integrated = Join-Path $Root "integrated_launcher.py"

if (-not (Test-Path $PythonW)) {
    throw "Portable Python is missing. Start NCM Favorite Ball once first."
}
if (-not (Test-Path $Integrated)) {
    throw "integrated_launcher.py is missing."
}

# Read the remembered CloudMusic path from project-local config.
$ConfigPath = Join-Path $Root "data\config.json"
$CloudMusicExe = $null
if (Test-Path $ConfigPath) {
    try {
        $cfg = Get-Content $ConfigPath -Raw | ConvertFrom-Json
        $CloudMusicExe = [string]$cfg.cloudmusic_exe
    } catch {}
}

if (-not $CloudMusicExe -or -not (Test-Path $CloudMusicExe)) {
    $Candidates = @(
        "$env:ProgramFiles\NetEase\CloudMusic\cloudmusic.exe",
        "${env:ProgramFiles(x86)}\NetEase\CloudMusic\cloudmusic.exe",
        "$env:LOCALAPPDATA\NetEase\CloudMusic\cloudmusic.exe",
        "$env:LOCALAPPDATA\Programs\NetEase\CloudMusic\cloudmusic.exe"
    )
    $CloudMusicExe = $Candidates | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1
}

$Desktop = [Environment]::GetFolderPath("Desktop")
$ShortcutPath = Join-Path $Desktop "网易云音乐 + 收藏球.lnk"

$Shell = New-Object -ComObject WScript.Shell
$Shortcut = $Shell.CreateShortcut($ShortcutPath)
$Shortcut.TargetPath = $PythonW
$Shortcut.Arguments = '"' + $Integrated + '"'
$Shortcut.WorkingDirectory = $Root
$Shortcut.Description = "网易云音乐 + NCM Favorite Ball"
if ($CloudMusicExe -and (Test-Path $CloudMusicExe)) {
    $Shortcut.IconLocation = $CloudMusicExe + ",0"
}
$Shortcut.Save()

Write-Host "Created:" $ShortcutPath
