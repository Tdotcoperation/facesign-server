@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
if /i "%~1"=="--install-only" goto install_only
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0bootstrap.ps1"
set "FACESIGN_EXIT=%ERRORLEVEL%"
if errorlevel 1 pause
exit /b %FACESIGN_EXIT%
:install_only
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0bootstrap.ps1" -InstallOnly
exit /b %ERRORLEVEL%
