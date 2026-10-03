from dataclasses import dataclass
from typing import (
    Protocol,
    runtime_checkable,
)

from app.speech_provider_catalog import (
    AvailableSpeechProvider,
)
from app.speech_provider_selection import (
    SpeechProviderSelection,
)


RESIDENT = "resident"
NOT_RESIDENT = "not_resident"
UNKNOWN = "unknown"

VALID_RESIDENCY_STATES = frozenset(
    {
        RESIDENT,
        NOT_RESIDENT,
        UNKNOWN,
    }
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
class SpeechWorkloadState:
    """
    Provider-reported state for one configured speech workload.

    residency answers only whether the configured workload is already
    resident in the provider runtime. It is separate from fitment,
    lifecycle ownership, and deployment topology.

    resource_id is optional concrete compute-resource identity. Providers
    may populate it only when they can prove the same resource identity
    used by Companion AI hardware telemetry. A resident workload may
    therefore legitimately have resource_id=None.

    UNKNOWN is deliberately different from NOT_RESIDENT. Failure to reach
    a service, incomplete provider telemetry, or an identity mismatch must
    not be interpreted as proof that a workload is absent.
    """

    workload_id: str
    residency: str
    resource_id: str | None = None
    notes: tuple[str, ...] = ()

    def __post_init__(
        self,
    ):
        object.__setattr__(
            self,
            "workload_id",
            _required_text(
                self.workload_id,
                field_name="workload_id",
            ),
        )

        residency = _required_text(
            self.residency,
            field_name="residency",
        ).lower()

        if (
            residency
            not in VALID_RESIDENCY_STATES
        ):
            raise ValueError(
                "residency must be one of: "
                + ", ".join(
                    sorted(
                        VALID_RESIDENCY_STATES
                    )
                )
            )

        object.__setattr__(
            self,
            "residency",
            residency,
        )

        object.__setattr__(
            self,
            "resource_id",
            _optional_text(
                self.resource_id,
                field_name="resource_id",
            ),
        )

        if isinstance(
            self.notes,
            (
                str,
                bytes,
            ),
        ):
            raise TypeError(
                "notes must be an iterable "
                "of strings"
            )

        try:
            notes = tuple(
                _required_text(
                    note,
                    field_name="note",
                )
                for note
                in self.notes
            )
        except TypeError as exc:
            raise TypeError(
                "notes must be an iterable "
                "of strings"
            ) from exc

        if (
            len(notes)
            != len(set(notes))
        ):
            raise ValueError(
                "notes must not contain "
                "duplicates"
            )

        object.__setattr__(
            self,
            "notes",
            notes,
        )


@runtime_checkable
class SpeechWorkloadStateResolver(
    Protocol,
):
    """
    Read-only provider state discovery.

    Implementations may query provider-owned state surfaces, but they have
    no lifecycle authority and must not infer residency from endpoint
    locality, process scanning, or host memory deltas.
    """

    def inspect(
        self,
        selection: SpeechProviderSelection,
        descriptor: AvailableSpeechProvider,
    ) -> SpeechWorkloadState:
        ...
