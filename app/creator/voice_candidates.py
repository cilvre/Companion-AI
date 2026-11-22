from dataclasses import dataclass
from typing import (
    Protocol,
    runtime_checkable,
)
import unicodedata

from app.creator.voice_identity import (
    CreatorVoiceCandidate,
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

    value = unicodedata.normalize(
        "NFKC",
        value,
    ).strip()

    if not value:
        raise ValueError(
            f"{field_name} is required"
        )

    return value


@dataclass(frozen=True)
class CreatorVoiceCandidateListing:
    """
    Browser-safe presentation of one temporary creator voice candidate.

    The candidate owns provider identity and provenance. label is temporary
    presentation metadata only; it is not part of canonical voice identity.

    This record deliberately contains no canonical voice_id, filesystem path,
    model name, audio bytes, or delivery profile.
    """

    candidate: CreatorVoiceCandidate
    label: str
    saved_at: float = 0.0
    keep: bool = False
    description: str = ""

    def __post_init__(
        self,
    ):
        if not isinstance(
            self.candidate,
            CreatorVoiceCandidate,
        ):
            raise TypeError(
                "candidate must be a "
                "CreatorVoiceCandidate"
            )

        object.__setattr__(
            self,
            "saved_at",
            float(self.saved_at),
        )

        object.__setattr__(
            self,
            "keep",
            bool(self.keep),
        )

        object.__setattr__(
            self,
            "label",
            _required_text(
                self.label,
                field_name="label",
            ),
        )

        object.__setattr__(
            self,
            "description",
            (
                self.description
                if isinstance(self.description, str)
                else ""
            ).strip(),
        )


class CreatorVoiceCandidateSourceUnavailable(
    RuntimeError
):
    """
    Temporary creator voice candidates cannot currently be listed.
    """


@runtime_checkable
class CreatorVoiceCandidateSource(
    Protocol,
):
    """
    Provider-neutral source of temporary candidates already produced for
    Voice Setup.

    This boundary does not generate, accept, materialize, or provision voices.
    Provider-specific VoiceDesign or clone operations may populate a temporary
    candidate set behind this source. The creator then lists and auditions that
    set without turning any candidate into companion canon.

    Canonical voice acceptance remains a separate explicit transition.
    """

    def list_candidates(
        self,
    ) -> tuple[
        CreatorVoiceCandidateListing,
        ...,
    ]:
        ...
