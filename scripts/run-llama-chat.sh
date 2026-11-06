#!/usr/bin/env bash
# llama.cpp chat server (llama-server) with validated tier launch profiles.
#
# Operator-launched, like run-tts.sh: Companion AI never manages this process.
# Point the app at it with COMPANION_CHAT_PROVIDER=llamacpp,
# COMPANION_CHAT_MODEL_URL=http://127.0.0.1:${PORT}/v1/chat/completions, and
# COMPANION_CHAT_MODEL=<alias>.
#
# Tiers (measured on the Dell RTX 2000 Ada 8 GiB, co-resident with the
# Qwen TTS runtime at ~4.2 GiB; see docs/onboarding-new-user.md):
#   high  Qwen3.6-35B-A3B Q4_K_M, -ngl 6   (~3.5 GiB llama-server VRAM)
#   low   Qwen3.5-4B Q4_K_M, full offload  (~3.2 GiB llama-server VRAM @8k)
#
# Vision/mmproj adapters stay disabled (--no-mmproj-auto): the projector's
# fixed GPU allocation is the crash class on 8 GiB cards (GAP 4).
#
# Env: LLAMA_TIER=high|low (default low)
#      LLAMA_DIR     workspace (default ~/companion-workspace/llama)
#      LLAMA_SERVER  binary path override
#      LLAMA_MODEL   GGUF path override (else tier default under LM_MODEL_DIR)
#      LM_MODEL_DIR  GGUF search root (default ~/.lmstudio/models)
#      LLAMA_CTX     context size (default 8192)
#      PORT          listen port (default 9931)
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LLAMA_DIR="${LLAMA_DIR:-$HOME/companion-workspace/llama}"
TIER="${LLAMA_TIER:-low}"
PORT="${PORT:-9931}"
CTX="${LLAMA_CTX:-8192}"
LM_MODEL_DIR="${LM_MODEL_DIR:-$HOME/.lmstudio/models}"

if [ -n "${LLAMA_SERVER:-}" ]; then
  SERVER="$LLAMA_SERVER"
else
  SERVER="$(find "$LLAMA_DIR/bin" -name llama-server -type f 2>/dev/null | sort | tail -n1)"
fi
[ -n "${SERVER:-}" ] && [ -x "$SERVER" ] || { echo "No llama-server found under $LLAMA_DIR/bin; set LLAMA_SERVER" >&2; exit 1; }

CUDART_DIR="$(dirname "$(find "$LLAMA_DIR/cudart" -name 'libcudart.so*' 2>/dev/null | head -n1)")"
[ -n "${CUDART_DIR:-}" ] && [ -d "$CUDART_DIR" ] && export LD_LIBRARY_PATH="${CUDART_DIR}${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"

case "$TIER" in
  high)
    NGL=6
    MODEL="${LLAMA_MODEL:-$(find "$LM_MODEL_DIR" -name 'Qwen3.6-35B-A3B-Q4_K_M.gguf' 2>/dev/null | head -n1)}"
    ALIAS="qwen3.6-35b-a3b"
    ;;
  low)
    NGL=99
    MODEL="${LLAMA_MODEL:-$(find "$LM_MODEL_DIR" -name 'Qwen3.5-4B-Q4_K_M.gguf' 2>/dev/null | head -n1)}"
    ALIAS="qwen3.5-4b"
    ;;
  *)
    echo "LLAMA_TIER must be high or low (got $TIER)" >&2; exit 1 ;;
esac
[ -n "${MODEL:-}" ] && [ -f "$MODEL" ] || { echo "No GGUF for tier $TIER; set LLAMA_MODEL" >&2; exit 1; }

exec "$SERVER" -m "$MODEL" -c "$CTX" -ngl "$NGL" --no-mmproj-auto \
  --host 127.0.0.1 --port "$PORT" --alias "$ALIAS" "$@"
