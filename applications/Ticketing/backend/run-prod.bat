@echo off
REM IT Support (Ticketing) backend - production. Installed as a Windows service by scripts\install-services.ps1 (NSSM).
REM Build the jar first:  scripts\BUILD-ALL.bat  (or here: mvnw.cmd -DskipTests package)
REM APP_PORT is set by NSSM only for the side-by-side test (scripts\switch). Default = live port.
cd /d "%~dp0"
call use-java21.bat >nul
if not defined APP_PORT set APP_PORT=8003
if not exist "target\ticketing.jar" ( echo target\ticketing.jar is missing - run scripts\BUILD-ALL.bat first. & exit /b 1 )
java -Xms128m -Xmx512m -jar target\ticketing.jar --server.port=%APP_PORT%
