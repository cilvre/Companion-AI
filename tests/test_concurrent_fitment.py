from app.concurrent_fitment import (
    compose_concurrent_fitment,
)
from app.compute_resources import (
    ComputeResourceSnapshot,
)
from app.resource_fitment import (
    ACCELERATOR_MEMORY,
    CAPACITY_FIT_HEADROOM_LOW,
    FITS_NOW,
    SYSTEM_RAM,
    LocalHardwareSnapshot,
    WorkloadFitmentMode,
    WorkloadFitmentRequirement,
    advise_workload_fitment,
)


GIB = 1024 * 1024 * 1024
MIB = 1024 * 1024


def requirement(
    workload_id,
    *modes,
):
    return WorkloadFitmentRequirement(
        workload_id=workload_id,
        modes=modes,
    )


def accelerator_mode(
    mode_id,
    *,
    required,
    margin=0,
    backends=(),
):
    return WorkloadFitmentMode(
        mode_id=mode_id,
        resource_kind=(
            ACCELERATOR_MEMORY
        ),
        required_memory_bytes=required,
        safety_margin_bytes=margin,
        supported_backends=backends,
    )


def ram_mode(
    mode_id,
    *,
    required,
    margin=0,
):
    return WorkloadFitmentMode(
        mode_id=mode_id,
        resource_kind=SYSTEM_RAM,
        required_memory_bytes=required,
        safety_margin_bytes=margin,
    )


def test_empty_phase_has_no_additional_requirement():
    value = compose_concurrent_fitment(
        "phase:runtime",
        (),
    )

    assert value.requirement is None
    assert value.complete is True

    assert (
        value
        .unsupported_combination_count
        == 0
    )


def test_concurrent_accelerator_demand_sums_memory_and_margins():
    value = compose_concurrent_fitment(
        "phase:runtime",
        (
            requirement(
                "chat",
                accelerator_mode(
                    "chat-gpu",
                    required=2 * GIB,
                    margin=256 * MIB,
                ),
            ),
            requirement(
                "speech",
                accelerator_mode(
                    "speech-gpu",
                    required=4 * GIB,
                    margin=512 * MIB,
                    backends=(
                        "nvidia",
                    ),
                ),
            ),
        ),
    )

    assert value.complete is True

    phase = value.requirement

    assert phase is not None
    assert phase.workload_id == (
        "phase:runtime"
    )

    assert len(
        phase.modes
    ) == 1

    mode = phase.modes[0]

    assert (
        mode.required_memory_bytes
        == 6 * GIB
    )

    assert (
        mode.safety_margin_bytes
        == 768 * MIB
    )

    assert (
        mode.required_headroom_bytes
        == (
            6 * GIB
            + 768 * MIB
        )
    )

    assert mode.supported_backends == (
        "nvidia",
    )


def test_unconstrained_backend_behaves_as_wildcard():
    value = compose_concurrent_fitment(
        "phase:runtime",
        (
            requirement(
                "chat",
                accelerator_mode(
                    "chat-gpu",
                    required=2 * GIB,
                ),
            ),
            requirement(
                "speech",
                accelerator_mode(
                    "speech-gpu",
                    required=4 * GIB,
                    backends=(
                        "nvidia",
                        "future",
                    ),
                ),
            ),
        ),
    )

    mode = (
        value
        .requirement
        .modes[0]
    )

    assert mode.supported_backends == (
        "future",
        "nvidia",
    )


def test_constrained_backends_are_intersected():
    value = compose_concurrent_fitment(
        "phase:runtime",
        (
            requirement(
                "one",
                accelerator_mode(
                    "one-gpu",
                    required=GIB,
                    backends=(
                        "nvidia",
                        "future",
                    ),
                ),
            ),
            requirement(
                "two",
                accelerator_mode(
                    "two-gpu",
                    required=GIB,
                    backends=(
                        "nvidia",
                    ),
                ),
            ),
        ),
    )

    assert (
        value
        .requirement
        .modes[0]
        .supported_backends
        == (
            "nvidia",
        )
    )


