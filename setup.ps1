$ErrorActionPreference = "Stop"

Write-Host "=== CA360 AI Backend Setup (Windows) ===" -ForegroundColor Cyan

$pythonCmd = Get-Command python -ErrorAction SilentlyContinue
$localPy = Join-Path $env:LOCALAPPDATA "Programs\Python\Python312\python.exe"
if ($pythonCmd -and ($pythonCmd.Source -notlike "*WindowsApps*")) {
    $pyExe = $pythonCmd.Source
} elseif (Test-Path $localPy) {
    $pyExe = $localPy
} else {
    Write-Error "Python 3.12 was not found. Install Python 3.12 from https://www.python.org/downloads/windows/ and re-run setup.ps1."
    exit 1
}

Write-Host "Using Python: $pyExe"
& $pyExe --version

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    Write-Host "Creating virtual environment (.venv)..."
    & $pyExe -m venv .venv
}

$venvPy = ".\.venv\Scripts\python.exe"
Write-Host "Installing dependencies from requirements.txt..."
& $venvPy -m pip install --upgrade pip
& $venvPy -m pip install -r requirements.txt

if (-not (Test-Path ".env") -and (Test-Path ".env.example")) {
    Copy-Item ".env.example" ".env"
    Write-Host "Created .env from .env.example (existing secrets preserved)."
} elseif (Test-Path ".env") {
    Write-Host "Preserving existing .env file."
}

Write-Host "Running Alembic migrations and initializing SQLite database..."
& $venvPy -m alembic upgrade head
& $venvPy -c "from app.config import get_settings; from app.database.db import init_db; s = get_settings(); init_db(); print('Config OK:', s.app_name, 'Env:', s.app_env)"

Write-Host "Setup complete! Run .\start-backend.ps1 to start the FastAPI server." -ForegroundColor Green
