"""Synthesis request parsing for the Qwen TTS service."""


from tts_constants import (
    FORBIDDEN_GENERATION_FIELDS,
    OPTIONAL_REQUEST_FIELDS,
    REQUEST_FIELDS,
    RUNTIME_FIELDS,
)
from tts_errors import (
    QwenServiceRequestError,
)
from tts_validation import (
    _json_object,
    _required_text,
    _voice_id,
)


def parse_runtime_request(
    payload,
):
    payload = _json_object(
        payload,
        field_name="request",
    )

    unknown = (
        set(payload)
        - REQUEST_FIELDS
        - OPTIONAL_REQUEST_FIELDS
    )

    missing = (
        REQUEST_FIELDS
        - set(payload)
    )

    if unknown:
        raise QwenServiceRequestError(
            "Unsupported synthesis request field: "
            + ", ".join(
                sorted(
                    unknown
                )
            )
        )

    if missing:
        raise QwenServiceRequestError(
            "Synthesis request is missing: "
            + ", ".join(
                sorted(
                    missing
                )
            )
        )

    text = _required_text(
        payload["text"],
        field_name="text",
    )

    companion_id = _required_text(
        payload["companion_id"],
        field_name="companion_id",
    )

    voice_id = _voice_id(
        payload["voice_id"]
    )

    emotion = payload.get(
        "emotion"
    )

    if emotion is not None:
        emotion = _required_text(
            emotion,
            field_name="emotion",
        )

    runtime = _json_object(
        payload["runtime"],
        field_name="runtime",
    )

    unknown_runtime = (
        set(runtime)
        - RUNTIME_FIELDS
    )

    if unknown_runtime:
        raise QwenServiceRequestError(
            "Unsupported runtime field: "
            + ", ".join(
                sorted(
                    unknown_runtime
                )
            )
        )

    model = _required_text(
        runtime.get(
            "model"
        ),
        field_name="runtime.model",
    )

    attention = runtime.get(
        "attention"
    )

    if attention is not None:
        attention = _required_text(
            attention,
            field_name=(
                "runtime.attention"
            ),
        )

    generation = runtime.get(
        "generation",
        {},
    )

    generation = _json_object(
        generation,
        field_name=(
            "runtime.generation"
        ),
    )

    forbidden = (
        set(generation)
        & FORBIDDEN_GENERATION_FIELDS
    )

    if forbidden:
        raise QwenServiceRequestError(
            "runtime.generation may not "
            "override service-owned field: "
            + ", ".join(
                sorted(
                    forbidden
                )
            )
        )

    return {
        "text": text,
        "companion_id": (
            companion_id
        ),
        "voice_id": voice_id,
        "emotion": emotion,
        "runtime": {
            "model": model,
            "attention": attention,
            "generation": generation,
        },
    }
