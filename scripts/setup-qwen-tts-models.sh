#!/usr/bin/env bash
# Download the Qwen3-TTS model weights into the speech sidecar workspace.
#
# By default fetches the full trio used by the Creator flow and runtime:
#   Qwen3-TTS-12Hz-1.7B-CustomVoice   runtime voice            (~4.3 GB)
#   Qwen3-TTS-12Hz-1.7B-Base          Creator x-vector encoder (~4.3 GB)
#   Qwen3-TTS-12Hz-1.7B-VoiceDesign   Creator voice design     (~4.3 GB)
#
# --runtime-only skips VoiceDesign (runtime speech + xvec extraction only).
# Idempotent: models already present under models/ are skipped. Downloads
# use the Hugging Face CLI and resume automatically if interrupted.
#
# Requires the sidecar venv (scripts/bootstrap.sh creates it) or any
# environment providing `hf` / `huggingface-cli`.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORKSPACE="${QWEN_TTS_DIR:-$HOME/companion-workspace/qwen-tts}"
VENV="${QWEN_TTS_VENV:-$WORKSPACE/venv}"
MODELS_DIR="$WORKSPACE/models"

RUNTIME_ONLY=0
LIST_ONLY=0
for arg in "$@"; do
  case "$arg" in
    --runtime-only) RUNTIME_ONLY=1 ;;
    --list) LIST_ONLY=1 ;;
    *) echo "unknown argument: $arg (use --runtime-only or --list)" >&2; exit 2 ;;
  esac
done

REPOS=("Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice" "Qwen/Qwen3-TTS-12Hz-1.7B-Base")
[ "$RUNTIME_ONLY" -eq 1 ] || REPOS+=("Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign")

if [ "$LIST_ONLY" -eq 1 ]; then
  printf '%s\n' "${REPOS[@]}"
  exit 0
fi

find_hf_cli() {
  for candidate in "$VENV/bin/hf" "$VENV/bin/huggingface-cli" ; do
    [ -x "$candidate" ] && { echo "$candidate"; return 0; }
  done
  command -v hf 2>/dev/null && return 0
  command -v huggingface-cli 2>/dev/null && return 0
  return 1
}

HF_CLI="$(find_hf_cli)" || {
  echo "No Hugging Face CLI found. Run scripts/bootstrap.sh first, or" >&2
  echo "install huggingface_hub in the sidecar venv ($VENV)." >&2
  exit 1
}

mkdir -p "$MODELS_DIR"

NEEDED=0
for repo in "${REPOS[@]}"; do
  name="${repo#*/}"
  if [ -d "$MODELS_DIR/$name" ] && [ -n "$(ls -A "$MODELS_DIR/$name" 2>/dev/null)" ]; then
    echo "present: $name (skipped)"
  else
    NEEDED=$((NEEDED + 1))
  fi
done

if [ "$NEEDED" -gt 0 ]; then
  # ~4.3 GB per model; warn (do not block) when free space looks tight.
  avail_kb=$(df -Pk "$MODELS_DIR" | awk 'NR==2 {print $4}')
  need_kb=$((NEEDED * 4600 * 1024))
  if [ "$avail_kb" -lt "$need_kb" ]; then
    echo "warning: about $((avail_kb / 1024 / 1024)) GiB free, roughly $((need_kb / 1024 / 1024)) GiB needed for $NEEDED model(s)" >&2
  fi
fi

for repo in "${REPOS[@]}"; do
  name="${repo#*/}"
  dest="$MODELS_DIR/$name"
  if [ -d "$dest" ] && [ -n "$(ls -A "$dest" 2>/dev/null)" ]; then
    echo "present: $name"
    continue
  fi
  echo "downloading: $repo -> $dest"
  "$HF_CLI" download "$repo" --local-dir "$dest"
done

echo "qwen-tts models ready in $MODELS_DIR"
