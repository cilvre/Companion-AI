# Companion AI bootstrap for Windows: creates the app venv and installs
# requirements. PowerShell counterpart of scripts/bootstrap.sh, scoped
# to the app environment.
#
#   powershell -ExecutionPolicy Bypass -File scripts\bootstrap.ps1
#   .\scripts\bootstrap.ps1 -ForceVenv
#
# Deliberately out of scope (same list as bootstrap.sh, plus Windows):
#   - LM Studio + chat GGUF: GUI installer, per-tier model choice,
#     vision/mmproj must stay disabled on 8 GB cards. System Setup in
#     the web UI verifies all of it.
#   - Qwen-TTS speech sidecar: its pins are CUDA wheels that exist on
#     Linux only; the voice path is not validated on Windows. The app
#     runs chat-only there (doctor reports the tts-endpoint as skipped).
#
# Environment overrides:
#   $env:APP_VENV    - venv path (default .venv in the repo root)
#   $env:PYTHON_CMD  - python launcher (default "python")
param(
    [switch]$ForceVenv
)

$ErrorActionPreference = "Stop"
$Repo = Split-Path -Parent $PSScriptRoot
$AppVenv = if ($env:APP_VENV) { $env:APP_VENV } else { Join-Path $Repo ".venv" }
$PythonCmd = if ($env:PYTHON_CMD) { $env:PYTHON_CMD } else { "python" }

function Say($msg) { Write-Host ""; Write-Host "== $msg" }

# ---------- preflight ----------
Say "preflight"

$python = Get-Command $PythonCmd -ErrorAction SilentlyContinue
if (-not $python) {
    Write-Host "$PythonCmd not found. Install Python 3.12+ from python.org" -
        "and make sure 'Add to PATH' was checked." -ForegroundColor Red
    exit 1
}
Write-Host "python:    $($python.Source)"

& $PythonCmd -c "import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)"
if ($LASTEXITCODE -ne 0) {
    $found = & $PythonCmd -c "import sys; print('.'.join(map(str, sys.version_info[:3])))"
    Write-Host "$PythonCmd is $found; the minimum supported runtime is 3.12." -ForegroundColor Red
    exit 1
}

& $PythonCmd -m venv --help *> $null
if ($LASTEXITCODE -ne 0) {
    Write-Host "python -m venv is not usable with this interpreter." -ForegroundColor Red
    exit 1
}

Write-Host "repo:      $Repo"
Write-Host "app venv:  $AppVenv"

# ---------- app environment ----------
Say "app environment"

$venvPython = Join-Path $AppVenv "Scripts\python.exe"
$venvPip = Join-Path $AppVenv "Scripts\pip.exe"

# Same rule as bootstrap.sh: a venv counts as existing only when pip is
# present too, so a run that died mid-creation is recreated, not reused.
$venvExists = (Test-Path $venvPython) -and (Test-Path $venvPip)

if ($venvExists -and -not $ForceVenv) {
    Write-Host "app venv exists: $AppVenv (use -ForceVenv to recreate)"
} else {
    if ((Test-Path $AppVenv) -and $ForceVenv) {
        Remove-Item -Recurse -Force $AppVenv
    }
    Write-Host "creating app venv: $AppVenv"
    & $PythonCmd -m venv $AppVenv
    if ($LASTEXITCODE -ne 0) { Write-Host "venv creation failed" -ForegroundColor Red; exit 1 }
}

& $venvPython -m pip install --quiet --upgrade pip
& $venvPython -m pip install -r (Join-Path $Repo "requirements.txt")
if ($LASTEXITCODE -ne 0) { Write-Host "pip install failed" -ForegroundColor Red; exit 1 }

# ---------- verification ----------
Say "doctor"
& $venvPython -m app.doctor
$doctorCode = $LASTEXITCODE

# ---------- next steps ----------
Say "done"
Write-Host @"
Remaining manual steps (see docs/onboarding-new-user.md):
  1. Install LM Studio, load a tier GGUF, keep the vision/mmproj adapter
     DISABLED (crashes the load on 8 GB cards), start the local server.
  2. Start the app:  .\run_web.ps1 start
     then open:      http://127.0.0.1:8765
  Voice (Qwen-TTS sidecar) is Linux-only today; Windows installs run
  chat-only and doctor reports the speech endpoint as skipped.
"@

exit $doctorCode
