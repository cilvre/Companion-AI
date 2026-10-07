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


# ============================================================
# Persistent memory
# ============================================================

MEMORY_DB = ACTIVE_COMPANION.memory_db_path


# ============================================================
# LLM context budgeting
# ============================================================

# Maximum tokens requested for a normal companion response.
LLM_MAX_RESPONSE_TOKENS = 600

# Extra room kept unused so prompt growth cannot run directly
# into the model's context boundary.
LLM_CONTEXT_SAFETY_TOKENS = 500
