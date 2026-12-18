"""Increment 3b split of app/companion_chooser.py: ChooserStateDeliveryMixin."""
from app.creator.voice_identity import (
    CanonicalVoiceIdentity,
)
from app.creator.voice_canonicalization import (
    CreatorVoiceCanonicalAssetSource,
    CreatorVoiceCanonicalAssetSourceUnavailable,
    CreatorVoiceCanonicalAssetStager,
    CreatorVoiceCanonicalizationUnavailable,
)
from app.creator.voice_provisioning import (
    CreatorVoiceDeliveryProvisioner,
    CreatorVoiceDeliveryProvisioningRequest,
    CreatorVoiceDeliveryProvisioningResult,
    CreatorVoiceDeliveryProvisioningUnavailable,
)
from app.creator.voice_delivery import (
    CreatorVoiceDeliveryAttempt,
    CreatorVoiceDeliveryState,
    CreatorVoiceDeliveryStatus,
)
from app.creator_voice_gpu import (
    DIRECTION_TO_DESIGN,
    DIRECTION_TO_RUNTIME,
    CreatorVoiceGpuSwapError,
)
from app.creator.voice_resolution import (
    CreatorVoiceSetupResolution,
)
from threading import Event, RLock, Thread

from app.chooser_shared import (
    CompanionCreatorPersistenceError,
)


