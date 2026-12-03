# MUSICA 2.0 - Repeatable Windows Build Script
# Builds standalone MUSICA.exe bundle via PyInstaller, Portable ZIP, and MUSICA-Setup.exe via Inno Setup 6.

$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$ProjectRoot = Split-Path -Parent (Split-Path -Parent $ScriptDir)
Set-Location $ProjectRoot

Write-Host "============================================================" -ForegroundColor Cyan
Write-Host "  MUSICA 2.0 - Building Windows Desktop Application" -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor Cyan

# Clean previous build outputs
if (Test-Path "build\musica") { Remove-Item -Recurse -Force "build\musica" }
if (Test-Path "dist\MUSICA") { Remove-Item -Recurse -Force "dist\MUSICA" }
if (-not (Test-Path "releases")) { New-Item -ItemType Directory -Path "releases" | Out-Null }

# 1. PyInstaller Build
Write-Host "[1/3] Running PyInstaller..." -ForegroundColor Yellow
python -m PyInstaller --noconfirm --clean "desktop\build\musica.spec"
if ($LASTEXITCODE -ne 0) { throw "PyInstaller build failed." }

$ExePath = Join-Path $ProjectRoot "dist\MUSICA\MUSICA.exe"
if (-not (Test-Path $ExePath)) { throw "Expected MUSICA.exe not found at $ExePath" }
Write-Host "Built executable: $ExePath" -ForegroundColor Green

# 2. Portable ZIP Build
Write-Host "[2/3] Creating Portable Windows ZIP..." -ForegroundColor Yellow
$PortableZip = Join-Path $ProjectRoot "releases\MUSICA-Portable-Win64.zip"
if (Test-Path $PortableZip) { Remove-Item -Force $PortableZip }
Compress-Archive -Path "dist\MUSICA\*" -DestinationPath $PortableZip -CompressionLevel Optimal
Write-Host "Built portable ZIP: $PortableZip" -ForegroundColor Green

# 3. Inno Setup Installer Build
Write-Host "[3/3] Building MUSICA-Setup.exe with Inno Setup 6..." -ForegroundColor Yellow
$IsccCandidates = @(
    "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
    "C:\Program Files\Inno Setup 6\ISCC.exe",
    (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe")
)
$IsccPath = $IsccCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $IsccPath) {
    $cmd = Get-Command iscc -ErrorAction SilentlyContinue
    if ($cmd) { $IsccPath = $cmd.Source }
}
if (-not $IsccPath) { throw "Inno Setup 6 (ISCC.exe) not found. Install via: winget install JRSoftware.InnoSetup" }

& $IsccPath "desktop\build\installer.iss"
if ($LASTEXITCODE -ne 0) { throw "Inno Setup compilation failed." }

$SetupExe = Join-Path $ProjectRoot "releases\MUSICA-Setup.exe"
if (-not (Test-Path $SetupExe)) { throw "MUSICA-Setup.exe was not created." }

$Hash = (Get-FileHash $SetupExe -Algorithm SHA256).Hash
$SizeMB = [Math]::Round((Get-Item $SetupExe).Length / 1MB, 2)

Write-Host "============================================================" -ForegroundColor Green
Write-Host "  BUILD COMPLETE!" -ForegroundColor Green
Write-Host "  Installer : $SetupExe ($SizeMB MB)" -ForegroundColor Green
Write-Host "  SHA-256   : $Hash" -ForegroundColor Green
Write-Host "  Portable  : $PortableZip" -ForegroundColor Green
Write-Host "============================================================" -ForegroundColor Green
