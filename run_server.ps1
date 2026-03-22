# Start the web dashboard (requires Python 3.10+ on PATH as `python` or `py`)
#
# If you see "running scripts is disabled", either:
#   - Use run_server.bat instead, or
#   - Run once:  powershell -ExecutionPolicy Bypass -File .\run_server.ps1
#
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$port = if ($env:UDR_PORT) { $env:UDR_PORT } else { "8000" }
$py = $null
if (Get-Command python -ErrorAction SilentlyContinue) { $py = "python" }
elseif (Get-Command py -ErrorAction SilentlyContinue) { $py = "py -3" }
if (-not $py) {
    Write-Error "Python not found. Install Python 3.10+ and ensure it is on PATH."
}
$cmd = "$py -m uvicorn backend.main:app --host 127.0.0.1 --port $port"
Write-Host "Starting on port $port (set UDR_PORT to change)"
Invoke-Expression $cmd
