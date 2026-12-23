@echo off
rem One-click setup: creates the Python environment, installs the program and puts the icon on the desktop.
rem Safe to run again, for example after downloading a newer version.
setlocal
cd /d "%~dp0"
echo Installing the open invoices report in %CD%
echo.

set "PY="
py -3 -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>&1 && set "PY=py -3"
if not defined PY python -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>&1 && set "PY=python"
if not defined PY (
    echo Python 3.10 or newer was not found.
    echo Install it from https://www.python.org/downloads/ - tick "Add python.exe to PATH" - then run this again.
    goto :fail
)

if not exist ".venv\Scripts\python.exe" (
    echo Creating the Python environment...
    %PY% -m venv .venv || goto :fail
)
echo Installing the program - this takes a minute...
".venv\Scripts\python.exe" -m pip install --quiet --disable-pip-version-check -e . || goto :fail

echo Creating the desktop icon...
powershell -NoProfile -ExecutionPolicy Bypass -File "scripts\install_shortcut.ps1" || goto :fail

echo.
echo Setup finished. The first time, fill in the settings file that opened in Notepad and save it.
echo Then use the "Open invoices report" icon on the desktop.
pause
exit /b 0

:fail
echo.
echo Setup did not finish. Read the messages above, or send a photo of this window to whoever set this up for you.
pause
exit /b 1
