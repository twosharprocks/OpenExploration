@echo off
setlocal
cd /d "%~dp0" || exit /b 1
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -B -m caveflow.launcher
) else (
  python -B -m caveflow.launcher
)
if errorlevel 1 (
  echo Check Python 3.11 or later with Tcl/Tk and see the README.
  pause
)
