#!/usr/bin/env bash
# Exclusive-GPU voice model swap for the Creator VoiceDesign subflow.
#
# Invoked by the Creator flow GPU-task coordinator as:
#   run-voice-design-swap.sh --direction to-design|to-runtime [--status-file PATH]
#
# On an 8 GB card the VoiceDesign model cannot co-reside with the
# CustomVoice runtime service, so entering the Design subflow swaps the
# runtime out and VoiceDesign in, and leaving swaps back. Idempotent in
# both directions: if the target service is already healthy the script
# only enforces exclusivity (stops the other service if running) and
# exits 0. When --status-file is given, stages are appended as JSON
# lines ({"stage": "...", "at": <epoch>}) for the browser to render.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TTS_HEALTH_URL="${QWEN_TTS_HEALTH_URL:-http://127.0.0.1:9000/health}"
DESIGN_HEALTH_URL="${QWEN_VOICE_DESIGN_HEALTH_URL:-http://127.0.0.1:9001/health}"
TTS_LOG="${QWEN_TTS_LOG:-/tmp/tts_service.out}"
DESIGN_LOG="${QWEN_VOICE_DESIGN_LOG:-/tmp/voice_design_service.out}"

# Apple silicon: the supervisor launches local speech services with
# explicit MPS flags (PROFILE_TTS_ARGS in app/services). The swap
# script must match, or a swapped-in service silently falls back to
# CPU (resolve_model_device "auto" is CUDA-or-CPU only). Plain string
# so empty expansion stays safe under set -u on bash 3.2.
if [ "$(uname)" = "Darwin" ]; then
  DEVICE_ARGS="--device mps --dtype float32"
else
  DEVICE_ARGS=""
fi

DIRECTION=""
STATUS_FILE=""
while [ $# -gt 0 ]; do
  case "$1" in
    --direction) DIRECTION="$2"; shift 2 ;;
    --status-file) STATUS_FILE="$2"; shift 2 ;;
    *) echo "unknown argument: $1" >&2; exit 2 ;;
  esac
done
case "$DIRECTION" in
  to-design|to-runtime) ;;
  *) echo "--direction must be to-design or to-runtime" >&2; exit 2 ;;
esac

stage() {
  [ -n "$STATUS_FILE" ] || return 0
  printf '{"stage": "%s", "at": %s}\n' "$1" "$(date +%s)" >> "$STATUS_FILE"
}

healthy() { curl -fsS "$1" >/dev/null 2>&1; }

wait_healthy() {
  for _ in $(seq 1 60); do
    sleep 5
    healthy "$1" && return 0
  done
  return 1
}

if [ "$DIRECTION" = "to-design" ]; then
  if healthy "$DESIGN_HEALTH_URL"; then
    pkill -f 'qwen_tts_servic[e]' 2>/dev/null || true
    stage done
    echo "voice design already resident"
    exit 0
  fi
  stage stopping_speech
  pkill -f 'qwen_tts_servic[e]' 2>/dev/null || true
  sleep 3
  stage starting_design
  # shellcheck disable=SC2086
  nohup "$SCRIPT_DIR/run-voice-design.sh" $DEVICE_ARGS > "$DESIGN_LOG" 2>&1 &
  stage waiting_ready
  if ! wait_healthy "$DESIGN_HEALTH_URL"; then
    # The runtime speech service was stopped above and the design
    # service failed to come up: without this rollback the user is
    # left with no speech at all while the banner claims otherwise.
    # Best-effort: restart the runtime TTS, then still fail the swap.
    # shellcheck disable=SC2086
    nohup "$SCRIPT_DIR/run-tts.sh" $DEVICE_ARGS > "$TTS_LOG" 2>&1 &
    echo "voice design service did not become healthy; check $DESIGN_LOG" >&2
    exit 1
  fi
  stage done
  echo "voice design resident"
  exit 0
fi

if healthy "$TTS_HEALTH_URL"; then
  pkill -f 'qwen_voice_design_servic[e]' 2>/dev/null || true
  stage done
  echo "runtime speech already resident"
  exit 0
fi
stage stopping_design
pkill -f 'qwen_voice_design_servic[e]' 2>/dev/null || true
sleep 3
stage starting_runtime
# shellcheck disable=SC2086
nohup "$SCRIPT_DIR/run-tts.sh" $DEVICE_ARGS > "$TTS_LOG" 2>&1 &
stage waiting_ready
if ! wait_healthy "$TTS_HEALTH_URL"; then
  echo "runtime speech service did not become healthy; check $TTS_LOG" >&2
  exit 1
fi
stage done
echo "runtime speech resident"
