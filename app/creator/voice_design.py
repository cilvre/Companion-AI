from dataclasses import dataclass
from typing import (
    Protocol,
    runtime_checkable,
)
import unicodedata

from app.creator.voice_candidates import (
    CreatorVoiceCandidateListing,
)
from app.creator.voice_identity import (
    CreatorVoiceCandidateKind,
)


DEFAULT_CREATOR_VOICE_DESIGN_TEXT = (
    "Hello. This is a short voice preview."
)

MAX_CREATOR_VOICE_DESIGN_DESCRIPTION_CHARS = 500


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
class CreatorVoiceDesignRequest:
    """
    Provider-neutral request to generate temporary designed voice candidates.

    description is the user's desired vocal character. preview_text is
    Companion AI-owned speech used to produce the temporary design sample;
    callers should not expose it as an unrestricted browser speech API.

    language describes the language the preview should speak.

    This request contains no provider id, model name, filesystem path,
    canonical voice id, provisioning state, or runtime delivery profile.
    """

    description: str
    preview_text: str
    language: str

    def __post_init__(
        self,
    ):
        description = _required_text(
            self.description,
            field_name="description",
        )

        if (
            len(description)
            > MAX_CREATOR_VOICE_DESIGN_DESCRIPTION_CHARS
        ):
            raise ValueError(
                "description must not exceed "
                f"{MAX_CREATOR_VOICE_DESIGN_DESCRIPTION_CHARS} "
                "characters"
            )

        object.__setattr__(
            self,
            "description",
            description,
        )

        object.__setattr__(
            self,
            "preview_text",
            _required_text(
                self.preview_text,
                field_name="preview_text",
            ),
        )

        object.__setattr__(
            self,
            "language",
            _required_text(
                self.language,
                field_name="language",
            ),
        )


@dataclass(frozen=True)
class CreatorVoiceDesignResult:
    """
    Temporary voice candidates produced from one Voice Design request.

    Every returned candidate must have DESIGNED provenance. Generation alone
    never makes a candidate canonical and never provisions runtime delivery.
    """

    candidates: tuple[
        CreatorVoiceCandidateListing,
        ...,
    ]
    failed_variants: int = 0

    def __post_init__(
        self,
    ):
        if (
            isinstance(self.failed_variants, bool)
            or not isinstance(self.failed_variants, int)
            or self.failed_variants < 0
        ):
            raise ValueError(
                "failed_variants must be a "
                "non-negative integer"
            )

        object.__setattr__(
            self,
            "failed_variants",
            int(self.failed_variants),
        )

        try:
            candidates = tuple(
                self.candidates
            )
        except TypeError as exc:
            raise TypeError(
                "candidates must be iterable"
            ) from exc

        if not candidates:
            raise ValueError(
                "voice design must produce "
                "at least one candidate"
            )

        seen = set()

        for listing in candidates:
            if not isinstance(
                listing,
                CreatorVoiceCandidateListing,
            ):
                raise TypeError(
                    "candidates must contain "
                    "CreatorVoiceCandidateListing "
                    "values"
                )

            candidate = (
                listing.candidate
            )

            if (
                candidate.kind
                is not
                CreatorVoiceCandidateKind.DESIGNED
            ):
                raise ValueError(
                    "voice design may return only "
                    "designed candidates"
                )

            key = (
                candidate.provider_id,
                candidate.candidate_id,
                candidate.kind.value,
            )

            if key in seen:
                raise ValueError(
                    "voice design returned "
                    "duplicate candidates"
                )

            seen.add(
                key
            )

        object.__setattr__(
            self,
            "candidates",
            candidates,
        )


class CreatorVoiceDesignUnavailable(
    RuntimeError
):
    """
    Temporary Voice Design candidate generation is currently unavailable.
    """


@runtime_checkable
class CreatorVoiceDesignGenerator(
    Protocol,
):
    """
    Provider-neutral capability that turns a vocal description into temporary
    DESIGNED creator voice candidates.

    Implementations may use provider-specific VoiceDesign models, temporary
    candidate stores, and transport internally.

    This capability does not accept a candidate as canon, provision runtime
    delivery assets, or mutate companion state.

    Implementations may additionally accept an optional ``progress_callback``
    keyword on ``generate_candidates`` (called as
    ``progress_callback(variant_number, variant_total)`` before each variant
    attempt). Callers must treat that keyword as an optional capability.
    """

    def generate_candidates(
        self,
        request: CreatorVoiceDesignRequest,
    ) -> CreatorVoiceDesignResult:
        ...
