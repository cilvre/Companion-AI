from dataclasses import dataclass
from typing import (
    Protocol,
    runtime_checkable,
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
            f"{field_name} must not be blank"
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


def _nonnegative_int(
    value,
    *,
    field_name,
):
    if (
        isinstance(
            value,
            bool,
        )
        or not isinstance(
            value,
            int,
        )
    ):
        raise TypeError(
            f"{field_name} must be an integer"
        )

    if value < 0:
        raise ValueError(
            f"{field_name} must not be negative"
        )

    return value


def _positive_int(
    value,
    *,
    field_name,
):
    value = _nonnegative_int(
        value,
        field_name=field_name,
    )

    if value == 0:
        raise ValueError(
            f"{field_name} must be positive"
        )

    return value


@dataclass(frozen=True)
class ModelWorkloadEstimate:
    """
    Provider-owned advisory estimate for one exact model workload.

    provider_resource_id is opaque to generic Companion AI code. A provider
    may use a path, deployment identifier, revision, or another stable value.

    estimated_accelerator_memory_bytes is directly comparable with an
    accelerator-memory resource when the provider reports one.

    estimated_total_memory_bytes preserves a provider-reported total memory
    estimate. It is deliberately not called system RAM: generic code must not
    infer that total minus accelerator memory equals host RAM usage.
    """

    provider_id: str
    endpoint_url: str
    model_key: str
    provider_resource_id: str
    estimated_accelerator_memory_bytes: int
    estimated_total_memory_bytes: int
    source: str
    confidence: str | None = None
    notes: tuple[
        str,
        ...,
    ] = ()

    def __post_init__(
        self,
    ):
        for field_name in (
            "provider_id",
            "endpoint_url",
            "model_key",
            "provider_resource_id",
            "source",
        ):
            object.__setattr__(
                self,
                field_name,
                _required_text(
                    getattr(
                        self,
                        field_name,
                    ),
                    field_name=field_name,
                ),
            )

        object.__setattr__(
            self,
            "estimated_accelerator_memory_bytes",
            _nonnegative_int(
                self
                .estimated_accelerator_memory_bytes,
                field_name=(
                    "estimated_accelerator_memory_bytes"
                ),
            ),
        )

        object.__setattr__(
            self,
            "estimated_total_memory_bytes",
            _positive_int(
                self
                .estimated_total_memory_bytes,
                field_name=(
                    "estimated_total_memory_bytes"
                ),
            ),
        )

        if (
            self
            .estimated_accelerator_memory_bytes
            > self
            .estimated_total_memory_bytes
        ):
            raise ValueError(
                "accelerator estimate cannot "
                "exceed total memory estimate"
            )

        confidence = _optional_text(
            self.confidence,
            field_name="confidence",
        )

        if confidence is not None:
            confidence = (
                confidence.casefold()
            )

        object.__setattr__(
            self,
            "confidence",
            confidence,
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

        object.__setattr__(
            self,
            "notes",
            notes,
        )


class ModelWorkloadEstimationUnavailable(
    RuntimeError,
):
    pass


@runtime_checkable
class ModelWorkloadEstimator(
    Protocol,
):
    """
    Advisory-only provider resource estimator.

    Implementations may query provider metadata or provider-owned dry-run
    estimation surfaces. They must not load, unload, migrate, or otherwise
    mutate model resources.
    """

    def estimate(
        self,
        selection,
    ) -> ModelWorkloadEstimate:
        ...
