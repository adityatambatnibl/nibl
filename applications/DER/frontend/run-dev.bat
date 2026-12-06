@echo off
REM DER frontend - development server on port 5178 (open it through the portal: http://localhost:5173/der/).
cd /d "%~dp0"
where npm >nul 2>&1 || (echo Node.js is not installed - get the LTS version from https://nodejs.org & pause & exit /b 1)
if not exist "node_modules" ( echo First run - installing packages... & call npm install )
title DER frontend :5178
call npm run dev
pause
