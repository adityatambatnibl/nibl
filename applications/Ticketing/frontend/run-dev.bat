@echo off
REM IT Support (Ticketing) frontend - development server on port 5177.
cd /d "%~dp0"
where npm >nul 2>&1 || (echo Node.js is not installed - get the LTS version from https://nodejs.org & pause & exit /b 1)
if not exist "node_modules" ( echo First run - installing packages... & call npm install )
title IT Support frontend :5177
call npm run dev
pause
