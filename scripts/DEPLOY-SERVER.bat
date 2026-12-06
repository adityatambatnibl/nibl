@echo off
REM ON THE SERVER - put the new project folder on the server, then double-click THIS file inside it.
REM The running (old) version goes down and this version goes live: backup first, code copied into the
REM live folder (data, .env, uploads untouched), DER database + tables + folders, screens built, services
REM restarted, IIS /der, weekly backup mail task, smoke test. If the check fails it offers to go back.
REM Log: scripts\switch\logs\deploy-*.log
net session >nul 2>&1
if errorlevel 1 (
    echo Asking for Administrator permission...
    powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    exit /b
)
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0switch\deploy-server.ps1"
echo.
pause
