#!/usr/bin/env bash
# Qwen VoiceDesign service (port 9001) - Creator-time voice generation only.
# On 8GB cards: run with --device cpu while chat model is resident,
# or swap the chat model out in LM Studio and let it use the GPU.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="${COMPANION_REPO:-$(cd "$HERE/../.." && pwd)}"
HOME_DIR="${QWEN_TTS_HOME:-$HOME/companion-workspace/qwen-tts}"
VENV="${QWEN_TTS_VENV:-$HOME_DIR/venv}"
HF="${HF_HOME:-$HOME/.cache/huggingface/hub}"
if [ -n "${QWEN_VD_MODEL_PATH:-}" ]; then MODEL="$QWEN_VD_MODEL_PATH"
elif [ -d "$HOME_DIR/models/Qwen3-TTS-12Hz-1.7B-VoiceDesign" ]; then MODEL="$HOME_DIR/models/Qwen3-TTS-12Hz-1.7B-VoiceDesign"
else MODEL="$(ls -d "$HF/models--Qwen--Qwen3-TTS-12Hz-1.7B-VoiceDesign/snapshots/"*/ 2>/dev/null | head -n1)"; fi
[ -n "${MODEL:-}" ] && [ -d "$MODEL" ] || { echo "No 1.7B-VoiceDesign model found; set QWEN_VD_MODEL_PATH" >&2; exit 1; }
export PYTHONPATH="$REPO${PYTHONPATH:+:$PYTHONPATH}"
exec "$VENV/bin/python" "$REPO/services/qwen_voice_design_service.py" \
  --model-path "$MODEL" --host 127.0.0.1 --port 9001 "$@"
