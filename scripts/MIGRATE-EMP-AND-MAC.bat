@echo off
REM One-time copy of the old DER test system (D:\EMP AND MAC, Streamlit) into DER.
REM The old folder is only READ - nothing there is changed or deleted. Safe to run again (already copied = skipped).
REM Usage:  MIGRATE-EMP-AND-MAC.bat                  (old folder D:\EMP AND MAC)
REM         MIGRATE-EMP-AND-MAC.bat "E:\other folder"
set ROOT=%~dp0..
set SRC=%~1
if "%SRC%"=="" set SRC=D:\EMP AND MAC
set PY=%ROOT%\applications\DER\backend\venv\Scripts\python.exe
if not exist "%PY%" (echo DER is not set up yet - run scripts\SETUP.bat first. & pause & exit /b 1)
pushd "%ROOT%\applications\DER\backend"
echo === What would be copied (nothing is written yet) ===
"%PY%" migrate_from_emp_and_mac.py --source "%SRC%" --dry-run || (popd & pause & exit /b 1)
echo.
choice /M "Copy it into DER now"
if errorlevel 2 (popd & echo Nothing copied. & pause & exit /b 0)
"%PY%" migrate_from_emp_and_mac.py --source "%SRC%"
popd
pause
