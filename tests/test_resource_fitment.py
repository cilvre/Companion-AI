import pytest

from app.compute_resources import (
    ComputeResourceSnapshot,
    SystemMemorySnapshot,
)
from app.resource_fitment import (
    ACCELERATOR_MEMORY,
    CAPACITY_FIT_HEADROOM_LOW,
    FITS_NOW,
    INSUFFICIENT_CAPACITY,
    SYSTEM_RAM,
    UNKNOWN,
    LocalHardwareSnapshot,
    WorkloadFitmentMode,
    WorkloadFitmentRequirement,
    advise_workload_fitment,
)


GIB = 1024 * 1024 * 1024


def gpu(
    *,
    resource_id="nvidia:GPU-a",
    total_gib=8,
    used_gib=4,
    free_gib=4,
):
    return ComputeResourceSnapshot(
        resource_id=resource_id,
        display_name="Example GPU",
        total_vram_bytes=(
            total_gib
            * GIB
        ),
        used_vram_bytes=(
            used_gib
            * GIB
        ),
        free_vram_bytes=(
            free_gib
            * GIB
        ),
    )


def ram(
    *,
    total_gib=32,
    available_gib=24,
):
    return SystemMemorySnapshot(
        total_ram_bytes=(
            total_gib
            * GIB
        ),
        available_ram_bytes=(
            available_gib
            * GIB
        ),
    )


def qwen_like_workload():
    """
    Synthetic estimates used only to test fitment semantics.

    These numbers are deliberately not declared as real Qwen requirements.
    Provider characterization will supply production estimates later.
    """

    return WorkloadFitmentRequirement(
        workload_id="example-speech-runtime",
        modes=(
            WorkloadFitmentMode(
                mode_id="accelerator",
                resource_kind=(
                    ACCELERATOR_MEMORY
                ),
                required_memory_bytes=(
                    2 * GIB
                ),
                safety_margin_bytes=(
                    1 * GIB
                ),
                supported_backends=(
                    "nvidia",
                ),
            ),
            WorkloadFitmentMode(
                mode_id="cpu",
                resource_kind=(
                    SYSTEM_RAM
                ),
                required_memory_bytes=(
                    4 * GIB
                ),
                safety_margin_bytes=(
                    2 * GIB
                ),
            ),
        ),
    )


def result_for(
    results,
    mode_id,
):
    return next(
        result
        for result in results
        if result.mode_id
        == mode_id
    )


def test_accelerator_fits_when_capacity_and_headroom_are_sufficient():
    results = advise_workload_fitment(
        qwen_like_workload(),
        LocalHardwareSnapshot(
            system_memory=ram(),
            accelerators=(
                gpu(),
            ),
        ),
    )

    value = result_for(
        results,
        "accelerator",
    )

    assert (
        value.classification
        == FITS_NOW
    )

    assert (
        value.reason
        == (
            "sufficient_capacity_"
            "and_headroom"
        )
    )

    assert (
        value.resource_id
        == "nvidia:GPU-a"
    )


def test_capacity_fit_is_distinct_from_current_headroom():
    results = advise_workload_fitment(
        qwen_like_workload(),
        LocalHardwareSnapshot(
            system_memory=ram(),
            accelerators=(
                gpu(
                    total_gib=8,
                    used_gib=7,
                    free_gib=1,
                ),
            ),
        ),
    )

    value = result_for(
        results,
        "accelerator",
    )

    assert (
        value.classification
        == CAPACITY_FIT_HEADROOM_LOW
    )

    assert (
        value.reason
        == (
            "sufficient_capacity_"
            "insufficient_current_headroom"
        )
    )

    assert (
        value.total_memory_bytes
        == 8 * GIB
    )

    assert (
        value.available_memory_bytes
        == 1 * GIB
    )


def test_insufficient_total_accelerator_capacity_is_distinct():
    workload = (
        WorkloadFitmentRequirement(
            workload_id="large-workload",
            modes=(
                WorkloadFitmentMode(
                    mode_id="accelerator",
                    resource_kind=(
                        ACCELERATOR_MEMORY
                    ),
                    required_memory_bytes=(
                        8 * GIB
                    ),
                    safety_margin_bytes=(
                        2 * GIB
                    ),
                    supported_backends=(
                        "nvidia",
                    ),
                ),
            ),
        )
    )

    value = advise_workload_fitment(
        workload,
        LocalHardwareSnapshot(
            accelerators=(
                gpu(
                    total_gib=8,
                    used_gib=1,
                    free_gib=7,
                ),
            ),
        ),
    )[0]

    assert (
        value.classification
        == INSUFFICIENT_CAPACITY
    )

    assert (
        value.reason
        == "insufficient_total_capacity"
    )


def test_cpu_fallback_can_fit_while_gpu_headroom_is_low():
    results = advise_workload_fitment(
        qwen_like_workload(),
        LocalHardwareSnapshot(
            system_memory=ram(
                total_gib=32,
                available_gib=20,
            ),
            accelerators=(
                gpu(
                    total_gib=8,
                    used_gib=7,
                    free_gib=1,
                ),
            ),
        ),
    )

    accelerator = result_for(
        results,
        "accelerator",
    )

    cpu = result_for(
        results,
        "cpu",
    )

    assert (
        accelerator.classification
        == CAPACITY_FIT_HEADROOM_LOW
    )

    assert (
        cpu.classification
        == FITS_NOW
    )


