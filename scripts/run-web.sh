#!/usr/bin/env bash
# Companion AI web interface (chooser + creator + chat UI).
#
# Launches run_web.py with the repo venv. Binds http://127.0.0.1:8765 by
# default; override with COMPANION_WEB_HOST / COMPANION_WEB_PORT. The active
# companion is resolved from application settings (the chooser offers
# "Create a companion" when none is active).
#
# Env: COMPANION_REPO   repo root (default: parent of this script)
#      COMPANION_VENV   venv dir (default: $COMPANION_REPO/.venv)
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="${COMPANION_REPO:-$(cd "$HERE/.." && pwd)}"
VENV="${COMPANION_VENV:-$REPO/.venv}"
[ -x "$VENV/bin/python" ] || { echo "No venv python at $VENV/bin/python; run scripts/bootstrap.sh" >&2; exit 1; }
cd "$REPO"
exec "$VENV/bin/python" run_web.py "$@"
