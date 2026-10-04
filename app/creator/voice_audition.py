from dataclasses import dataclass
from typing import (
    Protocol,
    runtime_checkable,
)

from app.voice_catalog import (
    AvailableVoice,
)


DEFAULT_CREATOR_VOICE_AUDITION_TEXT = (
    "Hello. This is a short voice preview."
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
        raise TypeError(
            f"{field_name} must be a string"
        )

    value = value.strip()

    if not value:
        raise ValueError(
            f"{field_name} is required"
        )

    return value


@dataclass(frozen=True)
class CreatorVoiceAuditionRequest:
    """
    Read-only request to audition one provider-discovered voice candidate.

    AvailableVoice carries provider-owned identity behind the creator's opaque
    browser choice id. The text is supplied by Companion AI rather than by
    the browser so audition does not become a general-purpose speech API.

    This request does not imply voice acceptance, canonical persistence,
    provisioning, or companion creation.
    """

    voice: AvailableVoice
    text: str

    def __post_init__(
        self,
    ):
        if not isinstance(
            self.voice,
            AvailableVoice,
        ):
            raise TypeError(
                "voice must be an AvailableVoice"
            )

        object.__setattr__(
            self,
            "text",
            _required_text(
                self.text,
                field_name="text",
            ),
        )


@dataclass(frozen=True)
class CreatorVoiceAuditionResult:
    """
    In-memory audio returned by one creator-time audition.

    The generic boundary deliberately exposes audio bytes rather than a
    provider-local filesystem path. Providers may produce WAV, MPEG, OGG,
    or another browser-playable audio media type.
    """

    audio: bytes
    media_type: str

    def __post_init__(
        self,
    ):
        audio = self.audio

        if not isinstance(
            audio,
            (
                bytes,
                bytearray,
            ),
        ):
            raise TypeError(
                "audio must be bytes"
            )

        audio = bytes(
            audio
        )

        if not audio:
            raise ValueError(
                "audio must not be empty"
            )

        media_type = (
            _required_text(
                self.media_type,
                field_name="media_type",
            )
            .lower()
        )

        if not media_type.startswith(
            "audio/"
        ):
            raise ValueError(
                "media_type must be an audio media type"
            )

        object.__setattr__(
            self,
            "audio",
            audio,
        )

        object.__setattr__(
            self,
            "media_type",
            media_type,
        )


class CreatorVoiceAuditionUnavailable(
    RuntimeError
):
    """
    A configured creator voice candidate could not currently be auditioned.
    """


@runtime_checkable
class CreatorVoiceAuditioner(
    Protocol,
):
    """
    Operational provider-neutral creator voice audition capability.

    Discovery remains owned by VoiceCatalog. This contract receives an
    already-resolved AvailableVoice and performs temporary preview work only.

    Implementations must not persist creator acceptance, canonical voice
    identity, delivery provisioning state, or companion state.
    """

    def audition(
        self,
        request: CreatorVoiceAuditionRequest,
    ) -> CreatorVoiceAuditionResult:
        ...
