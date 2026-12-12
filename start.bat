@echo off
rem Thin first-run launcher for Windows (P1 wizard, piece D).
rem
rem Bootstrap if needed -> doctor gate -> start the web server
rem -> open the browser. Deliberately dumb: every real decision stays
rem in bootstrap.ps1 / doctor / run_web.ps1.
setlocal EnableExtensions

cd /d "%~dp0" || exit /b 1

if not exist run_web.py goto :notcheckout
if not exist app goto :notcheckout
if not exist requirements.txt goto :notcheckout

set "PY=.venv\Scripts\python.exe"

if not exist "%PY%" goto :bootstrap
"%PY%" -m pip --version >nul 2>&1 || goto :bootstrap
goto :doctor

:bootstrap
echo First run: bootstrapping the environment (this happens once)...
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\bootstrap.ps1
if errorlevel 1 (
  echo Bootstrap failed - see output above.
  pause
  exit /b 1
)

:doctor
echo Running environment checks...
set "DOCTOR_JSON=%TEMP%\companion-doctor.json"
"%PY%" -m app.doctor --json > "%DOCTOR_JSON%" 2>nul
if errorlevel 1 (
  echo Setup problems found - fix these, then run start.bat again:
  "%PY%" -c "import json,sys; [print('  - '+c['name']+': '+c['detail']) for c in json.load(open(sys.argv[1]))['checks'] if c['status']=='FAIL']" "%DOCTOR_JSON%" 2>nul || echo Could not read doctor output; run: .venv\Scripts\python -m app.doctor
  del "%DOCTOR_JSON%" >nul 2>&1
  pause
  exit /b 1
)
del "%DOCTOR_JSON%" >nul 2>&1

powershell -NoProfile -ExecutionPolicy Bypass -File run_web.ps1 start
if errorlevel 1 (
  echo start.bat: web server failed to start.
  pause
  exit /b 1
)

if "%COMPANION_WEB_PORT%"=="" set "COMPANION_WEB_PORT=8765"
set "URL=http://127.0.0.1:%COMPANION_WEB_PORT%/"

rem Wait up to 30s for the server to answer, then open the browser.
powershell -NoProfile -Command "for($i=0;$i -lt 30;$i++){ try { Invoke-WebRequest -UseBasicParsing -Uri $env:URL -TimeoutSec 1 | Out-Null; break } catch { Start-Sleep 1 } }"

echo Companion is up: %URL%
start "" "%URL%"
exit /b 0

:notcheckout
echo start.bat: this must live in the root of a companion-ai checkout.
pause
exit /b 1
