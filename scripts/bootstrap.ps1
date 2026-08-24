$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$RuntimeDir = Join-Path $Root ".runtime"
$PythonDir = Join-Path $RuntimeDir "python"
$NodeDir = Join-Path $RuntimeDir "node"
$PnpmDir = Join-Path $RuntimeDir "pnpm"

$CacheDir = Join-Path $Root ".cache"
$NpmCache = Join-Path $CacheDir "npm"
$PnpmStore = Join-Path $CacheDir "pnpm-store"

$VendorDir = Join-Path $Root "vendor"
$ApiDir = Join-Path $VendorDir "api-enhanced"

$DataDir = Join-Path $Root "data"
$ReqFile = Join-Path $Root "requirements.txt"

New-Item -ItemType Directory -Force -Path $RuntimeDir, $CacheDir, $VendorDir, $DataDir | Out-Null

function Download-File {
    param(
        [Parameter(Mandatory=$true)][string]$Url,
        [Parameter(Mandatory=$true)][string]$OutFile
    )
    Write-Host "  下载: $Url" -ForegroundColor DarkGray
    Invoke-WebRequest -UseBasicParsing -Uri $Url -OutFile $OutFile
}

function Repair-PythonPath {
    $pth = Get-ChildItem $PythonDir -Filter "python*._pth" | Select-Object -First 1
    if (-not $pth) {
        throw "便携 Python 缺少 _pth 文件。"
    }

    # Python embeddable distribution resolves _pth entries relative to
    # python.exe, NOT relative to the current working directory.
    # .runtime\python -> project root is ..\..
    @(
        "python312.zip"
        "."
        "..\.."
        "Lib"
        "Lib\site-packages"
        "import site"
    ) | Set-Content -Encoding ASCII $pth.FullName
}

function Ensure-Python {
    $PythonExe = Join-Path $PythonDir "python.exe"
    if (Test-Path $PythonExe) {
        Repair-PythonPath
        return
    }

    Write-Host "[1/4] 首次准备便携 Python..." -ForegroundColor Cyan

    $arch = if ($env:PROCESSOR_ARCHITECTURE -eq "ARM64") { "arm64" } else { "amd64" }
    $zipName = "python-3.12.10-embed-$arch.zip"
    $zipPath = Join-Path $CacheDir $zipName
    $url = "https://www.python.org/ftp/python/3.12.10/$zipName"

    if (-not (Test-Path $zipPath)) {
        Download-File $url $zipPath
    }

    if (Test-Path $PythonDir) {
        Remove-Item -Recurse -Force $PythonDir
    }
    New-Item -ItemType Directory -Force -Path $PythonDir | Out-Null
    Expand-Archive -Force -Path $zipPath -DestinationPath $PythonDir

    Repair-PythonPath

    New-Item -ItemType Directory -Force -Path (Join-Path $PythonDir "Lib\site-packages") | Out-Null

    $getPip = Join-Path $CacheDir "get-pip.py"
    if (-not (Test-Path $getPip)) {
        Download-File "https://bootstrap.pypa.io/get-pip.py" $getPip
    }

    & $PythonExe $getPip --no-warn-script-location
    if ($LASTEXITCODE -ne 0) {
        throw "pip 初始化失败。"
    }
}

function Ensure-PythonDeps {
    $PythonExe = Join-Path $PythonDir "python.exe"
    $stamp = Join-Path $PythonDir ".requirements.sha256"
    $hash = (Get-FileHash -Algorithm SHA256 $ReqFile).Hash

    if ((Test-Path $stamp) -and ((Get-Content $stamp -Raw).Trim() -eq $hash)) {
        return
    }

    Write-Host "[2/4] 安装/更新 Python 依赖..." -ForegroundColor Cyan

    & $PythonExe -m pip install `
        --disable-pip-version-check `
        --no-warn-script-location `
        --upgrade `
        -r $ReqFile

    if ($LASTEXITCODE -ne 0) {
        throw "Python 依赖安装失败。"
    }

    Set-Content -Encoding ASCII $stamp $hash
}

