@echo off
REM Creates every existing portal user in one application (default: IT Support).
REM Usage: SYNC-USERS-TO-APP.bat [application id]   e.g.  SYNC-USERS-TO-APP.bat ticketing
REM The application's backend must be running (START-DEV.bat). Safe to run again.
set ROOT=%~dp0..
set PY=%ROOT%\portal\backend\venv\Scripts\python.exe
if not exist "%PY%" ( echo Portal Python not found - run scripts\SETUP.bat first. & pause & exit /b 1 )
set APP=%1
if "%APP%"=="" set APP=ticketing
"%PY%" "%ROOT%\scripts\maintenance\sync_users_to_app.py" %APP%
pause
