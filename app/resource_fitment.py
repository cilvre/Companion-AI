from dataclasses import dataclass

from app.compute_resources import (
    ComputeResourceSnapshot,
    DetectedAccelerator,
    SystemMemorySnapshot,
)


SYSTEM_RAM = "system_ram"
ACCELERATOR_MEMORY = "accelerator_memory"

RESOURCE_KINDS = frozenset(
    {
        SYSTEM_RAM,
        ACCELERATOR_MEMORY,
    }
)

FITS_NOW = "fits_now"
CAPACITY_FIT_HEADROOM_LOW = (
    "capacity_fit_headroom_low"
)
INSUFFICIENT_CAPACITY = (
    "insufficient_capacity"
)
UNKNOWN = "unknown"

FITMENT_CLASSIFICATIONS = frozenset(
    {
        FITS_NOW,
        CAPACITY_FIT_HEADROOM_LOW,
        INSUFFICIENT_CAPACITY,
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
            f"{field_name} must not be blank"
        )

    return value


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


def _required_positive_int(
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


def accelerator_backend(
    resource,
):
    if not isinstance(
        resource,
        ComputeResourceSnapshot,
    ):
        raise TypeError(
            "resource must be a "
            "ComputeResourceSnapshot"
        )

    backend, separator, _identity = (
        resource.resource_id
        .partition(":")
    )

    if not separator:
        return "unknown"

    return backend


@dataclass(frozen=True)
class LocalHardwareSnapshot:
    """
    Local hardware facts available to the fitment advisor.

    This snapshot deliberately contains no model inventory, process inventory,
    service ownership, or provider state.
    """

    system_memory: (
        SystemMemorySnapshot
        | None
    ) = None
    detected_accelerators: tuple[
        DetectedAccelerator,
        ...,
    ] = ()
    accelerators: tuple[
        ComputeResourceSnapshot,
        ...,
    ] = ()

    def __post_init__(
        self,
    ):
        if (
            self.system_memory is not None
            and not isinstance(
                self.system_memory,
                SystemMemorySnapshot,
            )
        ):
            raise TypeError(
                "system_memory must be a "
                "SystemMemorySnapshot or None"
            )

        try:
            detected_accelerators = tuple(
                self.detected_accelerators
            )
        except TypeError as exc:
            raise TypeError(
                "detected_accelerators must "
                "be iterable"
            ) from exc

        for resource in (
            detected_accelerators
        ):
            if not isinstance(
                resource,
                DetectedAccelerator,
            ):
                raise TypeError(
                    "detected_accelerators must "
                    "contain only "
                    "DetectedAccelerator values"
                )

        pci_addresses = [
            resource.pci_address
            for resource
            in detected_accelerators
        ]

        if (
            len(pci_addresses)
            != len(
                set(
                    pci_addresses
                )
            )
        ):
            raise ValueError(
                "detected accelerator "
                "pci_address values must "
                "be unique"
            )

        object.__setattr__(
            self,
            "detected_accelerators",
            detected_accelerators,
        )

        try:
            accelerators = tuple(
                self.accelerators
            )
        except TypeError as exc:
            raise TypeError(
                "accelerators must be iterable"
            ) from exc

        for resource in accelerators:
            if not isinstance(
                resource,
                ComputeResourceSnapshot,
            ):
                raise TypeError(
                    "accelerators must contain only "
                    "ComputeResourceSnapshot values"
                )

        resource_ids = [
            resource.resource_id
            for resource in accelerators
        ]

        if (
            len(resource_ids)
            != len(
                set(
                    resource_ids
                )
            )
        ):
            raise ValueError(
                "accelerator resource_id values "
                "must be unique"
            )

        object.__setattr__(
            self,
            "accelerators",
            accelerators,
        )


@dataclass(frozen=True)
class WorkloadFitmentMode:
    """
    One provider-declared way to run a workload.

    A provider may expose multiple modes, for example accelerator execution
    and a system-RAM CPU fallback. These values are estimates, not allocations.

    supported_backends applies only to accelerator_memory. An empty tuple
    means the provider has not constrained the accelerator backend.
    """

    mode_id: str
    resource_kind: str
    required_memory_bytes: int
    safety_margin_bytes: int = 0
    supported_backends: tuple[
        str,
        ...,
    ] = ()

    def __post_init__(
        self,
    ):
        object.__setattr__(
            self,
            "mode_id",
            _required_text(
                self.mode_id,
                field_name="mode_id",
            ),
        )

        resource_kind = (
            _required_text(
                self.resource_kind,
                field_name="resource_kind",
            )
        )

        if (
            resource_kind
            not in RESOURCE_KINDS
        ):
            raise ValueError(
                "resource_kind must be one of: "
                + ", ".join(
                    sorted(
                        RESOURCE_KINDS
                    )
                )
            )

        object.__setattr__(
            self,
            "resource_kind",
            resource_kind,
        )

        object.__setattr__(
            self,
            "required_memory_bytes",
            _required_positive_int(
                self.required_memory_bytes,
                field_name=(
                    "required_memory_bytes"
                ),
            ),
        )

        object.__setattr__(
            self,
            "safety_margin_bytes",
            _nonnegative_int(
                self.safety_margin_bytes,
                field_name=(
                    "safety_margin_bytes"
                ),
            ),
        )

        try:
            backends = tuple(
                _required_text(
                    backend,
                    field_name=(
                        "supported_backend"
                    ),
                )
                for backend
                in self.supported_backends
            )
        except TypeError as exc:
            raise TypeError(
                "supported_backends must "
                "be iterable"
            ) from exc

        if (
            len(backends)
            != len(
                set(
                    backends
                )
            )
        ):
            raise ValueError(
                "supported_backends must "
                "not contain duplicates"
            )

        if (
            resource_kind
            == SYSTEM_RAM
            and backends
        ):
            raise ValueError(
                "system_ram mode cannot declare "
                "accelerator backends"
            )

        object.__setattr__(
            self,
            "supported_backends",
            backends,
        )

    @property
    def required_headroom_bytes(
        self,
    ):
        return (
            self.required_memory_bytes
            + self.safety_margin_bytes
        )


@dataclass(frozen=True)
class WorkloadFitmentRequirement:
    """
    Provider-owned estimates for one logical workload.

    Mode order is provider preference only. The advisor reports every mode
    and does not automatically select, launch, unload, or move a workload.
    """

    workload_id: str
    modes: tuple[
        WorkloadFitmentMode,
        ...,
    ]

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

        try:
            modes = tuple(
                self.modes
            )
        except TypeError as exc:
            raise TypeError(
                "modes must be iterable"
            ) from exc

        if not modes:
            raise ValueError(
                "modes must not be empty"
            )

        for mode in modes:
            if not isinstance(
                mode,
                WorkloadFitmentMode,
            ):
                raise TypeError(
                    "modes must contain only "
                    "WorkloadFitmentMode values"
                )

        mode_ids = [
            mode.mode_id
            for mode in modes
        ]

        if (
            len(mode_ids)
            != len(
                set(
                    mode_ids
                )
            )
        ):
            raise ValueError(
                "mode_id values must be unique"
            )

        object.__setattr__(
            self,
            "modes",
            modes,
        )


@dataclass(frozen=True)
class FitmentResult:
    workload_id: str
    mode_id: str
    resource_kind: str
    classification: str
    reason: str
    resource_id: str | None
    resource_display_name: str | None
    total_memory_bytes: int | None
    available_memory_bytes: int | None
    required_memory_bytes: int
    safety_margin_bytes: int

    def __post_init__(
        self,
    ):
        for field_name in (
            "workload_id",
            "mode_id",
            "resource_kind",
            "classification",
            "reason",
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

        if (
            self.classification
            not in FITMENT_CLASSIFICATIONS
        ):
            raise ValueError(
                "Unsupported fitment "
                "classification"
            )

        for field_name in (
            "resource_id",
            "resource_display_name",
        ):
            value = getattr(
                self,
                field_name,
            )

            if value is not None:
                object.__setattr__(
                    self,
                    field_name,
                    _required_text(
                        value,
                        field_name=field_name,
                    ),
                )

        for field_name in (
            "total_memory_bytes",
            "available_memory_bytes",
        ):
            value = getattr(
                self,
                field_name,
            )

            if value is not None:
                _nonnegative_int(
                    value,
                    field_name=field_name,
                )

        _required_positive_int(
            self.required_memory_bytes,
            field_name=(
                "required_memory_bytes"
            ),
        )

        _nonnegative_int(
            self.safety_margin_bytes,
            field_name=(
                "safety_margin_bytes"
            ),
        )


def _classify(
    *,
    workload_id,
    mode,
    resource_id,
    resource_display_name,
    total_memory_bytes,
    available_memory_bytes,
):
    required_headroom = (
        mode.required_headroom_bytes
    )

    if (
        total_memory_bytes
        < required_headroom
    ):
        classification = (
            INSUFFICIENT_CAPACITY
        )

        reason = (
            "insufficient_total_capacity"
        )

    elif (
        available_memory_bytes
        < required_headroom
    ):
        classification = (
            CAPACITY_FIT_HEADROOM_LOW
        )

        reason = (
            "sufficient_capacity_"
            "insufficient_current_headroom"
        )

    else:
        classification = FITS_NOW
        reason = (
            "sufficient_capacity_and_headroom"
        )

    return FitmentResult(
        workload_id=workload_id,
        mode_id=mode.mode_id,
        resource_kind=(
            mode.resource_kind
        ),
        classification=classification,
        reason=reason,
        resource_id=resource_id,
        resource_display_name=(
            resource_display_name
        ),
        total_memory_bytes=(
            total_memory_bytes
        ),
        available_memory_bytes=(
            available_memory_bytes
        ),
        required_memory_bytes=(
            mode.required_memory_bytes
        ),
        safety_margin_bytes=(
            mode.safety_margin_bytes
        ),
    )


def _unknown_result(
    *,
    workload_id,
    mode,
    reason,
):
    return FitmentResult(
        workload_id=workload_id,
        mode_id=mode.mode_id,
        resource_kind=(
            mode.resource_kind
        ),
        classification=UNKNOWN,
        reason=reason,
        resource_id=None,
        resource_display_name=None,
        total_memory_bytes=None,
        available_memory_bytes=None,
        required_memory_bytes=(
            mode.required_memory_bytes
        ),
        safety_margin_bytes=(
            mode.safety_margin_bytes
        ),
    )


def advise_workload_fitment(
    workload,
    hardware,
):
    """
    Compare provider estimates with detected local hardware.

    Results are advisory only. No resources are reserved, loaded, unloaded,
    launched, stopped, or assigned by this function.
    """

    if not isinstance(
        workload,
        WorkloadFitmentRequirement,
    ):
        raise TypeError(
            "workload must be a "
            "WorkloadFitmentRequirement"
        )

    if not isinstance(
        hardware,
        LocalHardwareSnapshot,
    ):
        raise TypeError(
            "hardware must be a "
            "LocalHardwareSnapshot"
        )

    results = []

    for mode in workload.modes:
        if (
            mode.resource_kind
            == SYSTEM_RAM
        ):
            memory = (
                hardware.system_memory
            )

            if memory is None:
                results.append(
                    _unknown_result(
                        workload_id=(
                            workload.workload_id
                        ),
                        mode=mode,
                        reason=(
                            "system_memory_telemetry_"
                            "unavailable"
                        ),
                    )
                )

                continue

            results.append(
                _classify(
                    workload_id=(
                        workload.workload_id
                    ),
                    mode=mode,
                    resource_id=(
                        "system:ram"
                    ),
                    resource_display_name=(
                        "System RAM"
                    ),
                    total_memory_bytes=(
                        memory.total_ram_bytes
                    ),
                    available_memory_bytes=(
                        memory.available_ram_bytes
                    ),
                )
            )

            continue

        compatible = []

        for resource in (
            hardware.accelerators
        ):
            backend = (
                accelerator_backend(
                    resource
                )
            )

            if (
                mode.supported_backends
                and backend
                not in mode.supported_backends
            ):
                continue

            compatible.append(
                resource
            )

        if not compatible:
            results.append(
                _unknown_result(
                    workload_id=(
                        workload.workload_id
                    ),
                    mode=mode,
                    reason=(
                        "compatible_accelerator_"
                        "not_detected"
                    ),
                )
            )

            continue

        for resource in compatible:
            results.append(
                _classify(
                    workload_id=(
                        workload.workload_id
                    ),
                    mode=mode,
                    resource_id=(
                        resource.resource_id
                    ),
                    resource_display_name=(
                        resource.display_name
                    ),
                    total_memory_bytes=(
                        resource.total_vram_bytes
                    ),
                    available_memory_bytes=(
                        resource.free_vram_bytes
                    ),
                )
            )

    return tuple(
        results
    )
