@echo off
REM Double-click to start Priorscope and open it in your browser (same as typing: priorscope serve).
cd /d "%~dp0"
where priorscope >nul 2>nul
if %errorlevel%==0 (
  priorscope serve
) else if exist "%USERPROFILE%\.local\bin\priorscope.exe" (
  "%USERPROFILE%\.local\bin\priorscope.exe" serve
) else (
  echo Priorscope is not installed yet. Run install.cmd first.
  pause
  exit /b 1
)
echo.
echo Priorscope stopped.
pause
