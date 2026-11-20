#!/usr/bin/env bash
# Detached launcher for the companion web server.
#
# run_web.py holds stdout open for its whole lifetime, which keeps SSH
# tool channels (and any caller waiting on the pipe) open forever.
# setsid --fork fully detaches the server: this script's child exits
# immediately, the server keeps running in its own session, and this
# script prints an outcome and returns.
#
# usage: ./run_web.sh {start|stop|restart|status}
set -u
cd "$(dirname "$0")"
PORT="${COMPANION_WEB_PORT:-8765}"
LOG="${COMPANION_WEB_LOG:-/tmp/companion-web.log}"
PYTHON="${COMPANION_WEB_PYTHON:-.venv/bin/python}"

pid_on_port() {
    ss -tlnp 2>/dev/null | grep ":$PORT " | grep -oP 'pid=\K[0-9]+' | head -1
}

do_stop() {
    local pid
    pid=$(pid_on_port)
    if [ -z "$pid" ]; then
        echo "not running"
        return 0
    fi
    kill "$pid"
    for _ in $(seq 1 20); do
        sleep 0.5
        [ -z "$(pid_on_port)" ] && { echo "stopped pid=$pid"; return 0; }
    done
    # TERM was ignored or graceful shutdown wedged (e.g. uvicorn waiting
    # on an open SSE stream); escalate to KILL as last resort.
    kill -9 "$pid" 2>/dev/null
    sleep 1
    [ -z "$(pid_on_port)" ] && { echo "killed pid=$pid"; return 0; }
    echo "still running after KILL: pid=$pid" >&2
    return 1
}

do_start() {
    local pid
    pid=$(pid_on_port)
    if [ -n "$pid" ]; then
        echo "already running pid=$pid"
        return 0
    fi
    setsid --fork "$PYTHON" run_web.py >>"$LOG" 2>&1 < /dev/null
    for _ in $(seq 1 40); do
        sleep 0.5
        pid=$(pid_on_port)
        [ -n "$pid" ] && { echo "started pid=$pid"; return 0; }
    done
    echo "failed to bind :$PORT within 20s; check $LOG" >&2
    return 1
}

case "${1:-start}" in
    start)   do_start ;;
    stop)    do_stop ;;
    restart) do_stop && sleep 1 && do_start ;;
    status)
        pid=$(pid_on_port)
        [ -n "$pid" ] && echo "running pid=$pid" || echo "not running"
        ;;
    *) echo "usage: $0 {start|stop|restart|status}" >&2; exit 2 ;;
esac
