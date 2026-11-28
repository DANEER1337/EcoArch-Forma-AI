@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  where py >nul 2>&1
  if errorlevel 1 (
    python -m venv .venv
  ) else (
    py -3 -m venv .venv
  )
  if errorlevel 1 goto setup_error
)
".venv\Scripts\python.exe" -c "import fastapi, uvicorn, httpx, pillow_heif, reportlab" >nul 2>&1
if errorlevel 1 (
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt
  if errorlevel 1 goto setup_error
)
".venv\Scripts\python.exe" -B launch.py %*
exit /b %ERRORLEVEL%

:setup_error
echo Setup failed. Install Python 3.11 or newer and try again.
exit /b 1
