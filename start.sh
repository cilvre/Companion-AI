#!/usr/bin/env bash
# Thin first-run launcher for macOS/Linux (P1 wizard, piece D).
#
# Bootstrap if needed -> doctor --json gate -> start the web server ->
# open the browser. Deliberately dumb: every real decision stays in
# bootstrap.sh / doctor / run_web.sh.
set -u

cd "$(dirname "$0")" || exit 1

if [ ! -f run_web.py ] || [ ! -d app ] || [ ! -f requirements.txt ]; then
  echo "start.sh: this must live in the root of a companion-ai checkout." >&2
  exit 1
fi

PYTHON=".venv/bin/python"

if [ ! -x "$PYTHON" ] || ! "$PYTHON" -m pip --version >/dev/null 2>&1; then
  echo "First run: bootstrapping the environment (this happens once)..."
  bash scripts/bootstrap.sh || { echo "Bootstrap failed - see output above." >&2; exit 1; }
fi

echo "Running environment checks..."
DOCTOR_JSON="$(mktemp)"

if ! "$PYTHON" -m app.doctor --json >"$DOCTOR_JSON" 2>/dev/null; then
  echo "Setup problems found - fix these, then run start.sh again:"
  "$PYTHON" -c '
import json, sys
for check in json.load(open(sys.argv[1]))["checks"]:
    if check["status"] == "FAIL":
        print("  - " + check["name"] + ": " + check["detail"])
' "$DOCTOR_JSON" 2>/dev/null \
    || echo "Could not read doctor output; run: $PYTHON -m app.doctor"
  rm -f "$DOCTOR_JSON"
  exit 1
fi

rm -f "$DOCTOR_JSON"

bash run_web.sh start || { echo "start.sh: web server failed to start." >&2; exit 1; }

URL="http://127.0.0.1:${COMPANION_WEB_PORT:-8765}/"

for _ in $(seq 1 30); do
  if "$PYTHON" -c "import urllib.request,sys; urllib.request.urlopen('$URL', timeout=1)" 2>/dev/null; then
    break
  fi
  sleep 1
done

echo "Companion is up: $URL"
if command -v open >/dev/null 2>&1; then
  open "$URL"
elif command -v xdg-open >/dev/null 2>&1; then
  xdg-open "$URL"
fi
