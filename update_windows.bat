@echo off
setlocal
cd /d "%~dp0"

where py >nul 2>nul
if errorlevel 1 (
  echo Python 3.11 or newer is required. Install Python, then run this file again.
  pause
  exit /b 1
)

py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)"
if errorlevel 1 (
  echo Python 3.11 or newer is required. Update Python, then run this file again.
  pause
  exit /b 1
)

echo Checking GitHub for KOL Workbench updates...
py -3 scripts\update_workbench.py
if errorlevel 1 (
  echo No files were overwritten. Resolve the message above, then try again.
  pause
  exit /b 1
)

echo Update complete. Starting KOL Workbench...
call launch_windows.bat
exit /b %errorlevel%
