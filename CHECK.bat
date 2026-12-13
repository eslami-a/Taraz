@echo off
setlocal
cd /d "%~dp0"
title Taraz - Diagnostics

echo.
echo  ==========================================================
echo   TARAZ - startup diagnostics (English only on purpose)
echo  ==========================================================
echo.

echo  [1] Project folder
echo      %~dp0
if exist "%~dp0app\main.py" (echo      app\main.py .......... FOUND) else (echo      app\main.py .......... MISSING - re-extract the ZIP)
if exist "%~dp0frontend\index.html" (echo      frontend\index.html .. FOUND) else (echo      frontend\index.html .. MISSING - re-extract the ZIP)
echo.

echo  [2] Python
set "PY="
where py >nul 2>nul
if %errorlevel%==0 (
  for /f "delims=" %%v in ('py -3 -c "import sys;print(sys.version.split()[0])" 2^>nul') do echo      py -3 ................ %%v
  py -3 -c "import sys; sys.exit(0 if sys.version_info>=(3,9) else 1)" >nul 2>nul
  if not errorlevel 1 (
    set "PY=py -3"
    echo      version .............. OK ^(3.9+^)
  ) else (
    echo      version .............. TOO OLD - needs 3.9 or newer
  )
)
where python >nul 2>nul
if %errorlevel%==0 (
  for /f "delims=" %%v in ('python -c "import sys;print(sys.version.split()[0])" 2^>nul') do echo      python ............... %%v
)
if not defined PY (
  if exist "%~dp0tools\python\python.exe" (
    echo      portable ............ tools\python\python.exe FOUND
    echo      use START.bat - it will pick it automatically
  ) else (
    echo      portable ............ not downloaded yet
  )
)
if not defined PY (
  echo.
  echo      ! No usable Python found on PATH. START.bat can download one.
)
echo.

echo  [3] Config and token
if exist "%~dp0config\taraz.toml" (echo      config\taraz.toml .... FOUND) else (echo      config\taraz.toml .... not present ^(defaults are used^))
if exist "%~dp0config\secret.toml" (echo      config\secret.toml ... FOUND - a token is remembered) else (echo      config\secret.toml ... not present - token will be asked at startup)
echo.

echo  [4] Proxy (v2rayN) on 127.0.0.1:10808
powershell.exe -NoProfile -Command "$r = Test-NetConnection -ComputerName 127.0.0.1 -Port 10808 -WarningAction SilentlyContinue -InformationLevel Quiet; if ($r) { Write-Host '      10808 ................ OPEN (v2rayN is running)' } else { Write-Host '      10808 ................ CLOSED - start v2rayN and enable the mixed port' }" 2>nul
echo.

echo  [5] Internet reachability (via proxy if open)
powershell.exe -NoProfile -Command "try { $p=@{}; try { $p['Proxy']='http://127.0.0.1:10808' } catch {}; $r = Invoke-WebRequest -Uri 'https://api.telegram.org' -UseBasicParsing -TimeoutSec 8 @p; Write-Host '      api.telegram.org ..... REACHABLE' } catch { if ($_.Exception.Response) { Write-Host '      api.telegram.org ..... REACHABLE (answered)' } else { Write-Host '      api.telegram.org ..... NOT REACHABLE - check proxy / internet' } }" 2>nul
echo.

echo  [6] OpenSSH client (needed for the tunnel)
where ssh >nul 2>nul
if %errorlevel%==0 (echo      ssh .................. FOUND) else (echo      ssh .................. MISSING - Settings ^> Optional features ^> OpenSSH Client)
echo.

echo  [7] Last log lines (logs\taraz.log)
if exist "%~dp0logs\taraz.log" (
  powershell.exe -NoProfile -Command "Get-Content '%~dp0logs\taraz.log' -Tail 12" 2>nul
) else (
  echo      no log yet - the app has never run
)
echo.
echo  ==========================================================
echo   Send this window's text if you need help.
echo  ==========================================================
echo.
pause >nul
endlocal
