from dataclasses import dataclass
from enum import Enum
import math
import unicodedata


MIN_CLONE_SAMPLE_SECONDS = 6.0
STANDARD_CLONE_SAMPLE_SECONDS = 15.0


def _clean_required(
    value,
    field_name,
):
    if not isinstance(value, str):
        raise TypeError(
            f"{field_name} must be a string"
        )

    cleaned = " ".join(
        unicodedata.normalize(
            "NFKC",
            value,
        ).split()
    )

    if not cleaned:
        raise ValueError(
            f"{field_name} is required"
        )

    return cleaned


def _clean_optional(
    value,
    field_name,
):
    if value is None:
        return None

    if not isinstance(value, str):
        raise TypeError(
            f"{field_name} must be a string or None"
        )

    cleaned = " ".join(
        unicodedata.normalize(
            "NFKC",
            value,
        ).split()
    )

    return cleaned or None


def _clean_filename(
    value,
):
    filename = _clean_required(
        value,
        "original_filename",
    )

    if (
        "/" in filename
        or "\\" in filename
    ):
        raise ValueError(
            "original_filename must be a filename, "
            "not a path"
        )

    return filename


class VoiceSelectionKind(str, Enum):
    EXISTING = "existing"
    CLONE = "clone"
    DEFERRED = "deferred"


class CloneSampleLength(str, Enum):
    STANDARD = "standard"
    EXTENDED = "extended"


@dataclass(frozen=True)
class ExistingVoiceSelection:
    """
    A voice already available through the active speech system.

    provider_id and voice_id are internal identifiers. The normal
    creator UI can present only the human-facing display name.
    """

    provider_id: str
    voice_id: str
    display_name: str

    kind: VoiceSelectionKind = VoiceSelectionKind.EXISTING

    def __post_init__(self):
        object.__setattr__(
            self,
            "provider_id",
            _clean_required(
                self.provider_id,
                "provider_id",
            ),
        )

        object.__setattr__(
            self,
            "voice_id",
            _clean_required(
                self.voice_id,
                "voice_id",
            ),
        )

        object.__setattr__(
            self,
            "display_name",
            _clean_required(
                self.display_name,
                "display_name",
            ),
        )


@dataclass(frozen=True)
class VoiceCloneSample:
    """
    Metadata for an uploaded voice-cloning reference.

    This object deliberately contains no filesystem path and performs
    no speech-backend work. The future upload layer owns storage,
    conversion, audio inspection, and eventual clone creation.
    """

    upload_id: str
    original_filename: str
    duration_seconds: float

    media_type: str | None = None

    def __post_init__(self):
        object.__setattr__(
            self,
            "upload_id",
            _clean_required(
                self.upload_id,
                "upload_id",
            ),
        )

        object.__setattr__(
            self,
            "original_filename",
            _clean_filename(
                self.original_filename
            ),
        )

        duration = self.duration_seconds

        if (
            isinstance(duration, bool)
            or not isinstance(
                duration,
                (int, float),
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

        if duration < MIN_CLONE_SAMPLE_SECONDS:
            raise ValueError(
                "Voice cloning sample must contain "
                f"at least {MIN_CLONE_SAMPLE_SECONDS:g} "
                "seconds of speech"
            )

        object.__setattr__(
            self,
            "duration_seconds",
            duration,
        )

        object.__setattr__(
            self,
            "media_type",
            _clean_optional(
                self.media_type,
                "media_type",
            ),
        )

    @property
    def length_classification(
        self,
    ):
        if (
            self.duration_seconds
            <= STANDARD_CLONE_SAMPLE_SECONDS
        ):
            return CloneSampleLength.STANDARD

        return CloneSampleLength.EXTENDED


@dataclass(frozen=True)
class ClonedVoiceSelection:
    """
    Request to create the companion's voice from an uploaded sample.

    Permission confirmation is explicit because cloning should never
    silently proceed from an arbitrary uploaded recording.
    """

    sample: VoiceCloneSample
    permission_confirmed: bool

    kind: VoiceSelectionKind = VoiceSelectionKind.CLONE

    def __post_init__(self):
        if not isinstance(
            self.sample,
            VoiceCloneSample,
        ):
            raise TypeError(
                "sample must be a VoiceCloneSample"
            )

        if not isinstance(
            self.permission_confirmed,
            bool,
        ):
            raise TypeError(
                "permission_confirmed must be boolean"
            )

        if not self.permission_confirmed:
            raise ValueError(
                "Voice cloning requires confirmation "
                "that the recording may be used"
            )


@dataclass(frozen=True)
class DeferredVoiceSelection:
    """
    Explicit choice to finish companion creation without configuring speech.

    This is intentionally different from None. None means Voice Setup has not
    been completed yet; DeferredVoiceSelection means the user deliberately
    chose "Not now" and may add a voice later.
    """

    kind: VoiceSelectionKind = VoiceSelectionKind.DEFERRED


VoiceSelection = (
    ExistingVoiceSelection
    | ClonedVoiceSelection
    | DeferredVoiceSelection
)
