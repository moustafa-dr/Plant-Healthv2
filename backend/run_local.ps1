# Starts the Plant Health backend for local use with the default mock AI provider
# and the local SQLite scan store. Listens on all interfaces so an Android
# emulator (10.0.2.2) or a phone on the same Wi-Fi can reach it.
#
# Usage (from backend/):
#   powershell -ExecutionPolicy Bypass -File .\run_local.ps1
#   powershell -ExecutionPolicy Bypass -File .\run_local.ps1 -Port 8000 -Python "D:\path\to\python.exe"
param(
    [int]$Port = 8000,
    [string]$Python = ''
)

$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot

if (-not (Test-Path -LiteralPath '.env')) {
    Copy-Item -LiteralPath '.env.example' -Destination '.env'
    Write-Host 'Created backend/.env from .env.example'
}

if (-not $Python) {
    if ($env:PLANT_HEALTH_PYTHON) {
        $Python = $env:PLANT_HEALTH_PYTHON
    }
}
if (-not $Python) {
    foreach ($candidate in @(
        (Join-Path $PSScriptRoot '.venv\Scripts\python.exe'),
        (Join-Path $PSScriptRoot 'venv\Scripts\python.exe')
    )) {
        if (Test-Path -LiteralPath $candidate) {
            $Python = $candidate
            break
        }
    }
}
if (-not $Python) {
    $command = Get-Command python -ErrorAction SilentlyContinue
    # Skip the Microsoft Store alias stub, which cannot run Python scripts.
    if ($command -and $command.Source -notmatch 'WindowsApps') {
        $Python = $command.Source
    }
}
if (-not $Python -and (Test-Path -LiteralPath 'D:\devtools\python312\python.exe')) {
    $Python = 'D:\devtools\python312\python.exe'
}
if (-not $Python) {
    throw 'Python 3.10+ was not found. Pass -Python <path-to-python.exe> or create backend/.venv first.'
}

Write-Host "Using Python: $Python"
Write-Host "Starting Plant Health backend on http://0.0.0.0:$Port (health: http://127.0.0.1:$Port/api/v1/health)"
& $Python -m uvicorn app.main:app --host 0.0.0.0 --port $Port
