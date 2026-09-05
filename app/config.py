import os


# ============================================================
# LM Studio
# ============================================================

LM_STUDIO_URL = "http://127.0.0.1:1234/v1/chat/completions"
LM_MODEL = "hermes-3-llama-3.1-8b"


# ============================================================
# AllTalk TTS
# ============================================================

TTS_URL = "http://127.0.0.1:7851/api/tts-generate"
VOICE = "Ava.wav"


# ============================================================
# Microphone input
# ============================================================

MIC_FILE = os.path.expanduser(
    "~/ava-companion/mic_input.wav"
)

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

MEMORY_DB = os.path.expanduser(
    "~/ava-companion/ava_memory.db"
)
