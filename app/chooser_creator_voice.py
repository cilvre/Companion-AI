"""Increment 3a split of app/companion_chooser.py: ChooserCreatorVoiceMixin."""
from app.creator.voice_delivery import (
    CreatorVoiceDeliveryAttempt,
    CreatorVoiceDeliveryState,
    CreatorVoiceDeliveryStatus,
)
from app.creator.voice_workspace import (
    CreatorVoiceSetupFlow,
    CreatorVoiceSetupWorkspace,
)
from app.creator.voice_resolution import (
    CreatorVoiceSetupResolution,
)
from uuid import uuid4

from app.chooser_shared import (
    CompanionCreatorPersistenceError,
)


class ChooserCreatorVoiceMixin:
    """Concern mixin split out of CompanionCreatorWebState."""

    def voice_setup_workspace(
        self,
    ):
        with self._lock:
            return (
                self
                ._voice_setup_workspace
            )

    def voice_setup_resolution(
        self,
    ):
        with self._lock:
            return (
                self
                ._voice_setup_resolution
            )

    def voice_delivery_state(
        self,
    ):
        with self._lock:
            return self._voice_delivery_state

    def _require_voice_setup_locked(
        self,
    ):
        if self._review is None:
            raise RuntimeError(
                "Companion review is not ready"
            )

        if (
            self._session is None
            or self._session.current_stage.id
            != "voice_setup"
        ):
            raise RuntimeError(
                "Creator voice setup is not ready"
            )

    def set_voice_setup_flow(
        self,
        flow,
    ):
        with self._lock:
            self._require_voice_setup_locked()

            if flow is not None:
                try:
                    flow = (
                        CreatorVoiceSetupFlow(
                            flow
                        )
                    )
                except (
                    TypeError,
                    ValueError,
                ) as exc:
                    raise ValueError(
                        "flow must be design, "
                        "clone, or null"
                    ) from exc

            if flow is not CreatorVoiceSetupFlow.DESIGN:
                # Leaving the Design subflow abandons any in-flight
                # generation from the browser's point of view; the worker
                # settles into the candidate store but the UI state is
                # cleared so a later visit starts clean.
                self._voice_design_generation = None

            self._voice_setup_workspace = (
                CreatorVoiceSetupWorkspace(
                    active_flow=flow,
                    clone=(
                        self
                        ._voice_setup_workspace
                        .clone
                    ),
                )
            )

            self._autosave_locked()

            return (
                self
                ._voice_setup_workspace
            )

    def resolve_voice_setup(
        self,
        resolution,
    ):
        if not isinstance(
            resolution,
            CreatorVoiceSetupResolution,
        ):
            raise TypeError(
                "resolution must be a "
                "CreatorVoiceSetupResolution"
            )

        if not resolution.resolved:
            raise ValueError(
                "Voice Setup resolution must "
                "be resolved"
            )

        with self._lock:
            self._require_voice_setup_locked()

            if (
                self._voice_delivery_state.started
                and resolution
                != self._voice_setup_resolution
            ):
                raise RuntimeError(
                    "Voice Setup resolution cannot "
                    "change after delivery provisioning "
                    "has started"
                )

            previous_resolution = (
                self._voice_setup_resolution
            )

            self._voice_setup_resolution = (
                resolution
            )

            saved = self._autosave_locked()

            if (
                self._draft_store is not None
                and saved is None
            ):
                self._voice_setup_resolution = (
                    previous_resolution
                )

                raise CompanionCreatorPersistenceError(
                    "Could not durably save "
                    "Voice Setup resolution"
                )

            return (
                self
                ._voice_setup_resolution
            )

    def _save_voice_delivery_transition_locked(
        self,
        next_state,
        *,
        failure_message,
    ):
        if not isinstance(
            next_state,
            CreatorVoiceDeliveryState,
        ):
            raise TypeError(
                "next_state must be a "
                "CreatorVoiceDeliveryState"
            )

        previous_state = (
            self._voice_delivery_state
        )
        previous_stage = (
            self._voice_delivery_stage
        )

        self._voice_delivery_state = (
            next_state
        )

        if next_state.status is not (
            CreatorVoiceDeliveryStatus
            .PROVISIONING
        ):
            self._voice_delivery_stage = None

        saved = self._autosave_locked()

        if (
            self._draft_store is not None
            and saved is None
        ):
            self._voice_delivery_state = (
                previous_state
            )
            self._voice_delivery_stage = (
                previous_stage
            )

            raise CompanionCreatorPersistenceError(
                failure_message
            )

        return self._voice_delivery_state

    def _require_current_voice_delivery_attempt_locked(
        self,
        attempt,
        *,
        expected_operation_id=None,
    ):
        if not isinstance(
            attempt,
            CreatorVoiceDeliveryAttempt,
        ):
            raise TypeError(
                "attempt must be a "
                "CreatorVoiceDeliveryAttempt"
            )

        current = (
            self._voice_delivery_state
        )

        if (
            current.status
            is not CreatorVoiceDeliveryStatus
            .PROVISIONING
        ):
            raise RuntimeError(
                "Voice delivery provisioning "
                "is not in progress"
            )

        if (
            current.provider_id
            != attempt.provider_id
            or current.attempt_number
            != attempt.attempt_number
            or (
                expected_operation_id
                is not None
                and current.operation_id
                != expected_operation_id
            )
        ):
            raise RuntimeError(
                "Voice delivery attempt "
                "has been superseded"
            )

        return current

    def begin_voice_delivery(
        self,
        provider_id,
    ):
        """
        Start or retry one provider-neutral delivery attempt.

        Returns an immutable process-local attempt token. Only that exact
        attempt may later record success or failure.

        This only records durable Creator state. It does not call, start,
        stop, load, unload, or otherwise manage any external provider.
        """

        with self._lock:
            self._require_voice_setup_locked()

            if not (
                self._voice_setup_resolution
                .has_voice
            ):
                raise RuntimeError(
                    "Voice delivery requires an "
                    "accepted canonical voice"
                )

            current = (
                self._voice_delivery_state
            )

            if (
                current.status
                is CreatorVoiceDeliveryStatus
                .PROVISIONING
            ):
                raise RuntimeError(
                    "Voice delivery provisioning "
                    "is already in progress"
                )

            if current.ready:
                raise RuntimeError(
                    "Voice delivery is already ready"
                )

            next_attempt_number = (
                current.attempt_number
                + 1
            )

            candidate = (
                CreatorVoiceDeliveryState
                .provisioning(
                    provider_id,
                    operation_id=str(
                        uuid4()
                    ),
                    attempt_number=(
                        next_attempt_number
                    ),
                )
            )

            if (
                current.retryable
                and current.provider_id
                == candidate.provider_id
            ):
                next_state = (
                    CreatorVoiceDeliveryState
                    .provisioning(
                        candidate.provider_id,
                        operation_id=(
                            current.operation_id
                        ),
                        attempt_number=(
                            next_attempt_number
                        ),
                    )
                )

            else:
                next_state = candidate

            live = (
                self
                ._save_voice_delivery_transition_locked(
                    next_state,
                    failure_message=(
                        "Could not durably start "
                        "voice delivery provisioning"
                    ),
                )
            )

            return CreatorVoiceDeliveryAttempt(
                provider_id=(
                    live.provider_id
                ),
                attempt_number=(
                    live.attempt_number
                ),
            )

    def fail_voice_delivery(
        self,
        attempt,
        error_message,
        *,
        expected_operation_id=None,
    ):
        """
        Record failure only for the exact active delivery attempt.
        """

        with self._lock:
            self._require_voice_setup_locked()

            current = (
                self
                ._require_current_voice_delivery_attempt_locked(
                    attempt,
                    expected_operation_id=(
                        expected_operation_id
                    ),
                )
            )

            next_state = (
                CreatorVoiceDeliveryState
                .failed(
                    current.provider_id,
                    operation_id=(
                        current.operation_id
                    ),
                    attempt_number=(
                        current.attempt_number
                    ),
                    error_message=(
                        error_message
                    ),
                )
            )

            return (
                self
                ._save_voice_delivery_transition_locked(
                    next_state,
                    failure_message=(
                        "Could not durably save "
                        "voice delivery failure"
                    ),
                )
            )

    def record_voice_delivery_stage(
        self,
        stage,
    ):
        """
        Record the current in-flight extraction stage for the browser.

        Only meaningful while delivery is PROVISIONING; any other time the
        stage is ignored. Never persisted and never affects the durable
        delivery outcome.
        """

        with self._lock:
            if (
                self._voice_delivery_state.status
                is not CreatorVoiceDeliveryStatus
                .PROVISIONING
            ):
                return

            if not isinstance(stage, str) or not stage:
                return

            self._voice_delivery_stage = stage

    def begin_voice_design_swap(
        self,
        direction,
    ):
        """Mark a VoiceDesign GPU swap as in flight for the browser."""

        with self._lock:
            self._voice_design_swap = {
                "direction": direction,
                "stage": None,
                "failed": False,
            }

    def record_voice_design_stage(
        self,
        stage,
    ):
        """Record the current VoiceDesign GPU swap stage (process-local)."""

        with self._lock:
            if self._voice_design_swap is None:
                return

            if not isinstance(stage, str) or not stage:
                return

            self._voice_design_swap = {
                **self._voice_design_swap,
                "stage": stage,
            }

    def end_voice_design_swap(
        self,
        *,
        failed=False,
    ):
        """Clear the in-flight swap marker; failures linger for the UI."""

        with self._lock:
            if self._voice_design_swap is None:
                return

            if failed:
                self._voice_design_swap = {
                    **self._voice_design_swap,
                    "failed": True,
                    "stage": None,
                }
            else:
                self._voice_design_swap = None

    def begin_voice_design_generation(
        self,
        variant_total,
    ):
        """Mark VoiceDesign candidate generation as in flight."""

        with self._lock:
            snapshot = {
                "status": "generating",
                "variant_index": 0,
                "variant_total": int(variant_total),
                "failed_variants": 0,
                "error": None,
            }
            self._voice_design_generation = dict(snapshot)

        return dict(snapshot)

    def record_voice_design_variant(
        self,
        variant_index,
        variant_total,
    ):
        """Record which variant of the batch is being generated."""

        with self._lock:
            if self._voice_design_generation is None:
                return

            self._voice_design_generation = {
                **self._voice_design_generation,
                "variant_index": int(variant_index),
                "variant_total": int(variant_total),
            }

    def end_voice_design_generation(
        self,
        *,
        failed=False,
        error=None,
        failed_variants=0,
    ):
        """
        Settle a VoiceDesign generation batch.

        Success clears the state (the candidates themselves are the
        success signal). Failure lingers so the browser can render a
        retryable error instead of silently showing a stale list.
        """

        with self._lock:
            if self._voice_design_generation is None:
                return

            if failed:
                self._voice_design_generation = {
                    **self._voice_design_generation,
                    "status": "failed",
                    "error": (
                        str(error)
                        if error is not None
                        else None
                    ),
                    "failed_variants": int(failed_variants),
                }
            else:
                self._voice_design_generation = None

    def clear_voice_design_generation(
        self,
    ):
        """Drop any generation state (subflow left mid-generation)."""

        with self._lock:
            self._voice_design_generation = None

    def complete_voice_delivery(
        self,
        attempt,
        voice_id,
        *,
        expected_operation_id=None,
    ):
        """
        Record a result only for the exact active delivery attempt.
        """

        with self._lock:
            self._require_voice_setup_locked()

            current = (
                self
                ._require_current_voice_delivery_attempt_locked(
                    attempt,
                    expected_operation_id=(
                        expected_operation_id
                    ),
                )
            )

            next_state = (
                CreatorVoiceDeliveryState
                .provisioned(
                    current.provider_id,
                    voice_id,
                    operation_id=(
                        current.operation_id
                    ),
                    attempt_number=(
                        current.attempt_number
                    ),
                )
            )

            return (
                self
                ._save_voice_delivery_transition_locked(
                    next_state,
                    failure_message=(
                        "Could not durably save "
                        "voice delivery result"
                    ),
                )
            )

    def set_voice_design_limits(
        self,
        *,
        variants_per_generation,
        cull_threshold,
    ):
        """Publish batch-size and inventory-cap limits to the browser."""

        with self._lock:
            self._voice_design_limits = {
                "variants_per_generation": int(
                    variants_per_generation
                ),
                "cull_threshold": int(cull_threshold),
            }

    def _serialize_voice_setup_locked(
        self,
    ):
        resolution = (
            self
            ._voice_setup_resolution
        )

        return {
            "workspace": (
                self
                ._voice_setup_workspace
                .to_mapping()
            ),
            "resolution": {
                "resolved": (
                    resolution.resolved
                ),
                "has_voice": (
                    resolution.has_voice
                ),
                "disposition": (
                    resolution
                    .disposition
                    .value
                    if resolution
                    .disposition
                    is not None
                    else None
                ),
            },
            "gpu_swap": (
                dict(self._voice_design_swap)
                if self._voice_design_swap is not None
                else None
            ),
            "generation": (
                dict(self._voice_design_generation)
                if self._voice_design_generation is not None
                else None
            ),
            "generation_limits": (
                dict(self._voice_design_limits)
                if self._voice_design_limits is not None
                else None
            ),
            "delivery": (
                {
                    **self
                    ._voice_delivery_state
                    .to_public_mapping(),
                    "stage": (
                        self._voice_delivery_stage
                        if (
                            self._voice_delivery_state
                            .status
                            is CreatorVoiceDeliveryStatus
                            .PROVISIONING
                        )
                        else None
                    ),
                }
            ),
        }
