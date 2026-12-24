#!/usr/bin/env bash
# Qwen runtime speech service (port 9000).
#
# Model resolution order: $QWEN_TTS_MODEL_PATH > $QWEN_TTS_DIR/models/ >
# Hugging Face hub cache. The sidecar venv lives in the workspace
# ($QWEN_TTS_DIR, default ~/companion-workspace/qwen-tts); create it with
# scripts/bootstrap.sh (or see docs/onboarding-new-user.md).
#
# Extra arguments pass straight through to the service, e.g.:
#   ./scripts/run-tts.sh --dtype fp16      # recommended on AMD RDNA3
#                                          # (gfx1100 emulates bfloat16)
#   ./scripts/run-tts.sh --port 9001       # run alongside another instance
# See services/tts_entrypoint.py for the full flag list (--device,
# --attention, --dtype, --host, --port).
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="${COMPANION_REPO:-$(cd "$HERE/.." && pwd)}"
WORKSPACE="${QWEN_TTS_DIR:-$HOME/companion-workspace/qwen-tts}"
VENV="${QWEN_TTS_VENV:-$WORKSPACE/venv}"
HF="${HF_HOME:-$HOME/.cache/huggingface/hub}"
if [ -n "${QWEN_TTS_MODEL_PATH:-}" ]; then MODEL="$QWEN_TTS_MODEL_PATH"
elif [ -d "$WORKSPACE/models/Qwen3-TTS-12Hz-1.7B-CustomVoice" ]; then MODEL="$WORKSPACE/models/Qwen3-TTS-12Hz-1.7B-CustomVoice"
else MODEL="$(ls -d "$HF/models--Qwen--Qwen3-TTS-12Hz-1.7B-CustomVoice/snapshots/"*/ 2>/dev/null | head -n1)"; fi
[ -n "${MODEL:-}" ] && [ -d "$MODEL" ] || { echo "No 1.7B-CustomVoice model found; set QWEN_TTS_MODEL_PATH" >&2; exit 1; }
VOICE_ROOT="${QWEN_VOICE_ROOT:-$HOME/.local/share/companion-ai/speech/qwen/voices}"
# PyTorch allocator tuning, NVIDIA only. Expandable segments lower the caching
# allocator's retained high-water mark after long syntheses (measured ~780 MiB
# on RTX 2000 Ada; docs/spike-tts-streaming-2026-11-07.md). The ROCm build
# shares this allocator knob but has proven unstable with expandable segments,
# so gate on an actual NVIDIA device and never clobber an explicit operator
# setting.
if [ -z "${PYTORCH_CUDA_ALLOC_CONF:-}" ] \
   && command -v nvidia-smi >/dev/null 2>&1 \
   && nvidia-smi -L >/dev/null 2>&1; then
  export PYTORCH_CUDA_ALLOC_CONF="expandable_segments:True"
fi
export PYTHONPATH="$REPO${PYTHONPATH:+:$PYTHONPATH}"
exec "$VENV/bin/python" "$REPO/services/qwen_tts_service.py" \
  --model-path "$MODEL" --voice-root "$VOICE_ROOT" \
  --host 127.0.0.1 --port 9000 "$@"
