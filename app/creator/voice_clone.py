from dataclasses import dataclass
import math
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


MIN_CREATOR_CLONE_SAMPLE_SECONDS = 6.0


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


def _optional_text(
    value,
    *,
    field_name,
):
    if value is None:
        return None

    return _required_text(
        value,
        field_name=field_name,
    )


@dataclass(frozen=True)
class CreatorVoiceCloneSample:
    """
    Provider-neutral metadata for one uploaded creator-time clone reference.

    upload_id is an opaque application-owned handle to temporary upload
    storage. This object deliberately contains no filesystem path, audio
    bytes, provider id, model name, transcript, or canonical voice identity.

    The six-second minimum is a Companion AI quality floor for clone inputs.
    Provider capabilities may impose stronger requirements later.
    """

    upload_id: str
    original_filename: str
    duration_seconds: float
    media_type: str | None = None

    def __post_init__(
        self,
    ):
        object.__setattr__(
            self,
            "upload_id",
            _required_text(
                self.upload_id,
                field_name="upload_id",
            ),
        )

        filename = _required_text(
            self.original_filename,
            field_name=(
                "original_filename"
            ),
        )

        if (
            "/" in filename
            or "\\" in filename
        ):
            raise ValueError(
                "original_filename must be a "
                "filename, not a path"
            )

        object.__setattr__(
            self,
            "original_filename",
            filename,
        )

        duration = (
            self.duration_seconds
        )

        if (
            isinstance(
                duration,
                bool,
            )
            or not isinstance(
                duration,
                (
                    int,
                    float,
                ),
            )
        ):
            raise TypeError(
                "duration_seconds must be a number"
            )

        duration = float(
            duration
        )

        if not math.isfinite(
            duration
        ):
            raise ValueError(
                "duration_seconds must be finite"
            )

        if (
            duration
            < MIN_CREATOR_CLONE_SAMPLE_SECONDS
        ):
            raise ValueError(
                "Voice cloning sample must contain "
                "at least "
                f"{MIN_CREATOR_CLONE_SAMPLE_SECONDS:g} "
                "seconds of speech"
            )

        object.__setattr__(
            self,
            "duration_seconds",
            duration,
        )

        media_type = _optional_text(
            self.media_type,
            field_name="media_type",
        )

        if (
            media_type is not None
            and not media_type
            .casefold()
            .startswith(
                "audio/"
            )
        ):
            raise ValueError(
                "media_type must be an audio "
                "media type"
            )

        object.__setattr__(
            self,
            "media_type",
            media_type,
        )


@dataclass(frozen=True)
class CreatorVoiceCloneRequest:
    """
    Provider-neutral request to generate temporary cloned voice candidates.

    reference_text is the transcript paired with the uploaded recording.
    It may initially be produced by speech recognition, but callers are
    responsible for supplying the transcript they intend the clone provider
    to pair with the audio.

    Permission confirmation belongs to the clone operation rather than to a
    durable voice selection. Generating a clone candidate does not accept it
    as companion canon.
    """

    sample: CreatorVoiceCloneSample
    reference_text: str
    language: str
    permission_confirmed: bool

    def __post_init__(
        self,
    ):
        if not isinstance(
            self.sample,
            CreatorVoiceCloneSample,
        ):
            raise TypeError(
                "sample must be a "
                "CreatorVoiceCloneSample"
            )

        object.__setattr__(
            self,
            "reference_text",
            _required_text(
                self.reference_text,
                field_name="reference_text",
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

        if not isinstance(
            self.permission_confirmed,
            bool,
        ):
            raise TypeError(
                "permission_confirmed must "
                "be boolean"
            )

        if not self.permission_confirmed:
            raise ValueError(
                "Voice cloning requires confirmation "
                "that the recording may be used"
            )


@dataclass(frozen=True)
class CreatorVoiceCloneResult:
    """
    Temporary clone candidates produced from one validated clone request.

    Every returned candidate must have CLONED provenance. No candidate is
    canonical merely because clone generation succeeded.
    """

    candidates: tuple[
        CreatorVoiceCandidateListing,
        ...,
    ]

    def __post_init__(
        self,
    ):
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
                "clone generation must produce "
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
                CreatorVoiceCandidateKind.CLONED
            ):
                raise ValueError(
                    "clone generation may return "
                    "only cloned candidates"
                )

            key = (
                candidate.provider_id,
                candidate.candidate_id,
                candidate.kind.value,
            )

            if key in seen:
                raise ValueError(
                    "clone generation returned "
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


class CreatorVoiceCloneUnavailable(
    RuntimeError
):
    """
    Temporary clone-candidate generation is currently unavailable.
    """


@runtime_checkable
class CreatorVoiceCloneGenerator(
    Protocol,
):
    """
    Provider-neutral capability that turns one validated clone reference into
    temporary CLONED creator voice candidates.

    The implementation resolves sample.upload_id through its own temporary
    upload/storage boundary. It may inspect or transform the audio and may use
    provider-specific clone models internally.

    This capability does not accept a candidate as canon, provision runtime
    delivery assets, or mutate companion state.
    """

    def generate_candidates(
        self,
        request: CreatorVoiceCloneRequest,
    ) -> CreatorVoiceCloneResult:
        ...
