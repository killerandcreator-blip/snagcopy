# Builds dist\SnagCopy\SnagCopy.exe with PyInstaller.
# Usage (from the project folder):  powershell -ExecutionPolicy Bypass -File .\build.ps1
$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot

$python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $python)) { $python = "python" }

Write-Host "==> Installing dependencies and PyInstaller"
& $python -m pip install --upgrade pip
& $python -m pip install -r requirements.txt
& $python -m pip install "pyinstaller>=6.0"

Write-Host "==> Building SnagCopy.exe"
& $python -m PyInstaller --clean --noconfirm snagcopy.spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed with exit code $LASTEXITCODE" }

$exe = Join-Path $PSScriptRoot "dist\SnagCopy\SnagCopy.exe"
if (Test-Path -LiteralPath $exe) {
    $sizeMb = [Math]::Round((Get-ChildItem -LiteralPath (Split-Path $exe) -Recurse | Measure-Object Length -Sum).Sum / 1MB, 1)
    Write-Host "==> Built $exe (folder size: $sizeMb MB)"
} else {
    throw "Build finished but $exe was not found."
}
