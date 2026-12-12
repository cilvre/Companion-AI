# Companion AI bootstrap for Windows: app venv + Qwen-TTS speech
# sidecar venv + speech model weights. PowerShell counterpart of
# scripts/bootstrap.sh with the same defaults and skip flags.
#
#   powershell -ExecutionPolicy Bypass -File scripts\bootstrap.ps1
#   .\scripts\bootstrap.ps1 -ForceVenv
#   .\scripts\bootstrap.ps1 -SkipSidecar -SkipModels   (no voice setup)
#   .\scripts\bootstrap.ps1 -SkipApp                   (voice-only rerun)
#   .\scripts\bootstrap.ps1 -RuntimeOnly               (skip VoiceDesign)
#
# Deliberately out of scope (same list as bootstrap.sh):
#   - LM Studio + chat GGUF: GUI installer, per-tier model choice,
#     vision/mmproj must stay disabled on 8 GB cards. System Setup in
#     the web UI verifies all of it.
#
# The sidecar lock (services/requirements-qwen-tts-windows.txt) pulls
# the CUDA torch build from the PyTorch cu130 index: the plain PyPI
# torch wheel on Windows is CPU-only.
#
# Environment overrides:
#   $env:APP_VENV      - app venv path (default .venv in the repo root)
#   $env:PYTHON_CMD    - python launcher (default "python")
#   $env:QWEN_TTS_DIR  - sidecar workspace (default
#                        $env:USERPROFILE\companion-workspace\qwen-tts,
#                        matching the supervisor's default)
param(
    [switch]$ForceVenv,
    [switch]$SkipApp,
    [switch]$SkipSidecar,
    [switch]$SkipModels,
    [switch]$RuntimeOnly
)

$ErrorActionPreference = "Stop"
$Repo = Split-Path -Parent $PSScriptRoot
$AppVenv = if ($env:APP_VENV) { $env:APP_VENV } else { Join-Path $Repo ".venv" }
$PythonCmd = if ($env:PYTHON_CMD) { $env:PYTHON_CMD } else { "python" }
$Workspace = if ($env:QWEN_TTS_DIR) { $env:QWEN_TTS_DIR } else { Join-Path $env:USERPROFILE "companion-workspace\qwen-tts" }
$SidecarVenv = Join-Path $Workspace "venv"
$SidecarPy = Join-Path $SidecarVenv "Scripts\python.exe"
$SidecarPip = Join-Path $SidecarVenv "Scripts\pip.exe"

function Say($msg) { Write-Host ""; Write-Host "== $msg" }

# ---------- preflight ----------
Say "preflight"