def test_incompatible_accelerator_backends_are_not_guessed():
    value = compose_concurrent_fitment(
        "phase:runtime",
        (
            requirement(
                "one",
                accelerator_mode(
                    "one-gpu",
                    required=GIB,
                    backends=(
                        "nvidia",
                    ),
                ),
            ),
            requirement(
                "two",
                accelerator_mode(
                    "two-gpu",
                    required=GIB,
                    backends=(
                        "amd",
                    ),
                ),
            ),
        ),
    )

    assert value.requirement is None

    assert value.complete is False

    assert (
        value
        .unsupported_combination_count
        == 1
    )


def test_mixed_resource_combination_is_reported_unsupported():
    value = compose_concurrent_fitment(
        "phase:runtime",
        (
            requirement(
                "chat",
                accelerator_mode(
                    "chat-gpu",
                    required=GIB,
                ),
            ),
            requirement(
                "speech",
                ram_mode(
                    "speech-cpu",
                    required=2 * GIB,
                ),
            ),
        ),
    )

    assert value.requirement is None
    assert value.complete is False

    assert (
        value
        .unsupported_combination_count
        == 1
    )


def test_alternative_modes_compose_only_same_resource_scenarios():
    value = compose_concurrent_fitment(
        "phase:runtime",
        (
            requirement(
                "one",
                accelerator_mode(
                    "one-gpu",
                    required=GIB,
                ),
                ram_mode(
                    "one-cpu",
                    required=2 * GIB,
                ),
            ),
            requirement(
                "two",
                accelerator_mode(
                    "two-gpu",
                    required=3 * GIB,
                ),
                ram_mode(
                    "two-cpu",
                    required=4 * GIB,
                ),
            ),
        ),
    )

    assert value.complete is False

    assert (
        value
        .unsupported_combination_count
        == 2
    )

    phase = value.requirement

    assert phase is not None

    assert len(
        phase.modes
    ) == 2

    values = {
        mode.resource_kind: (
            mode.required_memory_bytes
        )
        for mode
        in phase.modes
    }

    assert values == {
        ACCELERATOR_MEMORY: (
            4 * GIB
        ),
        SYSTEM_RAM: (
            6 * GIB
        ),
    }


def test_composed_requirement_reuses_existing_fitment_advisor():
    composition = (
        compose_concurrent_fitment(
            "phase:runtime",
            (
                requirement(
                    "chat",
                    accelerator_mode(
                        "chat-gpu",
                        required=2 * GIB,
                    ),
                ),
                requirement(
                    "speech",
                    accelerator_mode(
                        "speech-gpu",
                        required=4 * GIB,
                        margin=512 * MIB,
                        backends=(
                            "nvidia",
                        ),
                    ),
                ),
            ),
        )
    )

    phase = composition.requirement

    hardware = LocalHardwareSnapshot(
        accelerators=(
            ComputeResourceSnapshot(
                resource_id=(
                    "nvidia:GPU-test"
                ),
                display_name="Test GPU",
                total_vram_bytes=(
                    8 * GIB
                ),
                used_vram_bytes=(
                    2 * GIB
                ),
                free_vram_bytes=(
                    6 * GIB
                ),
            ),
        ),
    )

    result = advise_workload_fitment(
        phase,
        hardware,
    )[0]

    assert (
        result.classification
        == CAPACITY_FIT_HEADROOM_LOW
    )

    hardware = LocalHardwareSnapshot(
        accelerators=(
            ComputeResourceSnapshot(
                resource_id=(
                    "nvidia:GPU-test"
                ),
                display_name="Test GPU",
                total_vram_bytes=(
                    8 * GIB
                ),
                used_vram_bytes=(
                    1536 * MIB
                ),
                free_vram_bytes=(
                    6656 * MIB
                ),
            ),
        ),
    )

    result = advise_workload_fitment(
        phase,
        hardware,
    )[0]

    assert (
        result.classification
        == FITS_NOW
    )
