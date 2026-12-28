@echo off
rem Every word is in the script next to this file: a batch file cannot hold Chinese that every console reads.
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -STA -File "%~dp0RepairUpdateEntry.ps1" -Interactive %*
set "RepairExitCode=%ERRORLEVEL%"
pause >nul
exit /b %RepairExitCode%
