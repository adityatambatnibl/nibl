@echo off
REM IT Support (Ticketing) backend - development. Needs JDK 21+ (java on PATH or JAVA_HOME).
REM The Maven wrapper (mvnw.cmd) downloads Maven itself on the first run.
cd /d "%~dp0"
call use-java21.bat
where java >nul 2>&1 || (echo Java 21+ is not installed - get the JDK from https://adoptium.net & pause & exit /b 1)
if not exist ".env" (
    echo .env is missing here. Copy .env.example to .env and fill it in.
    pause & exit /b 1
)
call ensure-maven-wrapper.bat
title IT Support backend :8003
call mvnw.cmd -q spring-boot:run
pause
