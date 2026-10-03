from dataclasses import dataclass
from typing import (
    Protocol,
    runtime_checkable,
)

from app.compute_resources import (
    ComputeResourceSnapshot,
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
class VoiceWorkloadRequirement:
    """
    Estimated incremental GPU requirement for one voice-provider phase.

    Providers describe their own workloads. Qwen VoiceDesign, Qwen
    provisioning, Qwen runtime synthesis, AllTalk, or another provider
    can therefore publish different requirements without putting
    provider-specific model names into the creator domain.
    """

    resource_id: str
    required_vram_bytes: int
    safety_margin_bytes: int = 0

    def __post_init__(
        self,
    ):
        object.__setattr__(
            self,
            "resource_id",
            _required_text(
                self.resource_id,
                field_name="resource_id",
            ),
        )

        for field_name in (
            "required_vram_bytes",
            "safety_margin_bytes",
        ):
            value = getattr(
                self,
                field_name,
            )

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


@dataclass(frozen=True)
class CreatorResourceHandoffPlan:
    release_creator_resources: bool
    reason: str
    available_vram_bytes: int | None
    required_vram_bytes: int
    safety_margin_bytes: int


def plan_creator_resource_handoff(
    *,
    creator_resource_id,
    voice_workload,
    resource_snapshot,
):
    """
    Decide whether the resident creator model must yield GPU space.

    A different compute resource never benefits from unloading the creator
    model. On the same GPU, current free VRAM is compared with the upcoming
    workload plus its safety margin.

    If the provider says it shares the creator GPU but telemetry for that
    GPU is unavailable, a managed lifecycle fails conservatively toward
    release rather than risking an out-of-memory failure.

    This function plans only. It never loads or unloads a model.
    """

    creator_resource_id = (
        _required_text(
            creator_resource_id,
            field_name=(
                "creator_resource_id"
            ),
        )
    )

    if not isinstance(
        voice_workload,
        VoiceWorkloadRequirement,
    ):
        raise TypeError(
            "voice_workload must be a "
            "VoiceWorkloadRequirement"
        )

    if (
        resource_snapshot is not None
        and not isinstance(
            resource_snapshot,
            ComputeResourceSnapshot,
        )
    ):
        raise TypeError(
            "resource_snapshot must be a "
            "ComputeResourceSnapshot or None"
        )

    if (
        voice_workload.resource_id
        != creator_resource_id
    ):
        return CreatorResourceHandoffPlan(
            release_creator_resources=False,
            reason=(
                "different_compute_resource"
            ),
            available_vram_bytes=(
                resource_snapshot.free_vram_bytes
                if (
                    resource_snapshot
                    is not None
                    and resource_snapshot.resource_id
                    == creator_resource_id
                )
                else None
            ),
            required_vram_bytes=(
                voice_workload
                .required_vram_bytes
            ),
            safety_margin_bytes=(
                voice_workload
                .safety_margin_bytes
            ),
        )

    if (
        resource_snapshot is None
        or resource_snapshot.resource_id
        != creator_resource_id
    ):
        return CreatorResourceHandoffPlan(
            release_creator_resources=True,
            reason="telemetry_unavailable",
            available_vram_bytes=None,
            required_vram_bytes=(
                voice_workload
                .required_vram_bytes
            ),
            safety_margin_bytes=(
                voice_workload
                .safety_margin_bytes
            ),
        )

    required_headroom = (
        voice_workload
        .required_vram_bytes
        + voice_workload
        .safety_margin_bytes
    )

    release = (
        resource_snapshot
        .free_vram_bytes
        < required_headroom
    )

    return CreatorResourceHandoffPlan(
        release_creator_resources=release,
        reason=(
            "insufficient_headroom"
            if release
            else "sufficient_headroom"
        ),
        available_vram_bytes=(
            resource_snapshot
            .free_vram_bytes
        ),
        required_vram_bytes=(
            voice_workload
            .required_vram_bytes
        ),
        safety_margin_bytes=(
            voice_workload
            .safety_margin_bytes
        ),
    )


@runtime_checkable
class CreatorResourceLifecycle(
    Protocol,
):
    """
    Explicitly authorized lifecycle for creator-only resources.

    Supplying this dependency means Companion AI is allowed to manage
    those resources. Omitting it means the backend is externally managed
    and must never be started, stopped, loaded, or unloaded implicitly.

    A concrete lifecycle may use plan_creator_resource_handoff() together
    with provider-declared workload requirements and current GPU telemetry.

    Implementations must make all operations idempotent.
    """

    def ensure_creator_resources(
        self,
    ) -> None:
        """
        Ensure resources required for creator synthesis are available.
        """
        ...

    def should_release_creator_resources(
        self,
    ) -> bool:
        """
        Return whether the next voice workload requires creator release.
        """
        ...

    def release_creator_resources(
        self,
    ) -> None:
        """
        Release creator-only resources when the plan requires it.
        """
        ...
