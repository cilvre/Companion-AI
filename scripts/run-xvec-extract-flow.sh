#!/usr/bin/env bash
# Creator-time xvec extraction flow for one provisioned voice asset.
#
# Invoked by the delivery provisioner (config.provisioning.extraction_command)
# as: run-xvec-extract-flow.sh --voice-id <id>
#
# The 1.7B Base speaker encoder cannot co-reside with the CustomVoice
# runtime service on an 8 GB card, so this script owns the choreography:
# stop service -> extract -> restart -> wait for health. Idempotent: an
# existing xvec.npy exits 0 without touching the service. Extraction
# failure still restarts the service before exiting non-zero.
set -euo pipefail

QWEN_TTS_DIR="${QWEN_TTS_DIR:-$HOME/companion-workspace/qwen-tts}"
VOICE_ROOT="${QWEN_VOICE_ROOT:-$HOME/.local/share/companion-ai/speech/qwen/voices}"
HEALTH_URL="${QWEN_TTS_HEALTH_URL:-http://127.0.0.1:9000/health}"
TTS_LOG="${QWEN_TTS_LOG:-/tmp/tts_service.out}"

VOICE_ID=""
while [ $# -gt 0 ]; do
  case "$1" in
    --voice-id) VOICE_ID="$2"; shift 2 ;;
    *) echo "unknown argument: $1" >&2; exit 2 ;;
  esac
done
[ -n "$VOICE_ID" ] || { echo "--voice-id is required" >&2; exit 2; }

XVEC="$VOICE_ROOT/$VOICE_ID/xvec.npy"
if [ -f "$XVEC" ]; then
  echo "xvec already present: $XVEC"
  exit 0
fi

restart_service() {
  nohup "$QWEN_TTS_DIR/run-tts.sh" > "$TTS_LOG" 2>&1 &
  for _ in $(seq 1 60); do
    sleep 5
    curl -fsS "$HEALTH_URL" >/dev/null 2>&1 && { echo "service healthy"; return 0; }
  done
  echo "service did not become healthy after restart; check $TTS_LOG" >&2
  return 1
}

# Stop the runtime service (bracket pattern avoids self-match).
pkill -f 'qwen_tts_servic[e]' 2>/dev/null || true
sleep 3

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
echo "xvec extraction flow complete for $VOICE_ID"
