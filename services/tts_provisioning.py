"""Voice provisioning request parsing for the Qwen TTS service."""

import base64
import binascii
import hashlib
import json

from tts_constants import (
    PROVISIONING_REQUEST_FIELDS,
    SUPPORTED_PROVISIONING_MEDIA_TYPES,
)
from tts_errors import (
    QwenServiceRequestError,
)
from tts_validation import (
    _json_object,
    _operation_id,
    _required_text,
)


def _provisioning_media_type(
    value,
):
    value = (
        _required_text(
            value,
            field_name="media_type",
        )
        .casefold()
    )

    if (
        value
        not in SUPPORTED_PROVISIONING_MEDIA_TYPES
    ):
        raise QwenServiceRequestError(
            "media_type must be WAV audio"
        )

    return "audio/wav"


def _provisioning_audio(
    value,
):
    if not isinstance(
        value,
        (
            bytes,
            bytearray,
        ),
    ):
        raise QwenServiceRequestError(
            "provisioning audio must be bytes"
        )

    value = bytes(
        value
    )

    if (
        len(value) < 12
        or value[:4] != b"RIFF"
        or value[8:12] != b"WAVE"
    ):
        raise QwenServiceRequestError(
            "provisioning audio must be WAV"
        )

    return value


def _provisioned_voice_id(
    operation_id,
):
    operation_id = _operation_id(
        operation_id
    )

    digest = hashlib.sha256(
        operation_id.encode(
            "utf-8"
        )
    ).hexdigest()

    return (
        "op-"
        + digest[:40]
    )


def _provisioning_source_digest(
    *,
    audio,
    reference_text,
    language,
):
    descriptor = json.dumps(
        {
            "reference_text": (
                reference_text
            ),
            "language": language,
            "media_type": "audio/wav",
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(
            ",",
            ":",
        ),
    ).encode(
        "utf-8"
    )

    digest = hashlib.sha256()
    digest.update(
        descriptor
    )
    digest.update(
        b"\0"
    )
    digest.update(
        audio
    )

    return digest.hexdigest()


def parse_provisioning_request(
    payload,
):
    payload = _json_object(
        payload,
        field_name="request",
    )

    unknown = (
        set(payload)
        - PROVISIONING_REQUEST_FIELDS
    )

    missing = (
        PROVISIONING_REQUEST_FIELDS
        - set(payload)
    )

    if unknown:
        raise QwenServiceRequestError(
            "Unsupported provisioning "
            "request field: "
            + ", ".join(
                sorted(
                    unknown
                )
            )
        )

    if missing:
        raise QwenServiceRequestError(
            "Provisioning request is missing: "
            + ", ".join(
                sorted(
                    missing
                )
            )
        )

    operation_id = _operation_id(
        payload[
            "operation_id"
        ]
    )

    encoded_audio = _required_text(
        payload[
            "audio_base64"
        ],
        field_name="audio_base64",
    )

    try:
        audio = base64.b64decode(
            encoded_audio,
            validate=True,
        )
    except (
        binascii.Error,
        ValueError,
    ) as exc:
        raise QwenServiceRequestError(
            "audio_base64 must contain "
            "valid base64 data"
        ) from exc

    audio = _provisioning_audio(
        audio
    )

    reference_text = _required_text(
        payload[
            "reference_text"
        ],
        field_name="reference_text",
    )

    language = _required_text(
        payload[
            "language"
        ],
        field_name="language",
    )

    media_type = (
        _provisioning_media_type(
            payload[
                "media_type"
            ]
        )
    )

    return {
        "operation_id": operation_id,
        "audio": audio,
        "reference_text": (
            reference_text
        ),
        "language": language,
        "media_type": media_type,
    }
