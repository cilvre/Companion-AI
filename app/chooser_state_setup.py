"""Increment 3b split of app/companion_chooser.py: ChooserStateSetupMixin."""
from app.creator_voice_gpu import (
    DIRECTION_TO_DESIGN,
    DIRECTION_TO_RUNTIME,
    CreatorVoiceGpuSwapError,
)
from app.creator.voice_resolution import (
    CreatorVoiceSetupResolution,
)
from threading import Event, RLock, Thread


class ChooserStateSetupMixin:
    """Concern mixin split out of CompanionChooserState."""

    def defer_creator_voice(
        self,
    ):
        """
        Resolve Voice Setup as intentionally deferred.

        Deferred means the user chose "Not now". It is distinct from both
        unresolved Voice Setup and an affirmative no-voice choice.
        """

        resolution = (
            CreatorVoiceSetupResolution
            .deferred()
        )

        self._creator_state.resolve_voice_setup(
            resolution
        )

        self._maybe_start_creator_ready_greeting_generation()

        return resolution

    def choose_no_creator_voice(
        self,
    ):
        """
        Resolve Voice Setup with an affirmative no-speech choice.
        """

        resolution = (
            CreatorVoiceSetupResolution
            .no_voice()
        )

        self._creator_state.resolve_voice_setup(
            resolution
        )

        self._maybe_start_creator_ready_greeting_generation()

        return resolution

    def set_creator_voice_setup_flow(
        self,
        flow,
    ):
        result = (
            self._creator_state
            .set_voice_setup_flow(
                flow
            )
        )

        self._trigger_voice_setup_gpu_swap(flow)

        return result

    def _trigger_voice_setup_gpu_swap(
        self,
        flow,
    ):
        """
        Enter/exit GPU swap triggers for the Design subflow (T0/T2).

        Entering Design swaps the runtime speech service out and the
        VoiceDesign model in; leaving (hub, clone, or any other flow)
        swaps back. Swaps run on a daemon worker so the flow-set
        request returns immediately; stages surface process-locally.
        """

        if self._creator_voice_gpu_swap is None:
            return

        active = getattr(flow, "value", flow)

        if active == "design":
            self._spawn_gpu_swap(
                DIRECTION_TO_DESIGN,
                record_stages=True,
            )
            return

        self.creator_gpu_swap_back_if_needed()

    def creator_gpu_swap_back_if_needed(
        self,
    ):
        """Fire-and-forget swap-back when the marker says design resident."""

        if self._creator_voice_gpu_swap is None:
            return

        if not self._creator_voice_gpu_swap.is_design_resident():
            return

        self._spawn_gpu_swap(
            DIRECTION_TO_RUNTIME,
            record_stages=False,
        )

    def reconcile_creator_gpu_swap(
        self,
    ):
        """
        Startup reconciliation for a crash between swap and swap-back.

        Synchronous on purpose: it only does work when the durable
        marker is present, which means a previous process died with
        VoiceDesign resident. Blocks startup until the runtime speech
        service is back.
        """

        if self._creator_voice_gpu_swap is None:
            return False

        try:
            return self._creator_voice_gpu_swap.reconcile()
        except CreatorVoiceGpuSwapError:
            return False

    def _spawn_gpu_swap(
        self,
        direction,
        *,
        record_stages,
    ):
        coordinator = self._creator_voice_gpu_swap

        if record_stages:
            # Mark the swap in flight synchronously so the response
            # that triggered it already carries the banner state and
            # the browser keeps polling from the first render.
            self._creator_state.begin_voice_design_swap(
                direction
            )

        def run():
            failed = False

            try:
                coordinator.swap(
                    direction,
                    progress_callback=(
                        (
                            self._creator_state
                            .record_voice_design_stage
                        )
                        if record_stages
                        else None
                    ),
                )
            except (CreatorVoiceGpuSwapError, OSError):
                failed = True

            if record_stages:
                self._creator_state.end_voice_design_swap(
                    failed=failed
                )

        worker = Thread(
            target=run,
            name=f"creator-gpu-swap-{direction}",
            daemon=True,
        )

        worker.start()