function Ensure-Node {
    $NodeExe = Join-Path $NodeDir "node.exe"
    if (Test-Path $NodeExe) {
        return
    }

    Write-Host "[3/4] 首次准备便携 Node.js..." -ForegroundColor Cyan

    $nodeVersion = "22.23.2"
    $arch = if ($env:PROCESSOR_ARCHITECTURE -eq "ARM64") { "arm64" } else { "x64" }
    $folderName = "node-v$nodeVersion-win-$arch"
    $zipName = "$folderName.zip"
    $zipPath = Join-Path $CacheDir $zipName
    $url = "https://nodejs.org/download/release/v$nodeVersion/$zipName"

    if (-not (Test-Path $zipPath)) {
        Download-File $url $zipPath
    }

    $temp = Join-Path $RuntimeDir "_node_extract"
    Remove-Item -Recurse -Force -ErrorAction SilentlyContinue $temp
    New-Item -ItemType Directory -Force -Path $temp | Out-Null
    Expand-Archive -Force -Path $zipPath -DestinationPath $temp

    if (Test-Path $NodeDir) {
        Remove-Item -Recurse -Force $NodeDir
    }
    Move-Item (Join-Path $temp $folderName) $NodeDir
    Remove-Item -Recurse -Force -ErrorAction SilentlyContinue $temp
}

