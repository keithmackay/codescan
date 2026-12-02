@echo off
setlocal
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0install\bootstrap.ps1" %*
set "codescan_exit=%ERRORLEVEL%"
if not "%codescan_exit%"=="0" if not defined CODESCAN_NO_PAUSE pause
exit /b %codescan_exit%
