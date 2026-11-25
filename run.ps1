# Start FairHire AI: backend (FastAPI) + frontend (Vite) in two new PowerShell windows.
# Usage:  .\run.ps1
# Stop:   close the two windows, or press CTRL+C in each.

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$python = Join-Path $root ".venv\Scripts\python.exe"
$frontend = Join-Path $root "frontend"

if (-not (Test-Path $python)) {
    Write-Host "Virtualenv not found: $python" -ForegroundColor Red
    Write-Host "Run: python -m venv .venv  then  .\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt"
    exit 1
}

if (-not (Test-Path (Join-Path $frontend "node_modules"))) {
    Write-Host "frontend\node_modules missing. Run: cd frontend; npm install" -ForegroundColor Yellow
}

Write-Host "Starting backend  -> http://127.0.0.1:8000/docs"
Start-Process powershell -ArgumentList @(
    "-NoExit", "-Command",
    "Set-Location '$root'; & '$python' -m uvicorn app.main:app --reload --app-dir backend"
)

Write-Host "Starting frontend -> http://localhost:5173"
Start-Process powershell -ArgumentList @(
    "-NoExit", "-Command",
    "Set-Location '$frontend'; npm run dev"
)

# Give Vite/uvicorn a moment, then open the app.
Start-Sleep -Seconds 8
Start-Process "http://localhost:5173"
