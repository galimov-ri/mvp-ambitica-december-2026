@echo off
setlocal
cd /d "%~dp0"
where uv >nul 2>nul || (
  echo Install uv and Node.js 22.12+ with npm. Then reopen PowerShell.
  pause
  exit /b 1
)
uv run --frozen -m tools.local gigachat %*
if errorlevel 1 (
  pause
  exit /b 1
)
