@echo off
rem Drop one or more .3mf projects onto this file to convert them, using the choices in settings.json.
rem The file names are read by profile_port\drop.py, not here, so that a name with & or % in it is safe.
setlocal DisableDelayedExpansion
title print-profile-porter
pushd "%~dp0"
set "PY=python"
python -c "" >nul 2>&1 || set "PY=py -3"
%PY% -c "import sys; sys.exit(sys.version_info < (3, 9))" >nul 2>&1
if errorlevel 1 (
  echo You need Python 3.9 or newer. Get it from https://www.python.org/downloads/
  echo and tick "Add python.exe to PATH" when you install it.
  pause
  exit
)
setlocal EnableDelayedExpansion
set "PROFILE_PORT_DROP=!cmdcmdline!"
%PY% -m profile_port.drop
echo.
pause
rem A plain "exit" on purpose: it stops Windows from running whatever comes after an & in a file name.
exit
