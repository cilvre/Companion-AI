#!/usr/bin/env bash
# Detached launcher for the Qwen runtime speech service (port 9000).
#
# scripts/run-tts.sh execs the service in the foreground, which pins a
# terminal open for the service's whole lifetime. This wrapper detaches
# it the same way run_web.sh does: setsid --fork, log file, and
# start/stop/restart/status by port owner.
#
# usage: scripts/tts.sh {start|stop|restart|status}
set -u
cd "$(dirname "$0")/.."
PORT="${COMPANION_TTS_PORT:-9000}"
LOG="${COMPANION_TTS_LOG:-/tmp/companion-tts.log}"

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
    setsid --fork bash scripts/run-tts.sh >>"$LOG" 2>&1 < /dev/null
    # Model load can take a while before the port binds; wait generously.
    for _ in $(seq 1 120); do
        sleep 0.5
        pid=$(pid_on_port)
        [ -n "$pid" ] && { echo "started pid=$pid"; return 0; }
    done
    echo "failed to bind :$PORT within 60s; check $LOG" >&2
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
    *)
        echo "usage: $0 {start|stop|restart|status}" >&2
        exit 2
        ;;
esac
