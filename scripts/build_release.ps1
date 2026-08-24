$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
$VersionText = Get-Content (Join-Path $Root 'app\__init__.py') -Raw
if ($VersionText -notmatch '__version__\s*=\s*"([^"]+)"') { throw 'Cannot read app version.' }
$Version = $Matches[1]
$BuildDir = Join-Path $Root 'build'; $DistDir = Join-Path $Root 'dist'; $ReleaseDir = Join-Path $Root 'release'; $TempDir = Join-Path $Root '.build-cache'; $AppDist = Join-Path $DistDir 'NCMFavoriteBall'
Remove-Item -Recurse -Force -ErrorAction SilentlyContinue $BuildDir, $DistDir
New-Item -ItemType Directory -Force -Path $ReleaseDir, $TempDir | Out-Null
Write-Host '[1/4] Building Windows GUI EXE...' -ForegroundColor Cyan
python -m PyInstaller --noconfirm --clean --windowed --onedir --name NCMFavoriteBall --icon (Join-Path $Root 'assets\app_icon.ico') --add-data ((Join-Path $Root 'assets') + ';assets') --hidden-import winrt.windows.foundation --hidden-import winrt.windows.foundation.collections --hidden-import winrt.windows.media.control --hidden-import winrt.windows.storage.streams (Join-Path $Root 'launcher.py')
if ($LASTEXITCODE -ne 0) { throw 'PyInstaller build failed.' }
Write-Host '[2/4] Preparing portable Node runtime...' -ForegroundColor Cyan
$NodeVersion='22.23.2'; $NodeZip=Join-Path $TempDir "node-v$NodeVersion-win-x64.zip"; $NodeFolder="node-v$NodeVersion-win-x64"
if (-not (Test-Path $NodeZip)) { Invoke-WebRequest -UseBasicParsing -Uri "https://nodejs.org/download/release/v$NodeVersion/$NodeFolder.zip" -OutFile $NodeZip }
$NodeExtract=Join-Path $TempDir 'node'; Remove-Item -Recurse -Force -ErrorAction SilentlyContinue $NodeExtract; Expand-Archive -Force $NodeZip $NodeExtract; $NodeSource=Join-Path $NodeExtract $NodeFolder
$RuntimeNode=Join-Path $AppDist '.runtime\node'; New-Item -ItemType Directory -Force -Path $RuntimeNode | Out-Null; Copy-Item (Join-Path $NodeSource 'node.exe') (Join-Path $RuntimeNode 'node.exe') -Force
Write-Host '[3/4] Preparing reviewed api-enhanced sidecar...' -ForegroundColor Cyan
$LocalApi=Join-Path $Root 'vendor\api-enhanced'; if (-not (Test-Path (Join-Path $LocalApi 'app.js'))) { throw 'Reviewed local api-enhanced source is missing.' }
$ApiSource=Join-Path $TempDir 'api-source'; Remove-Item -Recurse -Force -ErrorAction SilentlyContinue $ApiSource; New-Item -ItemType Directory -Force -Path $ApiSource | Out-Null
Get-ChildItem -LiteralPath $LocalApi -Force | Where-Object { $_.Name -notin @('node_modules', '.git') } | Copy-Item -Destination $ApiSource -Recurse -Force
$NpmCmd=Join-Path $NodeSource 'npm.cmd'; Push-Location $ApiSource; try { $env:HUSKY='0'; & $NpmCmd install --omit=dev --ignore-scripts --no-audit --no-fund; if ($LASTEXITCODE -ne 0) { throw 'api-enhanced npm install failed.' } } finally { Pop-Location }
$Vendor=Join-Path $AppDist 'vendor\api-enhanced'; New-Item -ItemType Directory -Force -Path (Split-Path -Parent $Vendor) | Out-Null; Copy-Item $ApiSource $Vendor -Recurse -Force
$ThirdParty=Join-Path $AppDist 'THIRD_PARTY_LICENSES'; New-Item -ItemType Directory -Force -Path $ThirdParty | Out-Null; if (Test-Path (Join-Path $ApiSource 'LICENSE')) { Copy-Item (Join-Path $ApiSource 'LICENSE') (Join-Path $ThirdParty 'api-enhanced-LICENSE.txt') -Force }
New-Item -ItemType Directory -Force -Path (Join-Path $AppDist 'data') | Out-Null; Copy-Item (Join-Path $Root 'README_RELEASE.md') (Join-Path $AppDist 'README.txt') -Force
Write-Host '[4/4] Creating portable ZIP...' -ForegroundColor Cyan
$ZipPath=Join-Path $ReleaseDir "NCMFavoriteBall-$Version-win-x64.zip"; Remove-Item -Force -ErrorAction SilentlyContinue $ZipPath; Compress-Archive -Path (Join-Path $AppDist '*') -DestinationPath $ZipPath -CompressionLevel Optimal
Write-Host "Built: $ZipPath" -ForegroundColor Green
