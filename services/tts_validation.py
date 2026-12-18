"""Request-field validation helpers for the Qwen TTS service."""

from copy import deepcopy

from tts_constants import (
    VOICE_ID_PATTERN,
)
from tts_errors import (
    QwenServiceRequestError,
)


def _required_text(
    value,
    *,
    field_name,
):
    if not isinstance(
        value,
        str,
    ):
        raise QwenServiceRequestError(
            f"{field_name} must be a string"
        )

    value = value.strip()

    if not value:
        raise QwenServiceRequestError(
            f"{field_name} is required"
        )

    return value


def _voice_id(
    value,
):
    value = _required_text(
        value,
        field_name="voice_id",
    )

    if not VOICE_ID_PATTERN.fullmatch(
        value
    ):
        raise QwenServiceRequestError(
            "voice_id must contain only letters, "
            "numbers, dot, underscore, or hyphen "
            "and must begin with a letter or number"
        )

    if value in {
        ".",
        "..",
    }:
        raise QwenServiceRequestError(
            "voice_id is invalid"
        )

    return value


def _json_object(
    value,
    *,
    field_name,
):
    if not isinstance(
        value,
        dict,
    ):
        raise QwenServiceRequestError(
            f"{field_name} must be an object"
        )

    return deepcopy(
        value
    )


def _operation_id(
    value,
):
    return _required_text(
        value,
        field_name="operation_id",
    )