function Ensure-Api {
    $NodeExe = Join-Path $NodeDir "node.exe"
    $NpmCmd = Join-Path $NodeDir "npm.cmd"
    $PnpmCli = Join-Path $PnpmDir "node_modules\pnpm\bin\pnpm.cjs"

    if (-not (Test-Path (Join-Path $ApiDir "package.json"))) {
        Write-Host "[4/4] 首次下载网易云 API..." -ForegroundColor Cyan

        $apiZip = Join-Path $CacheDir "api-enhanced-main.zip"
        Download-File "https://github.com/NeteaseCloudMusicApiEnhanced/api-enhanced/archive/refs/heads/main.zip" $apiZip

        $temp = Join-Path $VendorDir "_api_extract"
        Remove-Item -Recurse -Force -ErrorAction SilentlyContinue $temp
        New-Item -ItemType Directory -Force -Path $temp | Out-Null
        Expand-Archive -Force -Path $apiZip -DestinationPath $temp

        if (Test-Path $ApiDir) {
            Remove-Item -Recurse -Force $ApiDir
        }
        Move-Item (Join-Path $temp "api-enhanced-main") $ApiDir
        Remove-Item -Recurse -Force -ErrorAction SilentlyContinue $temp
    } else {
        Write-Host "[4/4] 检查网易云 API 依赖..." -ForegroundColor Cyan
    }

    if (-not (Test-Path $PnpmCli)) {
        New-Item -ItemType Directory -Force -Path $PnpmDir, $NpmCache | Out-Null

        & $NpmCmd install `
            --prefix $PnpmDir `
            --cache $NpmCache `
            --no-audit `
            --no-fund `
            pnpm@11.22.0

        if ($LASTEXITCODE -ne 0 -or -not (Test-Path $PnpmCli)) {
            throw "pnpm 安装失败。"
        }
    }

    $lockFile = Join-Path $ApiDir "pnpm-lock.yaml"
    $stamp = Join-Path $ApiDir ".ncm-ball-pnpm.sha256"
    $lockHash = if (Test-Path $lockFile) {
        (Get-FileHash -Algorithm SHA256 $lockFile).Hash
    } else {
        "NO_LOCK"
    }

    if ((Test-Path $stamp) -and ((Get-Content $stamp -Raw).Trim() -eq $lockHash) -and (Test-Path (Join-Path $ApiDir "node_modules"))) {
        return
    }

    Push-Location $ApiDir
    try {
        # pnpm 11: keep unreviewed dependency build scripts blocked, but do
        # not turn their presence into a fatal install error.
        & $NodeExe $PnpmCli config set --location=project strictDepBuilds false
        if ($LASTEXITCODE -ne 0) {
            throw "无法写入 pnpm 项目配置。"
        }

        & $NodeExe $PnpmCli install --store-dir $PnpmStore
        if ($LASTEXITCODE -ne 0) {
            throw "网易云 API 依赖安装失败。"
        }
    } finally {
        Pop-Location
    }

    Set-Content -Encoding ASCII $stamp $lockHash
}

try {
    Write-Host ""
    Write-Host "NCM Favorite Ball 1.2.16" -ForegroundColor White
    Write-Host "第一次启动会自动准备便携运行环境；之后启动会直接复用。" -ForegroundColor DarkGray
    Write-Host ""

    Ensure-Python
    Ensure-PythonDeps
    Ensure-Node
    Ensure-Api

    Write-Host ""
    Write-Host "依赖已就绪，正在启动收藏工具..." -ForegroundColor Green

    $PythonW = Join-Path $PythonDir "pythonw.exe"
    $Launcher = Join-Path $Root "launcher.py"
    $StartupLog = Join-Path $DataDir "app_startup.log"
    $ReadyFile = Join-Path $DataDir "app.ready"

    Remove-Item -Force -ErrorAction SilentlyContinue $StartupLog

    function Test-LiveReadyFile {
        param([string]$Path)

        if (-not (Test-Path $Path)) {
            return $false
        }

        try {
            $ready = Get-Content $Path -Raw | ConvertFrom-Json
            $pidValue = [int]$ready.pid
            if ($pidValue -le 0) {
                throw "invalid pid"
            }

            $process = Get-Process -Id $pidValue -ErrorAction Stop

            # The bundled GUI is launched by pythonw.exe. A PID that has been
            # reused by some unrelated process must not count as our instance.
            if ($process.ProcessName -notlike "pythonw*") {
                throw "pid belongs to another process"
            }

            return $true
        }
        catch {
            Remove-Item -Force -ErrorAction SilentlyContinue $Path
            return $false
        }
    }

    # Only a ready file backed by a live pythonw PID is authoritative.
    if (Test-LiveReadyFile $ReadyFile) {
        Write-Host "收藏工具已经在运行。" -ForegroundColor Green
        exit 0
    }

    $proc = Start-Process `
        -FilePath $PythonW `
        -ArgumentList "`"$Launcher`"" `
        -WorkingDirectory $Root `
        -PassThru

    $deadline = (Get-Date).AddSeconds(12)
    while ((Get-Date) -lt $deadline) {
        if (Test-LiveReadyFile $ReadyFile) {
            Write-Host "收藏工具已启动。" -ForegroundColor Green
            Start-Sleep -Milliseconds 250
            exit 0
        }

        if (Test-Path $StartupLog) {
            Write-Host ""
            Write-Host "收藏工具启动失败。" -ForegroundColor Red
            Write-Host "Python 启动日志：" -ForegroundColor Yellow
            Get-Content $StartupLog
            throw "收藏工具 GUI 启动失败。"
        }

        if ($proc.HasExited) {
            Write-Host ""
            Write-Host "GUI 进程在建立就绪握手前退出。" -ForegroundColor Red
            Write-Host "进程退出码：" $proc.ExitCode -ForegroundColor Yellow

            if (Test-Path $StartupLog) {
                Get-Content $StartupLog
            }

            throw "收藏工具 GUI 进程提前退出。"
        }

        Start-Sleep -Milliseconds 200
    }

    Write-Host ""
    Write-Host "等待 GUI 启动超时。" -ForegroundColor Red
    if (Test-Path $StartupLog) {
        Get-Content $StartupLog
    }
    throw "12 秒内没有收到 GUI 就绪信号。"
}
catch {
    Write-Host ""
    Write-Host "启动失败：" -ForegroundColor Red
    Write-Host $_.Exception.Message -ForegroundColor Red
    Write-Host ""
    exit 1
}
