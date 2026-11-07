@echo off
REM Priorscope installer for Windows. Double-click it, or run it from Command Prompt or PowerShell.
REM It uses PowerShell (built into Windows) for the real work; see tasks.ps1.
setlocal
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tasks.ps1" install %*
if errorlevel 1 (
  echo.
  echo Installation did not finish. Read the messages above.
  pause
  exit /b 1
)
endlocal
