@echo off
REM Creates .mvn\wrapper\maven-wrapper.properties if it is missing.
REM mvnw.cmd needs it: it tells the wrapper which Maven to download (once, into %USERPROFILE%\.m2).
set "MVNDIR=%~dp0.mvn\wrapper"
if exist "%MVNDIR%\maven-wrapper.properties" exit /b 0
if not exist "%MVNDIR%" mkdir "%MVNDIR%"
> "%MVNDIR%\maven-wrapper.properties" echo wrapperVersion=3.3.4
>> "%MVNDIR%\maven-wrapper.properties" echo distributionType=only-script
>> "%MVNDIR%\maven-wrapper.properties" echo distributionUrl=https://repo.maven.apache.org/maven2/org/apache/maven/apache-maven/3.9.11/apache-maven-3.9.11-bin.zip
echo Created .mvn\wrapper\maven-wrapper.properties
exit /b 0
