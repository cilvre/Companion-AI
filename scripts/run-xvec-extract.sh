#!/usr/bin/env bash
# Creator-time x-vector extraction (short-lived; loads the 1.7B Base speaker
# encoder). On 8GB cards stop the CustomVoice runtime service first - Base and
# CustomVoice cannot both hold the GPU beside the chat model. Prefer
# run-xvec-extract-flow.sh, which owns that choreography.
#
# Model resolution order: $QWEN_BASE_MODEL_PATH > $QWEN_TTS_DIR/models/ >
# Hugging Face hub cache.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="${COMPANION_REPO:-$(cd "$HERE/.." && pwd)}"
WORKSPACE="${QWEN_TTS_DIR:-$HOME/companion-workspace/qwen-tts}"
VENV="${QWEN_TTS_VENV:-$WORKSPACE/venv}"
HF="${HF_HOME:-$HOME/.cache/huggingface/hub}"
if [ -n "${QWEN_BASE_MODEL_PATH:-}" ]; then MODEL="$QWEN_BASE_MODEL_PATH"
elif [ -d "$WORKSPACE/models/Qwen3-TTS-12Hz-1.7B-Base" ]; then MODEL="$WORKSPACE/models/Qwen3-TTS-12Hz-1.7B-Base"
else MODEL="$(ls -d "$HF/models--Qwen--Qwen3-TTS-12Hz-1.7B-Base/snapshots/"*/ 2>/dev/null | head -n1)"; fi
[ -n "${MODEL:-}" ] && [ -d "$MODEL" ] || { echo "No 1.7B-Base model found; set QWEN_BASE_MODEL_PATH" >&2; exit 1; }
export PYTHONPATH="$REPO${PYTHONPATH:+:$PYTHONPATH}"
exec "$VENV/bin/python" -m services.xvec_extract --model-path "$MODEL" "$@"
