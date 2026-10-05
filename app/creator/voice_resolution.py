from dataclasses import dataclass
from enum import Enum

from app.creator.voice_identity import (
    CanonicalVoiceIdentity,
)


class CreatorVoiceSetupDisposition(
    str,
    Enum,
):
    """
    Explicit Voice Setup outcomes that do not accept a canonical voice.

    DEFERRED means the user intentionally chose to postpone voice setup and
    may return to it later.

    NO_VOICE means the user affirmatively chose for the companion to have no
    speech voice.

    Neither value is equivalent to unresolved Voice Setup.
    """

    DEFERRED = "deferred"
    NO_VOICE = "no_voice"


@dataclass(frozen=True)
class CreatorVoiceSetupResolution:
    """
    Durable semantic outcome of Voice Setup.

    Exactly one of canonical_voice or disposition may be set. When both are
    None, Voice Setup is unresolved.

    This contract deliberately contains no temporary workspace, provider
    runtime asset, provisioning state, delivery identity, candidate object,
    upload state, transcript, or browser navigation state.
    """

    canonical_voice: (
        CanonicalVoiceIdentity
        | None
    ) = None

    disposition: (
        CreatorVoiceSetupDisposition
        | None
    ) = None

    def __post_init__(
        self,
    ):
        canonical_voice = (
            self.canonical_voice
        )

        if (
            canonical_voice is not None
            and not isinstance(
                canonical_voice,
                CanonicalVoiceIdentity,
            )
        ):
            raise TypeError(
                "canonical_voice must be a "
                "CanonicalVoiceIdentity or None"
            )

        disposition = (
            self.disposition
        )

        if disposition is not None:
            try:
                disposition = (
                    CreatorVoiceSetupDisposition(
                        disposition
                    )
                )
            except (
                TypeError,
                ValueError,
            ) as exc:
                raise ValueError(
                    "disposition must be deferred, "
                    "no_voice, or None"
                ) from exc

        if (
            canonical_voice is not None
            and disposition is not None
        ):
            raise ValueError(
                "Voice Setup cannot have both "
                "a canonical voice and a disposition"
            )

        object.__setattr__(
            self,
            "disposition",
            disposition,
        )

    @property
    def resolved(
        self,
    ):
        return (
            self.canonical_voice
            is not None
            or self.disposition
            is not None
        )

    @property
    def has_voice(
        self,
    ):
        return (
            self.canonical_voice
            is not None
        )

    @classmethod
    def accepted(
        cls,
        canonical_voice,
    ):
        return cls(
            canonical_voice=(
                canonical_voice
            ),
        )

    @classmethod
    def deferred(
        cls,
    ):
        return cls(
            disposition=(
                CreatorVoiceSetupDisposition
                .DEFERRED
            ),
        )

    @classmethod
    def no_voice(
        cls,
    ):
        return cls(
            disposition=(
                CreatorVoiceSetupDisposition
                .NO_VOICE
            ),
        )
