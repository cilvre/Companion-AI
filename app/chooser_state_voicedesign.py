"""Increment 3b split of app/companion_chooser.py: ChooserStateVoiceDesignMixin."""
from app.creator.voice_design import (
    CreatorVoiceDesignGenerator,
    CreatorVoiceDesignRequest,
    CreatorVoiceDesignResult,
    CreatorVoiceDesignUnavailable,
    DEFAULT_CREATOR_VOICE_DESIGN_TEXT,
)
from app.creator.voice_workspace import (
    CreatorVoiceSetupFlow,
    CreatorVoiceSetupWorkspace,
)
from threading import Event, RLock, Thread
import inspect


class ChooserStateVoiceDesignMixin:
    """Concern mixin split out of CompanionChooserState."""

    def start_creator_voice_design_generation(
        self,
        description,
    ):
        """
        Start an async VoiceDesign candidate generation batch.

        All validation happens synchronously so the POST response carries
        the same error semantics as the previous synchronous contract
        (409/503/400). The generation itself runs on a daemon worker;
        progress surfaces process-locally through voice_setup.generation
        and the browser polls, mirroring the GPU swap precedent.
        """

        variant_total = getattr(
            self._creator_voice_design_generator,
            "variants_per_generation",
            1,
        )

        # Validate synchronously (raises like the sync path did) and
        # mark generation in flight before returning so the triggering
        # response already carries the generating state and the browser
        # polls from the first render.
        request = (
            self._validate_creator_voice_design_request(
                description
            )
        )

        snapshot = (
            self._creator_state
            .begin_voice_design_generation(
                variant_total
            )
        )

        def run():
            try:
                self._run_creator_voice_design_generation(
                    request
                )
            except CreatorVoiceDesignUnavailable as exc:
                self._creator_state.end_voice_design_generation(
                    failed=True,
                    error=exc,
                )
            except Exception as exc:
                self._creator_state.end_voice_design_generation(
                    failed=True,
                    error=exc,
                )

        worker = Thread(
            target=run,
            name="creator-voice-design-generation",
            daemon=True,
        )

        worker.start()

        return snapshot

    def _validate_creator_voice_design_request(
        self,
        description,
    ):
        """
        Run every synchronous precondition of candidate generation.

        Mirrors generate_creator_voice_candidates' validation block so a
        bad request fails the POST, not the background worker. Returns
        the constructed request (construction enforces the description
        length limit as a synchronous 400).
        """

        session = (
            self._creator_state
            .session()
        )

        review = (
            self._creator_state
            .review()
        )

        if (
            session is None
            or review is None
            or session.current_stage.id
            != "voice_setup"
        ):
            raise RuntimeError(
                "Creator Voice Design is not ready"
            )

        workspace = (
            self._creator_state
            .voice_setup_workspace()
        )

        if (
            workspace.active_flow
            is not CreatorVoiceSetupFlow.DESIGN
        ):
            raise RuntimeError(
                "Creator Voice Design flow "
                "is not active"
            )

        resolution = (
            self._creator_state
            .voice_setup_resolution()
        )

        if resolution.resolved:
            raise RuntimeError(
                "Creator Voice Setup is already "
                "resolved"
            )

        if (
            self._creator_voice_design_generator
            is None
        ):
            raise CreatorVoiceDesignUnavailable(
                "Creator Voice Design is "
                "not configured"
            )

        if (
            not isinstance(description, str)
            or not description.strip()
        ):
            raise ValueError(
                "description is required"
            )

        return CreatorVoiceDesignRequest(
            description=description,
            preview_text=(
                DEFAULT_CREATOR_VOICE_DESIGN_TEXT
            ),
            language="English",
        )

    def _run_creator_voice_design_generation(
        self,
        request,
    ):
        """Run the generation batch on the worker and settle its state."""

        generator = (
            self._creator_voice_design_generator
        )

        def on_variant(index, total):
            self._creator_state.record_voice_design_variant(
                index,
                total,
            )

        try:
            if self._generator_supports_progress(
                generator
            ):
                result = generator.generate_candidates(
                    request,
                    progress_callback=on_variant,
                )
            else:
                result = generator.generate_candidates(
                    request
                )
        except CreatorVoiceDesignUnavailable:
            raise
        except Exception as exc:
            raise CreatorVoiceDesignUnavailable(
                "Creator Voice Design failed"
            ) from exc

        if not isinstance(
            result,
            CreatorVoiceDesignResult,
        ):
            raise CreatorVoiceDesignUnavailable(
                "Creator Voice Design generator "
                "returned an invalid result"
            )

        # Keep generation and later listing/audition on one
        # authoritative temporary inventory, like the sync path did.
        published_ids = {
            candidate["id"]
            for candidate
            in (
                self
                .serialized_creator_voice_candidates()
            )
        }

        generated_ids = {
            self._creator_voice_candidate_choice_id(
                listing
            )
            for listing
            in result.candidates
        }

        if not (
            generated_ids <= published_ids
        ):
            raise CreatorVoiceDesignUnavailable(
                "Generated voice candidates are "
                "not available for audition"
            )

        self._creator_state.end_voice_design_generation(
            failed_variants=getattr(
                result,
                "failed_variants",
                0,
            ),
        )

    @staticmethod
    def _generator_supports_progress(
        generator,
    ):
        """Detect the optional progress_callback capability."""

        try:
            signature = inspect.signature(
                generator.generate_candidates
            )
        except (TypeError, ValueError):
            return False

        return (
            "progress_callback"
            in signature.parameters
        )
