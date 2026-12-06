@echo off
setlocal DisableDelayedExpansion
"%~dp0CppAppLab.exe" --cli %*
exit /b %ERRORLEVEL%
