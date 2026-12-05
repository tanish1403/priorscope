@echo off
REM Runs tasks.ps1 with PowerShell's script-signing rules bypassed for this one run.
REM Usage:  tasks.cmd serve | doctor | backup | restore FILE | sandbox-install | ...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tasks.ps1" %*
exit /b %errorlevel%
