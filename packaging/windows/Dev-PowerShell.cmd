@echo off
setlocal DisableDelayedExpansion
if not exist "%~dp0toolchain\.ready" (
    echo Start CppAppLab.exe first to prepare your private development tools.
    exit /b 1
)
set "CPPAPPLAB_NATIVE_SYSROOT=%~dp0toolchain"
set "CMAKE_TOOLCHAIN_FILE=%~dp0private-toolchain.cmake"
set "CMAKE_GENERATOR=Ninja"
set "CMAKE_PREFIX_PATH=%CPPAPPLAB_NATIVE_SYSROOT%"
set "PATH=%~dp0runtime;%CPPAPPLAB_NATIVE_SYSROOT%\bin;%CPPAPPLAB_NATIVE_SYSROOT%\mingit\cmd;%PATH%"
for %%V in (CC CXX CFLAGS CXXFLAGS LDFLAGS CPLUS_INCLUDE_PATH CPATH LIBRARY_PATH COMPILER_PATH GCC_EXEC_PREFIX QT_PLUGIN_PATH QT_QPA_PLATFORM_PLUGIN_PATH CMAKE_GENERATOR_PLATFORM CMAKE_GENERATOR_TOOLSET) do set "%%V="
set "PS=%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe"
set "INIT=$ErrorActionPreference='Stop'; $ucrt=$env:CPPAPPLAB_NATIVE_SYSROOT; Set-Item -LiteralPath Function:\g++ -Value { & (Join-Path $env:CPPAPPLAB_NATIVE_SYSROOT 'bin\g++.exe') ('--sysroot='+$env:CPPAPPLAB_NATIVE_SYSROOT.Replace('\','/')) @args };"
if /i "%~1"=="--check" goto check
"%PS%" -NoLogo -NoProfile -NoExit -Command "%INIT% Write-Host 'CppAppLab - private development shell'; git --version; g++ --version"
exit /b %ERRORLEVEL%
:check
"%PS%" -NoLogo -NoProfile -NonInteractive -Command "%INIT% $src=[IO.Path]::GetTempFileName(); try { g++ -std=c++17 -include cwchar -fsyntax-only -x c++ $src; $rc=$LASTEXITCODE } finally { [IO.File]::Delete($src) }; exit $rc"
exit /b %ERRORLEVEL%
