from dataclasses import dataclass
from itertools import product

from app.resource_fitment import (
    WorkloadFitmentMode,
    WorkloadFitmentRequirement,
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


@dataclass(frozen=True)
class ConcurrentFitmentComposition:
    """
    Result of composing concurrent workloads onto one shared resource.

    requirement contains only mode combinations that can execute on the
    same resource kind and, for accelerator modes, on at least one common
    backend.

    unsupported_combination_count records combinations that require
    different resource kinds or mutually incompatible accelerator
    backends. Callers can therefore distinguish a complete same-resource
    characterization from a partial one instead of silently guessing.
    """

    requirement: (
        WorkloadFitmentRequirement
        | None
    )
    unsupported_combination_count: int = 0

    def __post_init__(
        self,
    ):
        if (
            self.requirement is not None
            and not isinstance(
                self.requirement,
                WorkloadFitmentRequirement,
            )
        ):
            raise TypeError(
                "requirement must be a "
                "WorkloadFitmentRequirement "
                "or None"
            )

        if (
            isinstance(
                self.unsupported_combination_count,
                bool,
            )
            or not isinstance(
                self.unsupported_combination_count,
                int,
            )
        ):
            raise TypeError(
                "unsupported_combination_count "
                "must be an integer"
            )

        if (
            self.unsupported_combination_count
            < 0
        ):
            raise ValueError(
                "unsupported_combination_count "
                "must not be negative"
            )

    @property
    def complete(
        self,
    ):
        return (
            self.unsupported_combination_count
            == 0
        )


def _shared_accelerator_backends(
    modes,
):
    constrained = [
        set(
            mode.supported_backends
        )
        for mode in modes
        if mode.supported_backends
    ]

    if not constrained:
        return ()

    shared = constrained[0]

    for backends in constrained[1:]:
        shared = (
            shared
            & backends
        )

    if not shared:
        return None

    return tuple(
        sorted(
            shared
        )
    )


def compose_concurrent_fitment(
    workload_id,
    requirements,
):
    """
    Compose simultaneous workloads that must fit on one shared resource.

    Every input requirement represents one logical workload with alternative
    execution modes. The Cartesian product therefore represents concurrent
    execution choices across all workloads.

    A combination is representable only when every selected mode uses the
    same resource kind. Accelerator combinations must also share at least one
    supported backend when providers constrain backend compatibility.

    Required memory and safety margins are summed independently. This
    preserves every provider-declared safety margin instead of replacing
    multiple margins with a guessed aggregate policy.

    Mixed-resource combinations are deliberately not converted into one
    WorkloadFitmentMode because that type describes one resource. They are
    reported through unsupported_combination_count for higher-level advisory
    logic to handle explicitly.
    """

    workload_id = _required_text(
        workload_id,
        field_name="workload_id",
    )

    if isinstance(
        requirements,
        (
            str,
            bytes,
        ),
    ):
        raise TypeError(
            "requirements must be iterable"
        )

    try:
        requirements = tuple(
            requirements
        )
    except TypeError as exc:
        raise TypeError(
            "requirements must be iterable"
        ) from exc

    for requirement in requirements:
        if not isinstance(
            requirement,
            WorkloadFitmentRequirement,
        ):
            raise TypeError(
                "requirements must contain only "
                "WorkloadFitmentRequirement values"
            )

    if not requirements:
        return ConcurrentFitmentComposition(
            requirement=None,
        )

    composed_modes = []
    signatures = set()
    unsupported = 0

    mode_sets = tuple(
        requirement.modes
        for requirement
        in requirements
    )

    for selected_modes in product(
        *mode_sets
    ):
        resource_kinds = {
            mode.resource_kind
            for mode
            in selected_modes
        }

        if len(resource_kinds) != 1:
            unsupported += 1
            continue

        resource_kind = next(
            iter(
                resource_kinds
            )
        )

        backends = (
            _shared_accelerator_backends(
                selected_modes
            )
        )

        if backends is None:
            unsupported += 1
            continue

        required_memory_bytes = sum(
            mode.required_memory_bytes
            for mode
            in selected_modes
        )

        safety_margin_bytes = sum(
            mode.safety_margin_bytes
            for mode
            in selected_modes
        )

        signature = (
            resource_kind,
            required_memory_bytes,
            safety_margin_bytes,
            backends,
        )

        if signature in signatures:
            continue

        signatures.add(
            signature
        )

        composed_modes.append(
            WorkloadFitmentMode(
                mode_id=(
                    "concurrent_"
                    + str(
                        len(
                            composed_modes
                        )
                        + 1
                    )
                ),
                resource_kind=(
                    resource_kind
                ),
                required_memory_bytes=(
                    required_memory_bytes
                ),
                safety_margin_bytes=(
                    safety_margin_bytes
                ),
                supported_backends=(
                    backends
                ),
            )
        )

    requirement = None

    if composed_modes:
        requirement = (
            WorkloadFitmentRequirement(
                workload_id=workload_id,
                modes=tuple(
                    composed_modes
                ),
            )
        )

    return ConcurrentFitmentComposition(
        requirement=requirement,
        unsupported_combination_count=(
            unsupported
        ),
    )
