@echo off
REM DER backend - production: no reload, ONE worker (the approval check and the 09:30 HR mail expect a single process).
REM Installed as a Windows service by scripts\install-services.ps1 (NSSM).
cd /d "%~dp0"
if not defined APP_PORT set APP_PORT=8004
venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port %APP_PORT% --workers 1 --proxy-headers
