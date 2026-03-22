@echo off
REM No PowerShell execution policy needed — double-click or run from cmd.exe
cd /d "%~dp0"

where python >nul 2>&1
if errorlevel 1 (
  echo Python not found. Install Python 3.10+ and add it to PATH.
  pause
  exit /b 1
)

echo.
echo Universal Data Recovery — starting API + dashboard
echo If port 8000 is busy, this script tries 8001.
echo Open: http://127.0.0.1:8000  (or :8001 if shown below)
echo.

python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
if errorlevel 1 (
  echo.
  echo --- Retrying on port 8001 ---
  python -m uvicorn backend.main:app --host 127.0.0.1 --port 8001
)

pause
