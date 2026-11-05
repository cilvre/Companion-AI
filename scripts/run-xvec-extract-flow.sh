#!/usr/bin/env bash
# Creator-time xvec extraction flow for one provisioned voice asset.
#
# Invoked by the delivery provisioner (config.provisioning.extraction_command)
# as: run-xvec-extract-flow.sh --voice-id <id> [--status-file PATH]
#
# The 1.7B Base speaker encoder cannot co-reside with the CustomVoice
# runtime service on an 8 GB card, so this script owns the choreography:
# stop service -> extract -> restart -> wait for health. Idempotent: an
# existing xvec.npy exits 0 without touching the service. Extraction
# failure still restarts the service before exiting non-zero.
#
# When --status-file is given, progress stages are written there as JSON
# lines ({"stage": "...", "at": <epoch>}) for the Creator flow to surface.
set -euo pipefail

QWEN_TTS_DIR="${QWEN_TTS_DIR:-$HOME/companion-workspace/qwen-tts}"
VOICE_ROOT="${QWEN_VOICE_ROOT:-$HOME/.local/share/companion-ai/speech/qwen/voices}"
HEALTH_URL="${QWEN_TTS_HEALTH_URL:-http://127.0.0.1:9000/health}"
TTS_LOG="${QWEN_TTS_LOG:-/tmp/tts_service.out}"

VOICE_ID=""
STATUS_FILE=""
while [ $# -gt 0 ]; do
  case "$1" in
    --voice-id) VOICE_ID="$2"; shift 2 ;;
    --status-file) STATUS_FILE="$2"; shift 2 ;;
    *) echo "unknown argument: $1" >&2; exit 2 ;;
  esac
done
[ -n "$VOICE_ID" ] || { echo "--voice-id is required" >&2; exit 2; }

stage() {
  [ -n "$STATUS_FILE" ] || return 0
  printf '{"stage": "%s", "at": %s}\n' "$1" "$(date +%s)" >> "$STATUS_FILE"
}

XVEC="$VOICE_ROOT/$VOICE_ID/xvec.npy"
if [ -f "$XVEC" ]; then
  stage done
  echo "xvec already present: $XVEC"
  exit 0
fi

restart_service() {
  stage restarting_speech
  nohup "$QWEN_TTS_DIR/run-tts.sh" > "$TTS_LOG" 2>&1 &
  stage waiting_ready
  for _ in $(seq 1 60); do
    sleep 5
    curl -fsS "$HEALTH_URL" >/dev/null 2>&1 && { echo "service healthy"; return 0; }
  done
  echo "service did not become healthy after restart; check $TTS_LOG" >&2
  return 1
}

# Stop the runtime service (bracket pattern avoids self-match).
stage stopping_speech
pkill -f 'qwen_tts_servic[e]' 2>/dev/null || true
sleep 3

stage extracting
set +e
"$QWEN_TTS_DIR/run-xvec-extract.sh" --voice-id "$VOICE_ID" --voice-root "$VOICE_ROOT"
EXTRACT_RC=$?
set -e

if [ "$EXTRACT_RC" -ne 0 ]; then
  echo "extraction failed (rc $EXTRACT_RC); restarting service" >&2
  restart_service || true
  exit "$EXTRACT_RC"
fi

restart_service
stage done
echo "xvec extraction flow complete for $VOICE_ID"