def test_system_ram_also_distinguishes_capacity_from_headroom():
    workload = (
        WorkloadFitmentRequirement(
            workload_id="cpu-workload",
            modes=(
                WorkloadFitmentMode(
                    mode_id="cpu",
                    resource_kind=SYSTEM_RAM,
                    required_memory_bytes=(
                        8 * GIB
                    ),
                    safety_margin_bytes=(
                        2 * GIB
                    ),
                ),
            ),
        )
    )

    value = advise_workload_fitment(
        workload,
        LocalHardwareSnapshot(
            system_memory=ram(
                total_gib=32,
                available_gib=6,
            ),
        ),
    )[0]

    assert (
        value.classification
        == CAPACITY_FIT_HEADROOM_LOW
    )


def test_missing_system_memory_telemetry_is_unknown():
    value = advise_workload_fitment(
        WorkloadFitmentRequirement(
            workload_id="cpu-workload",
            modes=(
                WorkloadFitmentMode(
                    mode_id="cpu",
                    resource_kind=SYSTEM_RAM,
                    required_memory_bytes=GIB,
                ),
            ),
        ),
        LocalHardwareSnapshot(),
    )[0]

    assert (
        value.classification
        == UNKNOWN
    )

    assert (
        value.reason
        == (
            "system_memory_telemetry_"
            "unavailable"
        )
    )


def test_missing_compatible_accelerator_is_unknown():
    value = advise_workload_fitment(
        WorkloadFitmentRequirement(
            workload_id="gpu-workload",
            modes=(
                WorkloadFitmentMode(
                    mode_id="gpu",
                    resource_kind=(
                        ACCELERATOR_MEMORY
                    ),
                    required_memory_bytes=GIB,
                    supported_backends=(
                        "nvidia",
                    ),
                ),
            ),
        ),
        LocalHardwareSnapshot(
            accelerators=(
                gpu(
                    resource_id=(
                        "amd:gpu-a"
                    ),
                ),
            ),
        ),
    )[0]

    assert (
        value.classification
        == UNKNOWN
    )

    assert (
        value.reason
        == (
            "compatible_accelerator_"
            "not_detected"
        )
    )


def test_unconstrained_accelerator_mode_accepts_detected_backend():
    workload = (
        WorkloadFitmentRequirement(
            workload_id="portable-workload",
            modes=(
                WorkloadFitmentMode(
                    mode_id="accelerator",
                    resource_kind=(
                        ACCELERATOR_MEMORY
                    ),
                    required_memory_bytes=GIB,
                ),
            ),
        )
    )

    value = advise_workload_fitment(
        workload,
        LocalHardwareSnapshot(
            accelerators=(
                gpu(
                    resource_id=(
                        "future:device-a"
                    ),
                ),
            ),
        ),
    )[0]

    assert (
        value.classification
        == FITS_NOW
    )

    assert (
        value.resource_id
        == "future:device-a"
    )


def test_multiple_compatible_accelerators_are_reported_individually():
    workload = (
        WorkloadFitmentRequirement(
            workload_id="gpu-workload",
            modes=(
                WorkloadFitmentMode(
                    mode_id="gpu",
                    resource_kind=(
                        ACCELERATOR_MEMORY
                    ),
                    required_memory_bytes=GIB,
                    supported_backends=(
                        "nvidia",
                    ),
                ),
            ),
        )
    )

    results = advise_workload_fitment(
        workload,
        LocalHardwareSnapshot(
            accelerators=(
                gpu(
                    resource_id=(
                        "nvidia:GPU-a"
                    ),
                ),
                gpu(
                    resource_id=(
                        "nvidia:GPU-b"
                    ),
                    total_gib=16,
                    used_gib=2,
                    free_gib=14,
                ),
            ),
        ),
    )

    assert [
        result.resource_id
        for result in results
    ] == [
        "nvidia:GPU-a",
        "nvidia:GPU-b",
    ]


def test_duplicate_accelerator_identity_is_rejected():
    value = gpu()

    with pytest.raises(
        ValueError,
        match="resource_id",
    ):
        LocalHardwareSnapshot(
            accelerators=(
                value,
                value,
            ),
        )


def test_workload_requires_at_least_one_mode():
    with pytest.raises(
        ValueError,
        match="must not be empty",
    ):
        WorkloadFitmentRequirement(
            workload_id="empty",
            modes=(),
        )


def test_system_ram_mode_cannot_claim_accelerator_backend():
    with pytest.raises(
        ValueError,
        match="cannot declare",
    ):
        WorkloadFitmentMode(
            mode_id="cpu",
            resource_kind=SYSTEM_RAM,
            required_memory_bytes=GIB,
            supported_backends=(
                "nvidia",
            ),
        )


def test_local_hardware_preserves_detected_accelerator_topology():
    from app.compute_resources import (
        DetectedAccelerator,
    )

    value = LocalHardwareSnapshot(
        detected_accelerators=(
            DetectedAccelerator(
                backend="intel",
                pci_address=(
                    "0000:00:02.0"
                ),
                display_name=(
                    "Intel GPU 0xa788"
                ),
                vendor_id="0x8086",
                device_id="0xa788",
                driver="i915",
            ),
            DetectedAccelerator(
                backend="nvidia",
                pci_address=(
                    "0000:01:00.0"
                ),
                display_name=(
                    "NVIDIA GPU 0x28b8"
                ),
                vendor_id="0x10de",
                device_id="0x28b8",
                driver="nvidia",
            ),
        ),
    )

    assert [
        resource.backend
        for resource
        in value.detected_accelerators
    ] == [
        "intel",
        "nvidia",
    ]

    assert (
        value.accelerators
        == ()
    )
