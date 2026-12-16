param(
    [string]$Database = "data/runtime/personal.sqlite3",
    [int]$Port = 8507,
    [string]$Flutter = "flutter"
)
$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $PSScriptRoot
Push-Location $projectRoot
try {
    if (Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue) {
        throw "Port $Port is already in use. Stop that service or select another port and register its Google callback."
    }
    $env:FINANCE_APP_ORIGIN = "http://localhost:$Port"
    $env:FINANCE_DB_PATH = [IO.Path]::GetFullPath($Database)
    # Existing FINANCE_GOOGLE_* and FINANCE_SEPAY_* values are inherited unchanged.
    & uv sync --frozen --python 3.12
    if ($LASTEXITCODE -ne 0) { throw "Dependency setup failed" }
    Push-Location mobile
    try {
        & $Flutter pub get --enforce-lockfile
        if ($LASTEXITCODE -ne 0) { throw "Flutter dependencies failed" }
        & $Flutter build web --release
        if ($LASTEXITCODE -ne 0) { throw "Flutter build failed" }
    } finally { Pop-Location }
    & .venv/Scripts/python.exe -m finance_api --db-path $env:FINANCE_DB_PATH init-db
    if ($LASTEXITCODE -ne 0) { throw "Database migration failed" }
    Write-Host "So May: $env:FINANCE_APP_ORIGIN (Ctrl+C to stop)"
    & .venv/Scripts/python.exe -m finance_api --db-path $env:FINANCE_DB_PATH serve --port $Port --web-dir mobile/build/web
    if ($LASTEXITCODE -ne 0) { throw "Server stopped with an error" }
} finally { Pop-Location }
