# Build dist\LanMicSuppressor.exe (single file, no console window).
# Usage: powershell -ExecutionPolicy Bypass -File tools\build_exe.ps1
#
# This script installs nothing. PyInstaller must already be in the project's
# virtual environment:  .\.venv\Scripts\python.exe -m pip install -r requirements-build.txt

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root '.venv\Scripts\python.exe'

if (-not (Test-Path $python)) {
    throw "No virtual environment at $python. Create it first: python -m venv .venv"
}
& $python -c "import PyInstaller" 2>$null
if ($LASTEXITCODE -ne 0) {
    throw 'PyInstaller is not installed in .venv. Install it yourself: .\.venv\Scripts\python.exe -m pip install -r requirements-build.txt'
}

& $python -m PyInstaller `
    --noconfirm --clean --onefile --windowed `
    --name LanMicSuppressor `
    --collect-data customtkinter `
    --hidden-import pystray._win32 `
    --distpath (Join-Path $root 'dist') `
    --workpath (Join-Path $root 'build\pyinstaller') `
    --specpath (Join-Path $root 'build\pyinstaller') `
    (Join-Path $root 'run.py')
if ($LASTEXITCODE -ne 0) { throw 'PyInstaller failed' }

# The licence notice has to travel with the .exe (see THIRD_PARTY_LICENSES.md).
Copy-Item (Join-Path $root 'THIRD_PARTY_LICENSES.md') (Join-Path $root 'dist') -Force
Copy-Item (Join-Path $root 'LICENSE') (Join-Path $root 'dist\LICENSE.txt') -Force

# The in-app updater only installs an .exe whose hash matches this file,
# so it must be uploaded to the same release as the .exe.
$exe = Join-Path $root 'dist\LanMicSuppressor.exe'
$hash = (Get-FileHash $exe -Algorithm SHA256).Hash.ToLowerInvariant()
[IO.File]::WriteAllText((Join-Path $root 'dist\SHA256SUMS.txt'), "$hash  LanMicSuppressor.exe`n", (New-Object Text.UTF8Encoding $false))

Get-Item (Join-Path $root 'dist\LanMicSuppressor.exe') | Select-Object Name, @{ n = 'MB'; e = { [math]::Round($_.Length / 1MB, 1) } }
