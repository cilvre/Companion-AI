#!/usr/bin/env bash
# companion-ai bootstrap: create the app venv and install pinned deps.
#
# Idempotent and non-destructive: an existing .venv is reused unless
# --force recreates it. Does NOT start services or touch model/voice
# assets - it prints the remaining manual steps when done.
#
# Usage: ./install.sh [--force] [--python /path/to/python3.12]
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$HERE"

FORCE=0
PY="${COMPANION_PYTHON:-}"
while [ $# -gt 0 ]; do
  case "$1" in
    --force) FORCE=1 ;;
    --python) shift; PY="$1" ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
  shift
done

# 1. Find a suitable interpreter (>= 3.10, prefer 3.12).
if [ -z "$PY" ]; then
  for cand in python3.12 python3.13 python3.11 python3.10 python3; do
    if command -v "$cand" >/dev/null 2>&1; then PY="$(command -v "$cand")"; break; fi
  done
fi
[ -n "$PY" ] || { echo "No python3 (>=3.10) found. Install Python 3.12 and re-run." >&2; exit 1; }
"$PY" -c 'import sys; sys.exit(0 if sys.version_info[:2] >= (3,10) else 1)' \
  || { echo "$PY is older than 3.10; companion-ai needs 3.10+ (3.12 tested)." >&2; exit 1; }
echo "Using interpreter: $PY ($("$PY" --version 2>&1))"

# 2. Create or reuse the venv.
if [ -d .venv ] && [ "$FORCE" -eq 0 ]; then
  echo "Reusing existing .venv (pass --force to recreate)."
else
  [ -d .venv ] && [ "$FORCE" -eq 1 ] && { echo "Removing existing .venv (--force)"; rm -rf .venv; }
  echo "Creating venv .venv ..."
  "$PY" -m venv .venv
fi

# 3. Install pinned dependencies.
echo "Installing pinned dependencies (requirements.txt) ..."
.venv/bin/python -m pip install --upgrade pip >/dev/null
.venv/bin/python -m pip install -r requirements.txt

# 4. Report environment state with the doctor.
echo
echo "Running environment doctor ..."
.venv/bin/python -m app.doctor || true

# 5. Print remaining manual steps (not automated on purpose).
cat <<'STEPS'

--------------------------------------------------------------
Next steps (manual - these need judgment about your hardware):

1. Chat model: install LM Studio (or llama.cpp llama-server), load an
   OpenAI-compatible model, and note its endpoint (default
   http://127.0.0.1:1234/v1). Set it in System Setup.

2. Voice service: create the separate Qwen-TTS venv and launch it:
     services/launch/run-tts.sh
   (needs its own venv with torch + qwen_tts; see services/launch/).

3. Image generation (optional): point System Setup's image_endpoint at
   a running ComfyUI (default http://127.0.0.1:8189). Leave image
   generation disabled if you have no ComfyUI.

4. Re-run the doctor to confirm everything is reachable:
     .venv/bin/python -m app.doctor

Then start the web app:  ./run_web.sh start
--------------------------------------------------------------
STEPS
