import pytest

from app.compute_resources import (
    ComputeResourceSnapshot,
)
from app.creator.resource_lifecycle import (
    VoiceWorkloadRequirement,
    plan_creator_resource_handoff,
)


GIB = 1024 * 1024 * 1024


def snapshot(
    *,
    resource_id="nvidia:gpu-a",
    total=8 * GIB,
    used=4 * GIB,
    free=4 * GIB,
):
    return ComputeResourceSnapshot(
        resource_id=resource_id,
        display_name="Test GPU",
        total_vram_bytes=total,
        used_vram_bytes=used,
        free_vram_bytes=free,
    )


def workload(
    *,
    resource_id="nvidia:gpu-a",
    required=3 * GIB,
    margin=512 * 1024 * 1024,
):
    return VoiceWorkloadRequirement(
        resource_id=resource_id,
        required_vram_bytes=required,
        safety_margin_bytes=margin,
    )


def test_different_compute_resource_retains_creator_model():
    plan = plan_creator_resource_handoff(
        creator_resource_id=(
            "nvidia:gpu-a"
        ),
        voice_workload=workload(
            resource_id=(
                "nvidia:gpu-b"
            ),
            required=7 * GIB,
        ),
        resource_snapshot=snapshot(
            free=256 * 1024 * 1024,
        ),
    )

    assert (
        plan.release_creator_resources
        is False
    )

    assert (
        plan.reason
        == "different_compute_resource"
    )


def test_same_gpu_with_headroom_retains_creator_model():
    plan = plan_creator_resource_handoff(
        creator_resource_id=(
            "nvidia:gpu-a"
        ),
        voice_workload=workload(
            required=3 * GIB,
            margin=512 * 1024 * 1024,
        ),
        resource_snapshot=snapshot(
            free=4 * GIB,
        ),
    )

    assert (
        plan.release_creator_resources
        is False
    )

    assert (
        plan.reason
        == "sufficient_headroom"
    )


def test_same_gpu_without_headroom_releases_creator_model():
    plan = plan_creator_resource_handoff(
        creator_resource_id=(
            "nvidia:gpu-a"
        ),
        voice_workload=workload(
            required=4 * GIB,
            margin=512 * 1024 * 1024,
        ),
        resource_snapshot=snapshot(
            free=4 * GIB,
        ),
    )

    assert (
        plan.release_creator_resources
        is True
    )

    assert (
        plan.reason
        == "insufficient_headroom"
    )


def test_exact_required_headroom_is_allowed():
    plan = plan_creator_resource_handoff(
        creator_resource_id=(
            "nvidia:gpu-a"
        ),
        voice_workload=workload(
            required=3 * GIB,
            margin=1 * GIB,
        ),
        resource_snapshot=snapshot(
            free=4 * GIB,
        ),
    )

    assert (
        plan.release_creator_resources
        is False
    )


def test_missing_same_gpu_telemetry_releases_conservatively():
    plan = plan_creator_resource_handoff(
        creator_resource_id=(
            "nvidia:gpu-a"
        ),
        voice_workload=workload(),
        resource_snapshot=None,
    )

    assert (
        plan.release_creator_resources
        is True
    )

    assert (
        plan.reason
        == "telemetry_unavailable"
    )


def test_wrong_gpu_snapshot_is_not_used_as_headroom():
    plan = plan_creator_resource_handoff(
        creator_resource_id=(
            "nvidia:gpu-a"
        ),
        voice_workload=workload(),
        resource_snapshot=snapshot(
            resource_id=(
                "nvidia:gpu-b"
            ),
            free=8 * GIB,
            used=0,
        ),
    )

    assert (
        plan.release_creator_resources
        is True
    )

    assert (
        plan.available_vram_bytes
        is None
    )


def test_workload_rejects_negative_memory():
    with pytest.raises(
        ValueError,
        match="must not be negative",
    ):
        VoiceWorkloadRequirement(
            resource_id=(
                "nvidia:gpu-a"
            ),
            required_vram_bytes=-1,
        )
