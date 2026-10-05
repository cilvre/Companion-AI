from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum
import unicodedata
from uuid import UUID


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


def _exact_keys(
    value,
    expected,
    *,
    label,
):
    if not isinstance(
        value,
        Mapping,
    ):
        raise TypeError(
            f"{label} must be an object"
        )

    unknown = (
        set(value)
        - set(expected)
    )

    missing = (
        set(expected)
        - set(value)
    )

    if unknown:
        raise ValueError(
            f"{label} contains unknown field: "
            + sorted(
                unknown
            )[0]
        )

    if missing:
        raise ValueError(
            f"{label} is missing field: "
            + sorted(
                missing
            )[0]
        )


def _upload_id(
    value,
):
    value = _required_text(
        value,
        field_name="upload_id",
    )

    try:
        parsed = UUID(
            value
        )
    except ValueError as exc:
        raise ValueError(
            "upload_id must be a UUID"
        ) from exc

    normalized = str(
        parsed
    )

    if value != normalized:
        raise ValueError(
            "upload_id must use canonical "
            "UUID formatting"
        )

    return normalized


class CreatorVoiceSetupFlow(
    str,
    Enum,
):
    DESIGN = "design"
    CLONE = "clone"


@dataclass(frozen=True)
class CreatorVoiceCloneWorkspace:
    """
    Resumable preparation state for the Clone from recording subflow.

    The upload is already owned by the creator draft's upload store.
    reference_text is the editable English transcript paired with that
    recording. It may be None while transcription is unavailable or has
    not completed.

    Permission confirmation is deliberately not durable workspace state.
    It belongs to the explicit clone-generation action.
    """

    upload_id: str
    reference_text: str | None = None
    language: str = "English"

    def __post_init__(
        self,
    ):
        object.__setattr__(
            self,
            "upload_id",
            _upload_id(
                self.upload_id
            ),
        )

        object.__setattr__(
            self,
            "reference_text",
            _optional_text(
                self.reference_text,
                field_name="reference_text",
            ),
        )

        language = _required_text(
            self.language,
            field_name="language",
        )

        if (
            language.casefold()
            != "english"
        ):
            raise ValueError(
                "Creator voice cloning currently "
                "supports English only"
            )

        object.__setattr__(
            self,
            "language",
            "English",
        )

    def to_mapping(
        self,
    ):
        return {
            "upload_id": (
                self.upload_id
            ),
            "reference_text": (
                self.reference_text
            ),
            "language": (
                self.language
            ),
        }

    @classmethod
    def from_mapping(
        cls,
        value,
    ):
        _exact_keys(
            value,
            {
                "upload_id",
                "reference_text",
                "language",
            },
            label=(
                "creator voice clone workspace"
            ),
        )

        return cls(
            upload_id=value[
                "upload_id"
            ],
            reference_text=value[
                "reference_text"
            ],
            language=value[
                "language"
            ],
        )


@dataclass(frozen=True)
class CreatorVoiceSetupWorkspace:
    """
    Resumable work inside the durable Voice Setup creation stage.

    active_flow controls which Voice Setup sub-screen should be shown:
    None returns to the hub, DESIGN opens voice design, and CLONE opens
    clone-from-recording.

    Work is intentionally independent from navigation. Clone preparation may
    remain stored while the user returns to the hub or explores Voice Design.

    This workspace is not a Voice Setup resolution. It contains no canonical
    voice, deferred/no-voice disposition, permission confirmation, generated
    candidate, provider identity, or runtime delivery identity.
    """

    active_flow: (
        CreatorVoiceSetupFlow
        | None
    ) = None

    clone: (
        CreatorVoiceCloneWorkspace
        | None
    ) = None

    def __post_init__(
        self,
    ):
        active_flow = (
            self.active_flow
        )

        if (
            active_flow is not None
            and not isinstance(
                active_flow,
                CreatorVoiceSetupFlow,
            )
        ):
            try:
                active_flow = (
                    CreatorVoiceSetupFlow(
                        active_flow
                    )
                )
            except (
                TypeError,
                ValueError,
            ) as exc:
                raise ValueError(
                    "active_flow must be design, "
                    "clone, or None"
                ) from exc

        clone = self.clone

        if (
            clone is not None
            and not isinstance(
                clone,
                CreatorVoiceCloneWorkspace,
            )
        ):
            raise TypeError(
                "clone must be a "
                "CreatorVoiceCloneWorkspace "
                "or None"
            )

        object.__setattr__(
            self,
            "active_flow",
            active_flow,
        )

    def to_mapping(
        self,
    ):
        return {
            "active_flow": (
                self.active_flow.value
                if self.active_flow
                is not None
                else None
            ),
            "clone": (
                self.clone.to_mapping()
                if self.clone
                is not None
                else None
            ),
        }

    @classmethod
    def from_mapping(
        cls,
        value,
    ):
        _exact_keys(
            value,
            {
                "active_flow",
                "clone",
            },
            label=(
                "creator voice setup workspace"
            ),
        )

        clone_value = value[
            "clone"
        ]

        return cls(
            active_flow=value[
                "active_flow"
            ],
            clone=(
                None
                if clone_value is None
                else (
                    CreatorVoiceCloneWorkspace
                    .from_mapping(
                        clone_value
                    )
                )
            ),
        )
