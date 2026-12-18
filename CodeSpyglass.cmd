@echo off
setlocal
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0install\bootstrap.ps1" %*
set "codespyglass_exit=%ERRORLEVEL%"
if not "%codespyglass_exit%"=="0" if not defined CODESPYGLASS_NO_PAUSE pause
exit /b %codespyglass_exit%
