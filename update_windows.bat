@echo off
setlocal
cd /d "%~dp0"

where py >nul 2>nul
if errorlevel 1 (
  echo Python 3.11 or newer is required. Install Python, then run this file again.
  pause
  exit /b 1
)

echo Checking GitHub for Lumos KOL Workbench updates...
py -3 scripts\update_workbench.py
if errorlevel 1 (
  echo No files were overwritten. Resolve the message above, then try again.
  pause
  exit /b 1
)

echo Update complete. Starting Lumos KOL Workbench...
call launch_windows.bat
exit /b %errorlevel%
