"""Shared constants for the Qwen TTS sidecar service."""

import json
import re


VOICE_ASSET_SCHEMA_VERSION = 1


PROVISIONING_RECEIPT_SCHEMA_VERSION = 1


PROVISIONING_RECEIPT_FILENAME = (
    "provisioning.json"
)


PROVISIONING_REQUEST_FIELDS = frozenset(
    {
        "operation_id",
        "audio_base64",
        "reference_text",
        "language",
        "media_type",
    }
)


SUPPORTED_PROVISIONING_MEDIA_TYPES = (
    frozenset(
        {
            "audio/wav",
            "audio/x-wav",
        }
    )
)


DEFAULT_MODEL_ID = (
    "Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice"
)


DEFAULT_ATTENTION = "sdpa"


DEFAULT_DEVICE = "auto"


DEFAULT_DTYPE = "auto"


SUPPORTED_DTYPES = frozenset(
    {
        "auto",
        "bfloat16",
        "bf16",
        "float16",
        "fp16",
        "float32",
        "fp32",
    }
)


VOICE_ID_PATTERN = re.compile(
    r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$"
)


REQUEST_FIELDS = frozenset(
    {
        "text",
        "companion_id",
        "voice_id",
        "runtime",
    }
)


OPTIONAL_REQUEST_FIELDS = frozenset(
    {
        "emotion",
    }
)


# Service-owned emotion -> instruct map. The companion sends the
# canonical label from its closed vocabulary; the natural-language
# delivery instruction is Qwen-specific and lives here. Labels absent
# from this map (neutral, thoughtful) synthesize plain: the 2026-11-04
# reference-length audition showed instruct competes with a strongly
# characterized voice and only earns its cost when the label implies
# an actual delivery shift.
EMOTION_INSTRUCT_MAP = {
    # Tempo policy (measured on the Dell, medians of repeated runs):
    # unguided delivery lands ~146 wpm, which listeners read as slow.
    # Fast band targets ~168 wpm; sad/concerned target ~155 wpm.
    # Empirical findings from six tuning rounds:
    # - The pace clause must be front-loaded; trailing pace wording
    #   loses to tone words ("gently" dragged warm to 134 wpm).
    # - Soft/slow tone words ("gently", "softly", "low", "quietly")
    #   drag tempo below any pace clause; keep them out of the fast
    #   band.
    # - The word "slower" overshoots (slow band fell to ~133 wpm);
    #   anchoring to a softened "brisk" instead lands ~152-155.
    # - Per-run variance is large (+/-20 wpm); judge by medians of
    #   >=3 runs, silence-trimmed.
    "warm": (
        "Speak at a noticeably brisk pace, warm"
        " and caring, close and present."
    ),
    "affectionate": (
        "Speak at a brisk, lively pace,"
        " affectionate and fond, warm and close."
    ),
    "concerned": (
        "Speak in a caring, thoughtful tone at a"
        " brisk pace, softened and steady - not"
        " rushed, not slow."
    ),
    "sad": (
        "Speak tenderly with gentle sadness at a"
        " steady, softly brisk pace - moving"
        " naturally, not drawn out."
    ),
    "playful": (
        "Speak at a brisk, lively pace, playfully"
        " and brightly, with a smile in your voice."
    ),
    "excited": (
        "Speak at a brisk, lively pace, with bright"
        " energy and excitement."
    ),
    "teasing": (
        "Speak at a quick, brisk, bouncy pace,"
        " teasing and amused, with a playful lilt."
    ),
    "laughing": (
        "Begin with a short, genuine laugh, then"
        " speak at a brisk, lively pace, warmly and"
        " amused."
    ),
    "brisk": (
        "Speak at a brisk, lively pace, a little"
        " quicker than your usual relaxed tempo."
    ),
}


# Delivery used when a turn carries no mapped emotion. The
# unguided tempo measured ~146 wpm, which listeners read as slow;
# the brisk instruct lands ~170 wpm while staying natural.
DEFAULT_DELIVERY_EMOTION = "brisk"


RUNTIME_FIELDS = frozenset(
    {
        "model",
        "attention",
        "generation",
    }
)


FORBIDDEN_GENERATION_FIELDS = frozenset(
    {
        "text",
        "language",
        "ref_audio",
        "ref_text",
        "x_vector_only_mode",
        "voice_clone_prompt",
        "non_streaming_mode",
    }
)
