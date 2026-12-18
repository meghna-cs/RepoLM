@echo off
setlocal
cd /d "%~dp0"

set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY (where python >nul 2>nul && set "PY=python")
if not defined PY goto :nopython
%PY% -c "import sys; sys.exit(0 if sys.version_info >= (3,11) else 1)" >nul 2>nul
if errorlevel 1 goto :nopython

if not exist "venv\Scripts\python.exe" (
  echo Creating virtual environment...
  %PY% -m venv venv
  if errorlevel 1 goto :failed
)
echo Installing requirements (first run can take a few minutes)...
"venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r requirements.txt
if errorlevel 1 goto :failed

set "OPEN_BROWSER=1"
"venv\Scripts\python.exe" app.py
if errorlevel 1 goto :failed
exit /b 0

:nopython
echo Python 3.11 or newer is required. Install it from https://www.python.org/downloads/
echo During installation tick "Add python.exe to PATH".
pause
exit /b 1

:failed
echo Something went wrong. Read the message above.
pause
exit /b 1
