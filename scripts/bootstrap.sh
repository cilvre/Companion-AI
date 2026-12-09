#!/usr/bin/env bash
# Companion AI bootstrap: create both Python environments and fetch the
# speech model weights. Run once after cloning the repo.
#
#   scripts/bootstrap.sh                  app venv + sidecar venv + all models
#   scripts/bootstrap.sh --runtime-only   skip the VoiceDesign model
#   scripts/bootstrap.sh --skip-models    environments only (weights later)
#   scripts/bootstrap.sh --force-venv     recreate existing venvs from scratch
#
# Deliberately NOT automated: the chat model and LM Studio (GUI installer,
# per-tier GGUF choice, vision/mmproj must stay disabled) - see
# docs/onboarding-new-user.md section 6.
#
# Two venvs are intentional: the app runs CPU-only torch (Whisper/VAD on CPU
# by design) while the speech services need CUDA torch.
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WORKSPACE="${QWEN_TTS_DIR:-$HOME/companion-workspace/qwen-tts}"
APP_VENV="${APP_VENV:-$REPO/.venv}"
SIDECAR_VENV="${QWEN_TTS_VENV:-$WORKSPACE/venv}"
PYTHON="${PYTHON:-python3}"

SKIP_APP=0
SKIP_SIDECAR=0
SKIP_MODELS=0
FORCE_VENV=0
MODEL_ARGS=()
for arg in "$@"; do
  case "$arg" in
    --skip-app) SKIP_APP=1 ;;
    --skip-sidecar) SKIP_SIDECAR=1 ;;
    --skip-models) SKIP_MODELS=1 ;;
    --runtime-only) MODEL_ARGS+=(--runtime-only) ;;
    --force-venv) FORCE_VENV=1 ;;
    *) echo "unknown argument: $arg" >&2; exit 2 ;;
  esac
done

say() { printf '\n== %s\n' "$*"; }

# ---------- preflight ----------
say "preflight"
command -v "$PYTHON" >/dev/null 2>&1 || { echo "$PYTHON not found" >&2; exit 1; }
"$PYTHON" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)' \
  || echo "warning: $PYTHON is $("$PYTHON" -V 2>&1); the known-good runtime is 3.14" >&2
"$PYTHON" -m venv --help >/dev/null 2>&1 \
  || { echo "python3-venv is missing. Install it: sudo apt install python3-venv" >&2; exit 1; }
command -v curl >/dev/null 2>&1 || echo "warning: curl not found (health checks will fail)" >&2
echo "repo:      $REPO"
echo "workspace: $WORKSPACE"

make_venv() {
  local path="$1" label="$2"
  # A venv counts as existing only if pip is present too: a run that
  # died mid-creation (e.g. missing python3-venv leaves a python
  # symlink but no pip) would otherwise be treated as complete and
  # every retry would fail on the missing pip (3090box DoD finding).
  if [ -x "$path/bin/python" ] && [ -x "$path/bin/pip" ] \
     && [ "$FORCE_VENV" -eq 0 ]; then
    echo "$label venv exists: $path (use --force-venv to recreate)"
    return 0
  fi
  if [ -d "$path" ] && [ "$FORCE_VENV" -eq 1 ]; then
    rm -rf "$path"
  fi
  echo "creating $label venv: $path"
  "$PYTHON" -m venv "$path"
  "$path/bin/pip" install --quiet --upgrade pip
}

# ---------- app environment ----------
if [ "$SKIP_APP" -eq 0 ]; then
  say "app environment"
  make_venv "$APP_VENV" app
  "$APP_VENV/bin/pip" install -r "$REPO/requirements.txt"
else
  say "app environment (skipped)"
fi

# ---------- speech sidecar ----------
if [ "$SKIP_SIDECAR" -eq 0 ]; then
  say "speech sidecar environment"
  mkdir -p "$WORKSPACE/models"
  make_venv "$SIDECAR_VENV" sidecar
  "$SIDECAR_VENV/bin/pip" install -r "$REPO/services/requirements-qwen-tts.txt"
else
  say "speech sidecar environment (skipped)"
fi

# ---------- model weights ----------
if [ "$SKIP_MODELS" -eq 0 ]; then
  say "speech model weights"
  "$REPO/scripts/setup-qwen-tts-models.sh" ${MODEL_ARGS[@]+"${MODEL_ARGS[@]}"}
else
  say "speech model weights (skipped - run scripts/setup-qwen-tts-models.sh later)"
fi

# ---------- next steps ----------
say "done"
cat <<NEXT
Remaining manual steps (see docs/onboarding-new-user.md):
  1. Install LM Studio, load a tier GGUF, keep the vision/mmproj adapter
     DISABLED (crashes the load on 8 GB cards), start the local server.
  2. Start speech:  $REPO/scripts/run-tts.sh
     then check:    curl -s http://127.0.0.1:9000/health
  3. Start the app: $APP_VENV/bin/python $REPO/run_web.py
NEXT
