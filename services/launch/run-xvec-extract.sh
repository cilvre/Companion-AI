#!/usr/bin/env bash
# Creator-time x-vector extraction (short-lived; loads the 1.7B Base speaker
# encoder). On 8GB cards stop the CustomVoice runtime service first - Base and
# CustomVoice cannot both hold the GPU beside the chat model.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="${COMPANION_REPO:-$(cd "$HERE/../.." && pwd)}"
HOME_DIR="${QWEN_TTS_HOME:-$HOME/companion-workspace/qwen-tts}"
VENV="${QWEN_TTS_VENV:-$HOME_DIR/venv}"
HF="${HF_HOME:-$HOME/.cache/huggingface/hub}"
if [ -n "${QWEN_BASE_MODEL_PATH:-}" ]; then MODEL="$QWEN_BASE_MODEL_PATH"
elif [ -d "$HOME_DIR/models/Qwen3-TTS-12Hz-1.7B-Base" ]; then MODEL="$HOME_DIR/models/Qwen3-TTS-12Hz-1.7B-Base"
else MODEL="$(ls -d "$HF/models--Qwen--Qwen3-TTS-12Hz-1.7B-Base/snapshots/"*/ 2>/dev/null | head -n1)"; fi
[ -n "${MODEL:-}" ] && [ -d "$MODEL" ] || { echo "No 1.7B-Base model found; set QWEN_BASE_MODEL_PATH" >&2; exit 1; }
export PYTHONPATH="$REPO${PYTHONPATH:+:$PYTHONPATH}"
exec "$VENV/bin/python" -m services.xvec_extract --model-path "$MODEL" "$@"
