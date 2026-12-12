import json
import os

from app.companion import load_active_companion
from app.paths import runtime_data_dir


ACTIVE_COMPANION = load_active_companion()

COMPANION_ID = ACTIVE_COMPANION.id
COMPANION_DISPLAY_NAME = ACTIVE_COMPANION.display_name


# ============================================================
# LM Studio
# ============================================================

LM_STUDIO_URL = os.environ.get(
    "COMPANION_CHAT_MODEL_URL",
    "http://127.0.0.1:1234/v1/chat/completions",
)

LM_MODEL = os.environ.get(
    "COMPANION_CHAT_MODEL",
    "hermes-3-llama-3.1-8b",
)

# Which chat provider the URL/model above belong to: "lmstudio"
# (default) or "llamacpp". Selects the loaded-model guard catalog and the
# provider-specific way to disable reasoning/thinking on a chat turn.
CHAT_PROVIDER_ID = (
    os.environ.get(
        "COMPANION_CHAT_PROVIDER",
        "lmstudio",
    )
    .strip()
    .lower()
)


# ============================================================
# AllTalk TTS
# ============================================================

TTS_URL = "http://127.0.0.1:7851/api/tts-generate"
VOICE = ACTIVE_COMPANION.voice_name


# ============================================================
# Microphone input
# ============================================================

MIC_FILE = runtime_data_dir() / "mic_input.wav"

CAPTURE_RATE = 48000
CHANNELS = 1
MIC_DEVICE = 0
CAPTURE_BLOCK = 1536


# ============================================================
# Whisper
# ============================================================

WHISPER_MODEL = "small"


# ============================================================
# Voice activity detection
# ============================================================

VAD_RATE = 16000
VAD_CHUNK = 512
VAD_THRESHOLD = 0.5

# Wait this long after speech stops before ending recording.
MIN_SILENCE_MS = 700

# VAD padding.
SPEECH_PAD_MS = 100

# Keep this much microphone audio before speech is detected.
PRE_ROLL_SECONDS = 0.5

# Safety limit for a single utterance.
MAX_RECORD_SECONDS = 30


# ============================================================
# Conversation
# ============================================================

MAX_HISTORY_MESSAGES = 6

# Default upper bound on durable exchanges the web path feeds to the
# model as recent history. The token budget alone lets a large-context
# model keep the entire stored history in scope indefinitely, which
# keeps stale cross-model sentences imitable forever. This bounds the
# sliding window independently of the loaded model's context window.
# Runtime value comes from application settings
# (context_max_history_exchanges); this constant is the default and
# fallback. The right size is model-dependent (context window and
# long-context quality), so per-model recommendations are a bakeoff
# deliverable.
WEB_CONTEXT_MAX_HISTORY_EXCHANGES = 12


# ============================================================
# Persistent memory
# ============================================================

MEMORY_DB = ACTIVE_COMPANION.memory_db_path


# ============================================================
# LLM context budgeting
# ============================================================

# Maximum tokens requested for a normal companion response.
# Restored to 600 on 2026-11-08: a trial 300 cap proved the verbose
# reference chat model just runs into the hard stop and loses its last
# sentence. Reply length is steered by the RESPONSE LENGTH section of
# the companion prompt instead; the llm.py trim remains as the
# safeguard for genuine overruns.
LLM_MAX_RESPONSE_TOKENS = 600

# Extra room kept unused so prompt growth cannot run directly
# into the model's context boundary.
LLM_CONTEXT_SAFETY_TOKENS = 500

# Per-section character budgets for memory injection into the system
# prompt. Memory tables grow every day of chatting; without a bound the
# injected memory silently crowds conversation history out of the
# context window (and eventually trips ContextBudgetError). These caps
# bound the PROMPT ONLY: rows beyond budget are never deleted, they
# simply stop being injected (oldest drop out first, newest stay).
# Sized so today's live data fits with headroom; growth is capped.
MEMORY_INJECT_USER_CHARS = 1500
MEMORY_INJECT_COMPANION_CHARS = 4000
MEMORY_INJECT_HISTORICAL_CHARS = 1000
MEMORY_INJECT_SHARED_HISTORY_CHARS = 800
MEMORY_INJECT_SHARED_RETRIEVED_CHARS = 2000

# Optional OpenAI-compatible embedding endpoint for semantic recall
# (e.g. http://127.0.0.1:10004). Empty disables semantic scoring and
# retrieval stays lexical-only. Operator-managed like every provider.
MEMORY_EMBED_URL = os.environ.get("COMPANION_MEMORY_EMBED_URL", "")
MEMORY_INJECT_SHARED_CONTEXT_CHARS = 1000


# ============================================================
# LLM sampling parameters
# ============================================================

# Chat sampling is sent explicitly on every request so companion
# output never depends on the chat provider's hidden per-model
# defaults (samplers, penalties, DRY chains). Defaults are
# deliberately neutral; temperature is the only value the
# companion previously sent.

def _env_float(name, default):
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return default
    try:
        return float(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be a number, got {raw!r}") from exc


def _env_int(name, default):
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer, got {raw!r}") from exc


def _env_json_object(name):
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return {}
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(
            f"{name} must be a JSON object, got {raw!r}"
        ) from exc
    if not isinstance(parsed, dict):
        raise ValueError(f"{name} must be a JSON object, got {raw!r}")
    return parsed


LLM_TEMPERATURE = _env_float("COMPANION_LLM_TEMPERATURE", 0.7)
LLM_TOP_P = _env_float("COMPANION_LLM_TOP_P", 1.0)
LLM_TOP_K = _env_int("COMPANION_LLM_TOP_K", 40)
LLM_MIN_P = _env_float("COMPANION_LLM_MIN_P", 0.05)
LLM_REPEAT_PENALTY = _env_float("COMPANION_LLM_REPEAT_PENALTY", 1.0)

# Optional fixed seed for reproducible companion output during
# emotion/presentation testing. Unset means provider default
# (nondeterministic sampling).
LLM_SEED = _env_int("COMPANION_LLM_SEED", None)

# Escape hatch for provider-specific sampler fields the companion
# does not model directly, e.g. {"dry_multiplier": 0} to disable
# LM Studio's DRY sampler. Merged last, so it can override the
# explicit values above.
LLM_EXTRA_SAMPLING = _env_json_object("COMPANION_LLM_EXTRA_SAMPLING")
