@echo off
setlocal
cd /d "%~dp0"
if exist "%~dp0start-local.cmd" (
  call "%~dp0start-local.cmd" --public --key-window %*
) else (
  call "%~dp0start.cmd" --public --key-window %*
)
exit /b %errorlevel%
