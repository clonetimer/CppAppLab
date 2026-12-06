@echo off
setlocal DisableDelayedExpansion
"%~dp0CppAppLab.exe" %*
set "RESULT=%ERRORLEVEL%"
if not "%RESULT%"=="0" if not defined CPPAPPLAB_NO_PAUSE pause
exit /b %RESULT%
