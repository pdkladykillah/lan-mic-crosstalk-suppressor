# Build dist\LanMicSuppressor.exe (single file, no console window).
# Usage: powershell -ExecutionPolicy Bypass -File tools\build_exe.ps1

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root '.venv\Scripts\python.exe'

& $python -m pip install --quiet pyinstaller
if ($LASTEXITCODE -ne 0) { throw 'pip install pyinstaller failed' }

& $python -m PyInstaller `
    --noconfirm --clean --onefile --windowed `
    --name LanMicSuppressor `
    --collect-data customtkinter `
    --hidden-import pystray._win32 `
    --distpath (Join-Path $root 'dist') `
    --workpath (Join-Path $root 'build') `
    --specpath (Join-Path $root 'build') `
    (Join-Path $root 'run.py')
if ($LASTEXITCODE -ne 0) { throw 'PyInstaller failed' }

Get-Item (Join-Path $root 'dist\LanMicSuppressor.exe') | Select-Object Name, @{ n = 'MB'; e = { [math]::Round($_.Length / 1MB, 1) } }
