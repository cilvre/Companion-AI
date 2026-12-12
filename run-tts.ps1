# Thin wrapper over the python service supervisor (Windows parity
# with scripts/tts.sh): the supervisor (python -m app.services) owns
# the speech sidecar lifecycle cross-platform, including the detached
# spawn and the sidecar venv resolution (app.services.tts_venv_python).
#
# Environment contract (set $env:NAME before calling):
#   APP_VENV - app venv path (default .venv in the repo root); the app
#              venv python runs the supervisor itself. The sidecar's
#              own venv/model come from QWEN_TTS_HOME / QWEN_TTS_VENV /
#              QWEN_TTS_MODEL_PATH (app.services defaults), same as Linux.
#
# usage: .\run-tts.ps1 {start|stop|restart|status}
param(
    [Parameter(Position = 0)]
    [string]$Action = "start"
)

$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot

if ($env:APP_VENV) {
    $Python = Join-Path $env:APP_VENV "Scripts\python.exe"
} else {
    $Python = ".venv\Scripts\python.exe"
}

switch ($Action) {
    "start" {
        & $Python -m app.services up tts
        exit $LASTEXITCODE
    }
    "stop" {
        & $Python -m app.services down tts --force
        exit $LASTEXITCODE
    }
    "restart" {
        & $Python -m app.services down tts --force
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
        Start-Sleep -Seconds 1
        & $Python -m app.services up tts
        exit $LASTEXITCODE
    }
    "status" {
        & $Python -m app.services status
        exit $LASTEXITCODE
    }
    default {
        Write-Error "usage: $PSCommandPath {start|stop|restart|status}"
        exit 2
    }
}