class ChooserStateDeliveryMixin:
    """Concern mixin split out of CompanionChooserState."""

    def _fail_creator_voice_delivery_worker(
        self,
        attempt,
        operation_id,
        error_message,
    ):
        """
        Settle one worker failure without allowing an obsolete worker to win.

        Persistence failures remain visible rather than being mistaken for a
        stale worker result.
        """

        try:
            self._creator_state.fail_voice_delivery(
                attempt,
                error_message,
                expected_operation_id=(
                    operation_id
                ),
            )
        except CompanionCreatorPersistenceError:
            raise
        except RuntimeError:
            # The creation session or delivery attempt changed while the
            # external request was in flight. Newer state is authoritative.
            return

    def _run_creator_voice_delivery(
        self,
        *,
        attempt,
        canonical_voice,
        operation_id,
        source,
        provisioner,
    ):
        """
        Provision one accepted canonical voice without holding Creator locks.

        The durable operation id provides provider-side idempotency. The
        process-local attempt token prevents an obsolete worker from settling
        into a newer Creator state.
        """

        # T1: accepting a voice leaves the Design subflow, so the GPU
        # swap back to the runtime speech service happens here, before
        # provisioning needs the service. Swap stages surface as
        # delivery stages (delivery is already PROVISIONING here).
        if (
            self._creator_voice_gpu_swap is not None
            and self._creator_voice_gpu_swap.is_design_resident()
        ):
            try:
                self._creator_voice_gpu_swap.swap(
                    DIRECTION_TO_RUNTIME,
                    progress_callback=(
                        lambda stage: (
                            self._creator_state
                            .record_voice_delivery_stage(
                                stage
                            )
                        )
                    ),
                )
            except (CreatorVoiceGpuSwapError, OSError):
                # Provisioning will fail with its own recoverable
                # error; the marker stays for reconciliation.
                pass

        set_progress = getattr(
            provisioner,
            "set_progress_callback",
            None,
        )

        if callable(set_progress):
            try:
                set_progress(
                    lambda stage: (
                        self._creator_state
                        .record_voice_delivery_stage(
                            stage,
                        )
                    )
                )
            except TypeError:
                set_progress = None

        try:
            canonical_asset = (
                source.load(
                    canonical_voice
                )
            )

            if (
                canonical_asset.identity
                != canonical_voice
            ):
                raise (
                    CreatorVoiceCanonicalAssetSourceUnavailable(
                        "Accepted canonical voice source "
                        "does not match Creator state"
                    )
                )

            request = (
                CreatorVoiceDeliveryProvisioningRequest(
                    canonical_asset=(
                        canonical_asset
                    ),
                    operation_id=(
                        operation_id
                    ),
                )
            )

            result = provisioner.provision(
                request
            )

            if not isinstance(
                result,
                CreatorVoiceDeliveryProvisioningResult,
            ):
                raise (
                    CreatorVoiceDeliveryProvisioningUnavailable(
                        "Voice delivery provisioner "
                        "returned an invalid result"
                    )
                )

            if (
                result.provider_id
                != attempt.provider_id
            ):
                raise (
                    CreatorVoiceDeliveryProvisioningUnavailable(
                        "Voice delivery provisioner "
                        "returned the wrong provider"
                    )
                )

        except (
            CreatorVoiceCanonicalAssetSourceUnavailable,
            CreatorVoiceDeliveryProvisioningUnavailable,
        ) as exc:
            message = str(
                exc
            ).strip()

            if callable(set_progress):
                try:
                    set_progress(None)
                except TypeError:
                    pass

            self._fail_creator_voice_delivery_worker(
                attempt,
                operation_id,
                (
                    message
                    or (
                        "Creator voice delivery "
                        "provisioning failed"
                    )
                ),
            )

            return

        except Exception:
            if callable(set_progress):
                try:
                    set_progress(None)
                except TypeError:
                    pass

            self._fail_creator_voice_delivery_worker(
                attempt,
                operation_id,
                (
                    "Creator voice delivery "
                    "provisioning failed"
                ),
            )

            return

        if callable(set_progress):
            try:
                set_progress(None)
            except TypeError:
                pass

        try:
            self._creator_state.complete_voice_delivery(
                attempt,
                result.voice_id,
                expected_operation_id=(
                    operation_id
                ),
            )
        except CompanionCreatorPersistenceError:
            raise
        except RuntimeError:
            # A later session/retry superseded this worker.
            return

        try:
            self._maybe_start_creator_ready_greeting_generation()
        except (
            CompanionCreatorPersistenceError,
            RuntimeError,
        ):
            # Voice delivery is already durably complete. Greeting generation
            # is a later transaction and must never roll delivery back.
            return

    def start_creator_voice_delivery(
        self,
    ):
        """
        Start hidden delivery provisioning for the accepted canonical voice.

        Durable PROVISIONING state is committed before the worker starts.
        External provider latency therefore never blocks the request thread or
        holds the Creator mutable-state lock.
        """

        provisioner = (
            self._creator_voice_delivery_provisioner
        )

        if provisioner is None:
            raise (
                CreatorVoiceDeliveryProvisioningUnavailable(
                    "Creator voice delivery "
                    "provisioning is not configured"
                )
            )

        source = (
            self._creator_voice_canonical_asset_source
        )

        if source is None:
            raise (
                CreatorVoiceDeliveryProvisioningUnavailable(
                    "Accepted canonical voice "
                    "source is not configured"
                )
            )

        resolution = (
            self._creator_state
            .voice_setup_resolution()
        )

        canonical_voice = (
            resolution.canonical_voice
        )

        if canonical_voice is None:
            raise RuntimeError(
                "Voice delivery requires an "
                "accepted canonical voice"
            )

        attempt = (
            self._creator_state
            .begin_voice_delivery(
                provisioner.provider_id
            )
        )

        live = (
            self._creator_state
            .voice_delivery_state()
        )

        if (
            live.status
            is not CreatorVoiceDeliveryStatus
            .PROVISIONING
            or live.provider_id
            != attempt.provider_id
            or live.attempt_number
            != attempt.attempt_number
            or live.operation_id
            is None
        ):
            raise RuntimeError(
                "Voice delivery start did not "
                "produce a current provisioning state"
            )

        worker = Thread(
            target=(
                self._run_creator_voice_delivery
            ),
            kwargs={
                "attempt": attempt,
                "canonical_voice": (
                    canonical_voice
                ),
                "operation_id": (
                    live.operation_id
                ),
                "source": source,
                "provisioner": provisioner,
            },
            name=(
                "creator-voice-delivery-"
                f"{attempt.provider_id}-"
                f"{attempt.attempt_number}"
            ),
            daemon=True,
        )

        try:
            worker.start()
        except Exception as exc:
            self._fail_creator_voice_delivery_worker(
                attempt,
                live.operation_id,
                (
                    "Creator voice delivery worker "
                    "could not be started"
                ),
            )

            raise (
                CreatorVoiceDeliveryProvisioningUnavailable(
                    "Creator voice delivery worker "
                    "could not be started"
                )
            ) from exc

        return attempt

    def accept_creator_voice_candidate(
        self,
        choice_id,
    ):
        """
        Accept one temporary generated candidate as this companion's canon.

        Browser-facing candidate ids remain opaque. Canonical identity is
        application-owned and takes the accepted companion display name;
        provider identity and provider candidate identity remain provenance
        only.

        This transition does not materialize runtime delivery assets or delete
        the temporary candidate artifact.
        """

        if (
            not isinstance(
                choice_id,
                str,
            )
            or not choice_id.strip()
        ):
            raise ValueError(
                "candidate_id is required"
            )

        review = (
            self._creator_state
            .review()
        )

        if review is None:
            raise RuntimeError(
                "Creator review is not ready"
            )

        current_resolution = (
            self._creator_state
            .voice_setup_resolution()
        )

        if current_resolution.resolved:
            raise RuntimeError(
                "Creator Voice Setup is already resolved"
            )

        choice_id = (
            choice_id.strip()
        )

        matches = [
            listing.candidate
            for (
                candidate_id,
                listing,
            )
            in (
                self
                ._creator_voice_candidate_choices()
            )
            if candidate_id == choice_id
        ]

        if not matches:
            raise KeyError(
                choice_id
            )

        if len(matches) != 1:
            raise ValueError(
                "Voice candidate acceptance "
                "choice is ambiguous"
            )

        canonical_voice = (
            CanonicalVoiceIdentity
            .accepted_candidate(
                matches[0],
                canonical_voice_id=(
                    review.display_name
                ),
            )
        )

        resolution = (
            CreatorVoiceSetupResolution
            .accepted(
                canonical_voice
            )
        )

        stager = (
            self
            ._creator_voice_canonical_asset_stager
        )

        if stager is None:
            raise (
                CreatorVoiceCanonicalizationUnavailable(
                    "Canonical voice acceptance "
                    "storage is not configured"
                )
            )

        staged = False

        try:
            stager.stage(
                canonical_voice
            )

            staged = True

            self._creator_state.resolve_voice_setup(
                resolution
            )

        except Exception:
            if staged:
                try:
                    stager.discard(
                        canonical_voice
                    )
                except Exception as rollback_exc:
                    raise (
                        CreatorVoiceCanonicalizationUnavailable(
                            "Canonical voice acceptance "
                            "failed and staged source "
                            "rollback also failed"
                        )
                    ) from rollback_exc

            raise

        # Canonical acceptance is already durable at this point.
        # Delivery is a separate transaction and must never participate in
        # staged-canonical rollback.
        if (
            self._creator_voice_delivery_provisioner
            is not None
        ):
            self.start_creator_voice_delivery()

        return resolution
