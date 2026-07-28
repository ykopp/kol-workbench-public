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

if not exist ".venv\Scripts\python.exe" (
  echo Creating the local Lumos environment...
  py -3 -m venv .venv
  if errorlevel 1 goto :error
) else (
  ".venv\Scripts\python.exe" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)"
  if errorlevel 1 (
    echo Recreating the local Lumos environment with Python 3.11 or newer...
    py -3 -m venv --clear .venv
    if errorlevel 1 goto :error
  )
)

set "NEEDS_INSTALL=0"
".venv\Scripts\python.exe" -m pip --version >nul 2>nul
if errorlevel 1 (
  echo Restoring pip in the local Lumos environment...
  ".venv\Scripts\python.exe" -m ensurepip --upgrade
  if errorlevel 1 goto :error
  set "NEEDS_INSTALL=1"
)

if "%NEEDS_INSTALL%"=="1" goto :install
if not exist ".venv\.requirements.snapshot" goto :install
fc /b "requirements.txt" ".venv\.requirements.snapshot" >nul 2>nul
if errorlevel 1 goto :install
goto :configured

:install
echo Installing or updating Lumos dependencies...
".venv\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 goto :error
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto :error
copy /y requirements.txt ".venv\.requirements.snapshot" >nul

:configured
if not exist ".env" copy ".env.example" ".env" >nul
".venv\Scripts\python.exe" scripts\bootstrap_demo_data.py
if errorlevel 1 goto :error

echo Starting KOL Workbench at http://localhost:8501
".venv\Scripts\python.exe" -m streamlit run influencer_marketing_system\app.py --server.address 127.0.0.1 --server.headless false
exit /b %errorlevel%

:error
echo Lumos setup failed. Review the message above, then run this file again.
pause
exit /b 1
