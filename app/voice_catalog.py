from dataclasses import dataclass
from typing import (
    Protocol,
    runtime_checkable,
)
import unicodedata


def _clean_required_text(
    value,
    label,
):
    if not isinstance(
        value,
        str,
    ):
        raise TypeError(
            f"{label} must be a string"
        )

    cleaned = " ".join(
        unicodedata.normalize(
            "NFKC",
            value,
        ).split()
    )

    if not cleaned:
        raise ValueError(
            f"{label} is required"
        )

    return cleaned


@dataclass(frozen=True)
class AvailableVoice:
    """
    One concrete voice exposed by a speech-provider catalog.

    provider_id and voice_id are internal identifiers. display_name is
    the human-facing label suitable for creator UI presentation.
    """

    provider_id: str
    voice_id: str
    display_name: str

    def __post_init__(
        self,
    ):
        object.__setattr__(
            self,
            "provider_id",
            _clean_required_text(
                self.provider_id,
                "provider_id",
            ),
        )

        object.__setattr__(
            self,
            "voice_id",
            _clean_required_text(
                self.voice_id,
                "voice_id",
            ),
        )

        object.__setattr__(
            self,
            "display_name",
            _clean_required_text(
                self.display_name,
                "display_name",
            ),
        )


class VoiceCatalogUnavailable(
    RuntimeError
):
    pass


@runtime_checkable
class VoiceCatalog(
    Protocol,
):
    """
    Bootstrap-safe discovery contract for installed speech voices.

    Implementations may know a concrete speech provider. Consumers do not.
    """

    def list_voices(
        self,
    ) -> tuple[
        AvailableVoice,
        ...,
    ]:
        ...
