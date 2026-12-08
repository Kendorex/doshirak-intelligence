$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$pythonPath = Join-Path $PSScriptRoot '.venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $pythonPath)) {
    $installedPython = Join-Path $env:LOCALAPPDATA 'Programs/Python/Python312/python.exe'
    if (Test-Path -LiteralPath $installedPython) {
        & $installedPython -m venv .venv
    } elseif (Get-Command py -ErrorAction SilentlyContinue) {
        & py -3.12 -m venv .venv
    } else {
        throw 'Install Python 3.12+ from python.org first.'
    }
    if ($LASTEXITCODE -ne 0) { throw 'Could not create Python environment.' }
}
& $pythonPath -c 'import fastapi, agents, openpyxl, uvicorn, multipart'
if ($LASTEXITCODE -ne 0) {
    & $pythonPath -m pip install -r requirements.lock.txt
    if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed.' }
}
if (-not (Test-Path -LiteralPath '.env')) { Copy-Item -LiteralPath '.env.example' -Destination '.env' }
Write-Host 'Doshirak Intelligence: http://127.0.0.1:8000'
Write-Host 'Configure your provider credentials in .env. Yandex: YANDEX_API_KEY + YANDEX_FOLDER_ID. Stop: Ctrl+C.'
& $pythonPath -m uvicorn app.main:app --host 127.0.0.1 --port 8000
