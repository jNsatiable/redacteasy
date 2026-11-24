@echo off
rem  redacteasy - double-click this file. (You can also drag pictures onto it.)
rem
rem  This file only (1) finds a Python on your computer and (2) starts app\launcher.pyw with it.
rem  It downloads nothing, changes no settings and needs no administrator rights.
rem  Prefer not to run a .bat? Double-click app\launcher.pyw instead - same result.
setlocal EnableExtensions
cd /d "%~dp0"
set "LAUNCH=%~dp0app\launcher.pyw"
set "PYW="

if not defined REDACTEASY_FAKE_NO_PYTHON (
  rem "py" is the Windows Python launcher. Try the versions the libraries are best supported on first.
  where py >nul 2>nul && (
    for %%V in (3.12 3.11 3.13 3.10 3.14 3.9) do (
      if not defined PYW (
        py -%%V -c "import tkinter" >nul 2>nul && set "PYW=pyw -%%V"
      )
    )
  )
  if not defined PYW (
    where pythonw >nul 2>nul && (
      pythonw -c "import sys, tkinter; sys.exit(0 if sys.version_info >= (3, 9) else 1)" >nul 2>nul && set "PYW=pythonw"
    )
  )
)

if defined PYW (
  if defined REDACTEASY_DRYRUN (
    echo %PYW% "%LAUNCH%" %*
    exit /b 0
  )
  start "" %PYW% "%LAUNCH%" %*
  exit /b 0
)

if defined REDACTEASY_DRYRUN (
  echo NO PYTHON FOUND
  exit /b 2
)
echo.
echo  redacteasy needs Python (a free program), and it was not found on this computer.
echo.
echo    1. Download and install Python 3.12 or newer from
echo       https://www.python.org/downloads/windows/
echo       (in the installer, leave "py launcher" ticked)
echo    2. Then double-click "Start redacteasy.bat" again.
echo.
choice /c YN /n /m " Open the Python download page now? [Y/N] "
if errorlevel 2 exit /b 1
start "" "https://www.python.org/downloads/windows/"
exit /b 1
