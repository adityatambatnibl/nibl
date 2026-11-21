@echo off
REM IT Support needs Java 21 (LTS). Other Java versions may be installed too (e.g. 27 for other tools).
REM This picks a JDK 21 for THIS window only - nothing on the PC is changed.
REM Order: TICKETING_JAVA_HOME (if you set it) -> Eclipse Adoptium / Oracle / Microsoft / Zulu JDK 21 folders.
if defined TICKETING_JAVA_HOME if exist "%TICKETING_JAVA_HOME%\bin\java.exe" set "JAVA_HOME=%TICKETING_JAVA_HOME%" & goto found
for /d %%D in ("%ProgramFiles%\Eclipse Adoptium\jdk-21*" "%ProgramFiles%\Java\jdk-21*" "%ProgramFiles%\Microsoft\jdk-21*" "%ProgramFiles%\Zulu\zulu-21*") do (
    if exist "%%~D\bin\java.exe" set "JAVA_HOME=%%~D" & goto found
)
echo WARNING: no JDK 21 found - using the default Java on PATH. If the build fails, install JDK 21 from https://adoptium.net
exit /b 0
:found
set "PATH=%JAVA_HOME%\bin;%PATH%"
echo Using Java 21: %JAVA_HOME%
exit /b 0
