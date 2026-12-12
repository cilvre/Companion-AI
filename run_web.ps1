# Thin wrapper over the python service supervisor (milestone 16 inc 3).
#
# PowerShell parity with run_web.sh: the supervisor
# (python -m app.services) owns the web service lifecycle
# cross-platform; this script keeps the historical
# start|stop|restart|status interface on Windows.
#
# Environment contract preserved (set $env:NAME before calling):
#   COMPANION_WEB_PORT, COMPANION_WEB_LOG, COMPANION_WEB_PYTHON
#
# usage: .\run_web.ps1 {start|stop|restart|status}
param(
    [Parameter(Position = 0)]
    [string]$Action = "start"
)

$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot

if ($env:COMPANION_WEB_PYTHON) {
    $Python = $env:COMPANION_WEB_PYTHON
} else {
    $Python = ".venv\Scripts\python.exe"
}

switch ($Action) {
    "start" {
        & $Python -m app.services up web
        exit $LASTEXITCODE
    }
    "stop" {
        # --force preserves the historical behavior of stopping
        # whatever holds the port, even if started outside the
        # supervisor.
        & $Python -m app.services down web --force
        exit $LASTEXITCODE
    }
    "restart" {
        & $Python -m app.services down web --force
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
        Start-Sleep -Seconds 1
        & $Python -m app.services up web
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