$python = Get-Command $PythonCmd -ErrorAction SilentlyContinue
if (-not $python) {
    Write-Host "$PythonCmd not found. Install Python 3.12+ from python.org and make sure 'Add to PATH' was checked." -ForegroundColor Red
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
if (-not $SkipApp) {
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
} else {
    Say "app environment (skipped)"
}

# ---------- speech sidecar ----------
if (-not $SkipSidecar) {
    Say "speech sidecar environment"
    New-Item -ItemType Directory -Force -Path (Join-Path $Workspace "models") | Out-Null

    # Same rule as the app venv: pip must be present too, so a run that
    # died mid-creation is recreated rather than reused broken.
    if ((Test-Path $SidecarPy) -and (Test-Path $SidecarPip) -and -not $ForceVenv) {
        Write-Host "sidecar venv exists: $SidecarVenv (use -ForceVenv to recreate)"
    } else {
        if ((Test-Path $SidecarVenv) -and $ForceVenv) {
            Remove-Item -Recurse -Force $SidecarVenv
        }
        Write-Host "creating sidecar venv: $SidecarVenv"
        & $PythonCmd -m venv $SidecarVenv
        if ($LASTEXITCODE -ne 0) { Write-Host "sidecar venv creation failed" -ForegroundColor Red; exit 1 }
    }

    & $SidecarPy -m pip install --quiet --upgrade pip
    & $SidecarPy -m pip install -r (Join-Path $Repo "services\requirements-qwen-tts-windows.txt")
    if ($LASTEXITCODE -ne 0) { Write-Host "sidecar pip install failed" -ForegroundColor Red; exit 1 }
} else {
    Say "speech sidecar environment (skipped)"
}

# ---------- speech model weights ----------
if (-not $SkipModels) {
    Say "speech model weights"
    New-Item -ItemType Directory -Force -Path (Join-Path $Workspace "models") | Out-Null
    $models = @(
        "Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice",
        "Qwen/Qwen3-TTS-12Hz-1.7B-Base"
    )
    if (-not $RuntimeOnly) {
        $models += "Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign"
    }

    # Same CLI resolution as setup-qwen-tts-models.sh: the venv's hf
    # executable (huggingface-cli as fallback). Do NOT invoke the old
    # python -m module form: that module is deprecated and removed in
    # newer huggingface_hub releases (guard test enforces this).
    $HfCli = Join-Path $SidecarVenv "Scripts\hf.exe"
    if (-not (Test-Path $HfCli)) {
        $HfCli = Join-Path $SidecarVenv "Scripts\huggingface-cli.exe"
    }
    if (-not (Test-Path $HfCli)) {
        Write-Host "no hf CLI in the sidecar venv - run without -SkipSidecar first" -ForegroundColor Red
        exit 1
    }

    # Warn (do not block) when free space looks tight (~4.3 GB per
    # model), mirroring the bash script's df check.
    $missing = @($models | Where-Object {
        $d = Join-Path (Join-Path $Workspace "models") (($_ -split "/")[1])
        -not ((Test-Path $d) -and ((Get-ChildItem $d | Measure-Object).Count -gt 0))
    })
    if ($missing.Count -gt 0) {
        $drive = ($Workspace -replace "^(.):.*", '$1')
        $freeGB = [math]::Round((Get-PSDrive $drive).Free / 1GB, 1)
        $needGB = [math]::Round($missing.Count * 4.6, 1)
        if ($freeGB -lt $needGB) {
            Write-Host "warning: $freeGB GiB free, roughly $needGB GiB needed for $($missing.Count) model(s)" -ForegroundColor Yellow
        }
    }

    foreach ($repo in $models) {
        $name = ($repo -split "/")[1]
        $dest = Join-Path (Join-Path $Workspace "models") $name
        if ((Test-Path $dest) -and ((Get-ChildItem $dest | Measure-Object).Count -gt 0)) {
            Write-Host "present: $name"
            continue
        }
        Write-Host "downloading: $repo -> $dest (~4.3 GB)"
        & $HfCli download $repo --local-dir $dest
        if ($LASTEXITCODE -ne 0) { Write-Host "model download failed: $repo" -ForegroundColor Red; exit 1 }
    }
    Write-Host "qwen-tts models ready in $(Join-Path $Workspace "models")"
} else {
    Say "speech model weights (skipped - rerun without -SkipModels later)"
}

# ---------- verification ----------
if (-not $SkipApp) {
    Say "doctor"
    & $venvPython -m app.doctor
    $doctorCode = $LASTEXITCODE
} else {
    # No app venv in play this run; nothing to verify against.
    $doctorCode = 0
}

# ---------- next steps ----------
Say "done"
Write-Host @"
Remaining manual steps (see docs/onboarding-new-user.md):
  1. Install LM Studio, load a tier GGUF, keep the vision/mmproj adapter
     DISABLED (crashes the load on 8 GB cards), start the local server.
  2. Start the app:  .\run_web.ps1 start
     then open:      http://127.0.0.1:8765
  3. Optional voice: .\run-tts.ps1 start
     (sidecar venv + models come from this script; skip flags
     -SkipSidecar/-SkipModels leave voice unconfigured)
"@

exit $doctorCode
