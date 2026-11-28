@echo off
setlocal
cd /d "%~dp0" || exit /b 1
set "codexWork=%USERPROFILE%\Documents\Codex"
set "ecoarchWork=%codexWork%\2026-11-17\x20\work"
set "ecoarchPython=%codexWork%\2026-10-17\r\work\python312\python.exe"
set "ECOARCH_LOCAL_DEPS=%ecoarchWork%\ecoarch-deps"
if not defined ECOARCH_CLOUDFLARED if exist "%ecoarchWork%\public-preview\cloudflared.exe" set "ECOARCH_CLOUDFLARED=%ecoarchWork%\public-preview\cloudflared.exe"
if not exist "%ecoarchPython%" goto standard
if not exist "%ECOARCH_LOCAL_DEPS%\." goto standard
if not defined ECOARCH_DB_PATH set "ECOARCH_DB_PATH=%LOCALAPPDATA%\EcoArch\ecoarch.sqlite3"
"%ecoarchPython%" -B -c "import os, sys; sys.path[:0] = [os.getcwd(), os.environ['ECOARCH_LOCAL_DEPS']]; import launch; raise SystemExit(launch.main())" %*
exit /b %errorlevel%

:standard
call "%~dp0start.cmd" %*
exit /b %errorlevel%
