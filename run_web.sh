#!/usr/bin/env bash
# Thin wrapper over the python service supervisor (milestone 13 inc 3).
#
# The supervisor (python -m app.services) owns the web service
# lifecycle cross-platform; this script keeps the historical
# start|stop|restart|status interface and muscle memory intact.
#
# Environment contract preserved:
#   COMPANION_WEB_PORT, COMPANION_WEB_LOG, COMPANION_WEB_PYTHON
#
# usage: ./run_web.sh {start|stop|restart|status}
set -u
cd "$(dirname "$0")"
PYTHON="${COMPANION_WEB_PYTHON:-.venv/bin/python}"

case "${1:-start}" in
    start)   exec "$PYTHON" -m app.services up web ;;
    stop)    # --force preserves the historical behavior of stopping
             # whatever holds the port, even if started outside the
             # supervisor (e.g. an older detached process).
             exec "$PYTHON" -m app.services down web --force ;;
    restart) "$PYTHON" -m app.services down web --force && sleep 1 \
             && exec "$PYTHON" -m app.services up web ;;
    status)  exec "$PYTHON" -m app.services status ;;
    *) echo "usage: $0 {start|stop|restart|status}" >&2; exit 2 ;;
esac
