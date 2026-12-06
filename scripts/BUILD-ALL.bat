@echo off
REM Production build of the six frontends (incl. DER) (output: <project>\frontend\dist)
REM and of the IT Support Java backend (output: applications\Ticketing\backend\target\ticketing.jar).
set ROOT=%~dp0..
for %%P in ("portal" "applications\OIPM" "applications\NPD" "applications\AI-Drawing-Control" "applications\Ticketing" "applications\DER") do (
    echo === Building %%~P ===
    pushd "%ROOT%\%%~P\frontend"
    if not exist node_modules call npm ci
    call npm run build || (echo BUILD FAILED in %%~P & popd & pause & exit /b 1)
    popd
)
echo === Building applications\Ticketing\backend (Java) ===
pushd "%ROOT%\applications\Ticketing\backend"
call ensure-maven-wrapper.bat
call use-java21.bat
call mvnw.cmd -q -B -DskipTests package || (echo BUILD FAILED in applications\Ticketing\backend - is Java 21+ installed? & popd & pause & exit /b 1)
popd
echo All six frontends and the IT Support backend built.
pause
