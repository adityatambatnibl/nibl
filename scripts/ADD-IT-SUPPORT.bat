@echo off
REM ONE TIME, on the SERVER, after 5-UPDATE-LIVE.bat: put IT Support (Ticketing, card 4) live.
REM Needs JDK 21 installed first (https://adoptium.net - Temurin 21 LTS .msi). Safe to run again.
net session >nul 2>&1
if errorlevel 1 (
    echo Asking for Administrator permission...
    powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    exit /b
)
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0switch\add-it-support.ps1"
echo.
pause
