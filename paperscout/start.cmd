@echo off
rem PaperScout: one click. Sets everything up the first time (about 5 to 10 minutes), then opens the demo.
cd /d "%~dp0"
title PaperScout
set PY=
where py >nul 2>nul && set "PY=py -3"
if not defined PY where python >nul 2>nul && set "PY=python"
if not defined PY (
  echo Python 3.10 or newer is needed: https://www.python.org/downloads/  ^(tick "Add python.exe to PATH"^)
  pause & exit /b 1
)
if not exist ".venv\Scripts\python.exe" (
  echo Creating a Python environment in .venv ...
  %PY% -m venv .venv || (echo Could not create the environment. & pause & exit /b 1)
)
echo Installing packages (first time takes a few minutes) ...
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r requirements.txt || (echo Package install failed. Check your internet connection and run start.cmd again. & pause & exit /b 1)
".venv\Scripts\python.exe" -m paperscout.launch
pause
