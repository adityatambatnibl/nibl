@echo off
REM Creates ONE test login that is admin in the portal and in every card (OIPM, NPD, Drawing, IT Support).
REM Safe to run again. Uses the portal's Python environment (made by SETUP.bat).
set ROOT=%~dp0..
set PY=%ROOT%\portal\backend\venv\Scripts\python.exe
if not exist "%PY%" ( echo Portal Python not found - run scripts\SETUP.bat first. & pause & exit /b 1 )
"%PY%" "%ROOT%\scripts\maintenance\create_test_admin.py"
pause
