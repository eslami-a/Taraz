@echo off
setlocal
cd /d "%~dp0"
title Taraz - Persian Telegram Mini App

rem ============================================================
rem  Taraz launcher (Windows)
rem  1) Prefer the Windows "py" launcher, then "python" on PATH (3.9+)
rem  2) If neither exists, download a portable Python into tools\
rem  3) Run app\main.py, which asks for the bot token at runtime
rem  Requirements: 64-bit Windows, internet, v2rayN on 127.0.0.1:10808,
rem  and the Windows OpenSSH Client (Settings > Optional features).
rem ============================================================

echo.
echo  ============================================
echo   TARAZ - Persian expense tracker (mini app)
echo  ============================================
echo.
echo  Tip: run "START.bat --save-token" once to remember your bot token.
echo.

rem --- pick a Python that is 3.9+ (the app works on 3.9 through 3.13) ------
rem  An older Python crashes instantly with a traceback, which looks like
rem  "the bot does not start". Probe the version first and say what to do.

set "PY="
where py >nul 2>nul
if %errorlevel%==0 (
  py -3 -c "import sys; sys.exit(0 if sys.version_info>=(3,9) else 1)" >nul 2>nul
  if not errorlevel 1 set "PY=py -3"
)

if not defined PY (
  where python >nul 2>nul
  if %errorlevel%==0 (
    python -c "import sys; sys.exit(0 if sys.version_info>=(3,9) else 1)" >nul 2>nul
    if not errorlevel 1 set "PY=python"
  )
)

if defined PY (
  %PY% "%~dp0app\main.py" %*
  goto :done
)

rem A Python exists but is too old: do not run it, use the portable build.
where python >nul 2>nul
if %errorlevel%==0 (
  echo.
  echo  Your installed Python is older than 3.9. Using the portable build instead.
  echo.
)

echo Python not found. Trying to download portable Python (first run only)...
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\bootstrap.ps1"
if errorlevel 1 goto :failed

"%~dp0tools\python\python.exe" "%~dp0app\main.py" %*
goto :done

:failed
echo.
echo  ==============================================================
echo   Startup failed. Readable diagnostics:
echo    - Install Python 3.9+ (3.11 recommended) from
echo      https://www.python.org/downloads/
echo      (tick "Add python.exe to PATH"), then run START.bat again.
echo    - Or check your internet proxy (v2rayN on 127.0.0.1:10808)
echo      and that Windows OpenSSH Client is installed.
echo    - Full details are in the logs\ folder next to START.bat.
echo  ==============================================================
echo.

:done
echo.
echo Program stopped. Press any key to close this window.
pause >nul
endlocal
