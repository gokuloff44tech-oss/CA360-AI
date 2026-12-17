param(
    [int]$Port = 8000,
    [string]$BindHost = "127.0.0.1"
)

$ErrorActionPreference = "Stop"
$venvPy = ".\.venv\Scripts\python.exe"

if (-not (Test-Path $venvPy)) {
    Write-Error "Virtual environment not found. Please run .\setup.ps1 first."
    exit 1
}

try {
    & $venvPy -c "import fastapi, uvicorn, sqlalchemy, pydantic_settings"
} catch {
    Write-Error "Required Python packages are missing. Re-run .\setup.ps1."
    exit 1
}

$busy = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
if ($busy) {
    Write-Error "Port $Port is already in use (PID $($busy[0].OwningProcess)). Stop the existing process or pass -Port 8010."
    exit 1
}

Write-Host "Starting CA360 AI Backend on http://${BindHost}:${Port}" -ForegroundColor Cyan
Write-Host "Swagger API Docs: http://${BindHost}:${Port}/docs" -ForegroundColor Green
& $venvPy -m uvicorn app.backend.main:app --host $BindHost --port $Port --reload
