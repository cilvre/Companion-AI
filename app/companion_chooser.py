from app.application_settings import (
    APPLICATION_SETTINGS,
)
from app.model_catalog import (
    ModelCatalogUnavailable,
)
from app.settings_scope import (
    blocked_preflight_application_settings,
    preflight_application_settings_payload,
)
from app.resource_fitment import (
    LocalHardwareSnapshot,
    accelerator_backend,
)
from app.system_fitment import (
    build_system_fitment_recommendations,
)
from app.speech_provider_catalog import (
    SpeechProviderCatalogUnavailable,
)

from dataclasses import asdict, dataclass
import json
import mimetypes
from hashlib import sha256
from pathlib import Path
import inspect
from threading import Event, RLock, Thread

from app.creator_voice_gpu import (
    DIRECTION_TO_DESIGN,
    DIRECTION_TO_RUNTIME,
    CreatorVoiceGpuSwapError,
)
from urllib.parse import parse_qs, urlparse

from datetime import (
    datetime,
    timezone,
)
from uuid import uuid4

from app.speech_provider import (
    RuntimeSpeechProviderUnavailable,
    SpeechSynthesisRequest,
    resolve_runtime_speech_provider,
)
from app.runtime_conversation import (
    RuntimeConversationStore,
)
from app.speech_artifacts import (
    SpeechArtifactStore,
    SpeechProvenance,
)
from app.speech_text import (
    prepare_text_for_speech,
)

from app.companion import CompanionProfile, load_companion
from app.companion_deletion import CompanionTrash
from app.companion_creation import (
    CompanionCreationConflict,
    create_companion,
)
from app.creator.finalize import (
    finalize_creation_review,
)
from app.creator.creator_draft import (
    CreatorDraft,
)
from app.creator.creator_draft_storage import (
    CreatorDraftStorageError,
    CreatorDraftStore,
)
from app.creator.catalog import (
    DEFAULT_CREATOR_QUESTIONNAIRE,
)
from app.creator.flow import (
    DEFAULT_CREATION_STAGES,
    QUESTIONNAIRE_STAGE_IDS,
)
from app.creator.resource_lifecycle import (
    CreatorResourceLifecycle,
)
from app.creator.voice_candidates import (
    CreatorVoiceCandidateListing,
    CreatorVoiceCandidateSource,
    CreatorVoiceCandidateSourceUnavailable,
)
from app.creator.voice_canonicalization import (
    CreatorVoiceCanonicalAssetSource,
    CreatorVoiceCanonicalAssetSourceUnavailable,
    CreatorVoiceCanonicalAssetStager,
    CreatorVoiceCanonicalizationUnavailable,
)
from app.creator.voice_delivery import (
    CreatorVoiceDeliveryAttempt,
    CreatorVoiceDeliveryState,
    CreatorVoiceDeliveryStatus,
)
from app.creator.voice_provisioning import (
    CreatorVoiceDeliveryProvisioner,
    CreatorVoiceDeliveryProvisioningRequest,
    CreatorVoiceDeliveryProvisioningResult,
    CreatorVoiceDeliveryProvisioningUnavailable,
)
from app.creator.voice_identity import (
    CanonicalVoiceIdentity,
)
from app.creator.voice_candidate_storage import (
    VOICE_CANDIDATE_CULL_THRESHOLD,
)
from app.creator.voice_design import (
    CreatorVoiceDesignGenerator,
    CreatorVoiceDesignRequest,
    CreatorVoiceDesignResult,
    CreatorVoiceDesignUnavailable,
    DEFAULT_CREATOR_VOICE_DESIGN_TEXT,
)
from app.creator.section_revision import (
    SectionInputSnapshot,
    confirm_section_revision,
)
from app.creator.section_review import (
    build_section_review,
    restore_section_review,
)
from app.creator.section_synthesis import (
    SectionSynthesisState,
    complete_section_synthesis_task,
    execute_section_synthesis_task,
    fail_section_synthesis_task,
    plan_confirmed_section,
    retry_synthesis_output as plan_retry_synthesis_output,
)
from app.creator.synthesis import (
    SectionSynthesisBackend,
    SynthesisReadiness,
    SynthesisReadinessBackend,
)
from app.creator.ready_greeting import (
    ReadyGreetingGenerator,
    ReadyGreetingRequest,
    ReadyGreetingResult,
)
from app.creator.ready_greeting_state import (
    CreatorReadyGreetingAttempt,
    CreatorReadyGreetingState,
    CreatorReadyGreetingStatus,
)
from app.creator.voice_resolution import (
    CreatorVoiceSetupResolution,
)
from app.creator.voice_workspace import (
    CreatorVoiceSetupFlow,
    CreatorVoiceSetupWorkspace,
)
from app.creator.voice_audition import (
    CreatorVoiceAuditionRequest,
    CreatorVoiceAuditionResult,
    CreatorVoiceAuditioner,
    CreatorVoiceAuditionUnavailable,
    DEFAULT_CREATOR_VOICE_AUDITION_TEXT,
)
from app.creator.session import (
    CreationSession,
)
from app.paths import PROJECT_ROOT



from app.chooser_shared import (
    BootstrapModelInfo,
    CREATOR_STAGE_TITLES,
    CompanionCreatorPersistenceError,
    CompanionCreatorProgressionBlocked,
    CompanionCreatorSynthesisUnavailable,
    CompanionModelUnavailable,
    MAX_CONSECUTIVE_SYNTHESIS_FAILURES,
    MAX_REQUEST_BYTES,
    WEB_ROOT,
    _serialize_creator_question,
    _serialize_synthesis_readiness,
)

from app.chooser_creator_resources import ChooserCreatorResourcesMixin
from app.chooser_creator_flow import ChooserCreatorFlowMixin
from app.chooser_creator_synthesis import ChooserCreatorSynthesisMixin
from app.chooser_creator_greeting import ChooserCreatorGreetingMixin
from app.chooser_creator_voice import ChooserCreatorVoiceMixin


class CompanionCreatorWebState(
    ChooserCreatorResourcesMixin,
    ChooserCreatorFlowMixin,
    ChooserCreatorSynthesisMixin,
    ChooserCreatorGreetingMixin,
    ChooserCreatorVoiceMixin,
):
    """
    Bootstrap-safe browser creator state.

    Questionnaire navigation, confirmed section revisions, and synthesized
    artifact state remain separate. Starting again replaces all three with
    a fresh creation attempt.
    """

    def __init__(
        self,
        synthesis_backend=None,
        draft_store=None,
        resource_lifecycle=None,
    ):
        if (
            synthesis_backend is not None
            and (
                not isinstance(
                    synthesis_backend,
                    SynthesisReadinessBackend,
                )
                or not isinstance(
                    synthesis_backend,
                    SectionSynthesisBackend,
                )
            )
        ):
            raise TypeError(
                "synthesis_backend must implement "
                "SynthesisReadinessBackend and "
                "SectionSynthesisBackend"
            )

        if (
            draft_store is not None
            and not isinstance(
                draft_store,
                CreatorDraftStore,
            )
        ):
            raise TypeError(
                "draft_store must be a "
                "CreatorDraftStore or None"
            )

        if (
            resource_lifecycle is not None
            and not isinstance(
                resource_lifecycle,
                CreatorResourceLifecycle,
            )
        ):
            raise TypeError(
                "resource_lifecycle must implement "
                "CreatorResourceLifecycle or be None"
            )

        self._lock = RLock()
        self._synthesis_backend = (
            synthesis_backend
        )
        self._draft_store = draft_store
        self._resource_lifecycle = (
            resource_lifecycle
        )

        self._draft_id = None
        self._draft_created_at = None
        self._draft_last_saved_at = None
        self._draft_save_error = None
        self._session = None
        self._revisions = {}
        self._synthesis_state = None
        self._session_token = None
        self._consecutive_synthesis_failures = 0
        self._review = None
        self._voice_setup_workspace = (
            CreatorVoiceSetupWorkspace()
        )
        self._voice_setup_resolution = (
            CreatorVoiceSetupResolution()
        )
        self._voice_delivery_state = (
            CreatorVoiceDeliveryState()
        )
        # Process-local extraction progress stage for the in-flight
        # provisioning attempt (None until the flow reports a stage).
        # Deliberately not durable: restart converts PROVISIONING to
        # INTERRUPTED, so a stale stage can never outlive its attempt.
        self._voice_delivery_stage = None
        # Process-local VoiceDesign GPU swap state for the Design
        # subflow (None when no swap is in flight or failed). Same
        # deliberately-not-durable rule as the delivery stage; the
        # durable swap marker lives in the GPU swap coordinator.
        self._voice_design_swap = None
        # Process-local VoiceDesign candidate generation state for the
        # Design subflow (None when idle or completed). Failures linger
        # for the UI like the swap failure marker. Same deliberately-not-
        # durable rule as the swap state.
        self._voice_design_generation = None
        # Voice-design batch limits for the browser: how many variants
        # one batch produces and the unkept-inventory cap. The browser
        # warns before a batch that will cull the oldest unkept
        # previews (UX checklist #15). Set once at chooser assembly.
        self._voice_design_limits = None
        self._ready_greeting_state = (
            CreatorReadyGreetingState()
        )
        self._ready_greeting = None

        self._reset_resource_release_state_locked()




class CompanionChooserState:
    """
    Bootstrap-safe state for companion selection.

    This module deliberately does not import app.config or any
    active-companion runtime module.
    """

    def __init__(
        self,
        companions,
        synthesis_backend=None,
        creator_ready_greeting_generator=None,
        model_info=None,
        draft_store=None,
        creator_resource_lifecycle=None,
        creator_voice_auditioner=None,
        creator_voice_candidate_source=None,
        creator_voice_design_generator=None,
        creator_voice_canonical_asset_stager=None,
        creator_voice_canonical_asset_source=None,
        creator_voice_delivery_provisioner=None,
        creator_voice_gpu_swap=None,
        model_target_factory=None,
        companion_trash=None,
    ):
        if (
            creator_ready_greeting_generator
            is not None
            and not isinstance(
                creator_ready_greeting_generator,
                ReadyGreetingGenerator,
            )
        ):
            raise TypeError(
                "creator_ready_greeting_generator "
                "must implement ReadyGreetingGenerator "
                "or be None"
            )

        if (
            model_info is not None
            and not isinstance(
                model_info,
                BootstrapModelInfo,
            )
        ):
            raise TypeError(
                "model_info must be a "
                "BootstrapModelInfo or None"
            )
        if (
            creator_voice_auditioner is not None
            and not isinstance(
                creator_voice_auditioner,
                CreatorVoiceAuditioner,
            )
        ):
            raise TypeError(
                "creator_voice_auditioner must implement "
                "CreatorVoiceAuditioner or be None"
            )

        if (
            creator_voice_candidate_source is not None
            and not isinstance(
                creator_voice_candidate_source,
                CreatorVoiceCandidateSource,
            )
        ):
            raise TypeError(
                "creator_voice_candidate_source must "
                "implement CreatorVoiceCandidateSource "
                "or be None"
            )

        if (
            creator_voice_design_generator is not None
            and not isinstance(
                creator_voice_design_generator,
                CreatorVoiceDesignGenerator,
            )
        ):
            raise TypeError(
                "creator_voice_design_generator must "
                "implement CreatorVoiceDesignGenerator "
                "or be None"
            )

        if (
            creator_voice_canonical_asset_stager
            is not None
            and not isinstance(
                creator_voice_canonical_asset_stager,
                CreatorVoiceCanonicalAssetStager,
            )
        ):
            raise TypeError(
                "creator_voice_canonical_asset_stager "
                "must implement "
                "CreatorVoiceCanonicalAssetStager "
                "or be None"
            )

        if (
            creator_voice_canonical_asset_source
            is not None
            and not isinstance(
                creator_voice_canonical_asset_source,
                CreatorVoiceCanonicalAssetSource,
            )
        ):
            raise TypeError(
                "creator_voice_canonical_asset_source "
                "must implement "
                "CreatorVoiceCanonicalAssetSource "
                "or be None"
            )

        if (
            creator_voice_delivery_provisioner
            is not None
            and not isinstance(
                creator_voice_delivery_provisioner,
                CreatorVoiceDeliveryProvisioner,
            )
        ):
            raise TypeError(
                "creator_voice_delivery_provisioner "
                "must implement "
                "CreatorVoiceDeliveryProvisioner "
                "or be None"
            )

        ordered = sorted(
            companions,
            key=lambda companion: (
                companion.display_name.casefold(),
                companion.id,
            ),
        )

        profiles = {}

        for companion in ordered:
            if companion.id in profiles:
                raise ValueError(
                    "Duplicate companion id: "
                    f"{companion.id!r}"
                )

            profiles[companion.id] = companion

        self._lock = RLock()
        self._selected_event = Event()
        self._ordered = tuple(ordered)
        self._profiles = profiles
        self._companion_trash = companion_trash
        self._selected = None
        self._created_companion = None
        self._created_draft_id = None
        self._creator_cleanup_warning = None
        self._created_ready_greeting = None
        self._created_ready_audio_path = None
        self._created_ready_greeting_message_id = None

        self._model_info = model_info
        self._model_readiness = None
        self._model_error = None

        self._creator_ready_greeting_generator = (
            creator_ready_greeting_generator
        )

        self._draft_store = draft_store
        self._creator_voice_auditioner = (
            creator_voice_auditioner
        )

        self._creator_voice_candidate_source = (
            creator_voice_candidate_source
        )

        self._creator_voice_design_generator = (
            creator_voice_design_generator
        )

        self._creator_voice_canonical_asset_stager = (
            creator_voice_canonical_asset_stager
        )

        self._creator_voice_canonical_asset_source = (
            creator_voice_canonical_asset_source
        )

        self._creator_voice_delivery_provisioner = (
            creator_voice_delivery_provisioner
        )

        if creator_voice_gpu_swap is not None and (
            not hasattr(creator_voice_gpu_swap, "swap")
            or not hasattr(
                creator_voice_gpu_swap,
                "is_design_resident",
            )
        ):
            raise TypeError(
                "creator_voice_gpu_swap must implement "
                "the GPU swap coordinator interface "
                "or be None"
            )

        self._creator_voice_gpu_swap = (
            creator_voice_gpu_swap
        )

        if (
            model_target_factory is not None
            and not callable(
                model_target_factory,
            )
        ):
            raise TypeError(
                "model_target_factory must be "
                "callable or None"
            )

        self._model_target_factory = (
            model_target_factory
        )

        self._creator_state = (
            CompanionCreatorWebState(
                synthesis_backend,
                draft_store=draft_store,
                resource_lifecycle=(
                    creator_resource_lifecycle
                ),
            )
        )

        self._creator_state.set_voice_design_limits(
            variants_per_generation=(
                getattr(
                    self._creator_voice_design_generator,
                    "variants_per_generation",
                    1,
                )
            ),
            cull_threshold=(
                VOICE_CANDIDATE_CULL_THRESHOLD
            ),
        )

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

    def set_creator_voice_candidate_keep(
        self,
        choice_id,
        keep,
    ):
        """
        Pin or unpin one temporary candidate from automatic culling.

        Browser-facing choice ids stay opaque; the store call uses the
        provider candidate identity behind the choice.
        """

        if (
            not isinstance(choice_id, str)
            or not choice_id.strip()
        ):
            raise ValueError(
                "candidate_id is required"
            )

        choice_id = choice_id.strip()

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
            raise KeyError(choice_id)

        source = (
            self._creator_voice_candidate_source
        )

        set_keep = getattr(source, "set_keep", None)

        if set_keep is None:
            raise RuntimeError(
                "Creator voice candidate keep is "
                "not available"
            )

        set_keep(
            matches[0].candidate_id,
            bool(keep),
        )

        return self.serialized_creator_voice_candidates()

    def discard_creator_voice_candidate(
        self,
        choice_id,
    ):
        """
        Permanently remove one temporary candidate from the list.

        Browser-facing choice ids stay opaque; the store call uses the
        provider candidate identity behind the choice.
        """

        if (
            not isinstance(choice_id, str)
            or not choice_id.strip()
        ):
            raise ValueError(
                "candidate_id is required"
            )

        choice_id = choice_id.strip()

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
            raise KeyError(choice_id)

        source = (
            self._creator_voice_candidate_source
        )

        delete = getattr(source, "delete", None)

        if delete is None:
            raise RuntimeError(
                "Creator voice candidate discard is "
                "not available"
            )

        try:
            delete(
                matches[0].candidate_id,
            )
        except FileNotFoundError as exc:
            raise KeyError(choice_id) from exc

        return self.serialized_creator_voice_candidates()

    def available_creator_voice_candidates(
        self,
    ):
        """
        Return temporary generated Voice Setup candidates without accepting
        or persisting any of them.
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
                "Creator voice setup is not "
                "ready for candidates"
            )

        source = (
            self
            ._creator_voice_candidate_source
        )

        if source is None:
            raise (
                CreatorVoiceCandidateSourceUnavailable(
                    "Creator voice candidate source "
                    "is not configured"
                )
            )

        candidates = tuple(
            source.list_candidates()
        )

        seen = set()

        for listing in candidates:
            if not isinstance(
                listing,
                CreatorVoiceCandidateListing,
            ):
                raise TypeError(
                    "creator voice candidate source "
                    "must return "
                    "CreatorVoiceCandidateListing "
                    "values"
                )

            candidate = (
                listing.candidate
            )

            key = (
                candidate.provider_id,
                candidate.candidate_id,
                candidate.kind.value,
            )

            if key in seen:
                raise ValueError(
                    "creator voice candidate source "
                    "returned duplicate candidates"
                )

            seen.add(
                key
            )

        # Preserve the source's ordering (newest-first from the
        # candidate store). An alphabetical re-sort here would undo the
        # chronology and mis-order numbered variant labels.
        return candidates

    @staticmethod
    def _creator_voice_candidate_choice_id(
        listing,
    ):
        if not isinstance(
            listing,
            CreatorVoiceCandidateListing,
        ):
            raise TypeError(
                "listing must be a "
                "CreatorVoiceCandidateListing"
            )

        candidate = (
            listing.candidate
        )

        digest = sha256(
            (
                candidate.provider_id
                + "\0"
                + candidate.kind.value
                + "\0"
                + candidate.candidate_id
            ).encode(
                "utf-8"
            )
        ).hexdigest()[:24]

        return (
            "candidate-"
            + digest
        )

    def _creator_voice_candidate_choices(
        self,
    ):
        choices = []
        seen = set()

        for listing in (
            self.available_creator_voice_candidates()
        ):
            choice_id = (
                self
                ._creator_voice_candidate_choice_id(
                    listing
                )
            )

            if choice_id in seen:
                raise ValueError(
                    "Creator voice candidates produced "
                    "an ambiguous browser id"
                )

            seen.add(
                choice_id
            )

            choices.append(
                (
                    choice_id,
                    listing,
                )
            )

        return tuple(
            choices
        )

    def serialized_creator_voice_candidates(
        self,
    ):
        """
        Browser-safe temporary candidate inventory.

        Provider identifiers and provider-owned candidate identifiers stay
        behind opaque browser ids.
        """

        return [
            {
                "id": choice_id,
                "label": listing.label,
                "kind": (
                    listing
                    .candidate
                    .kind
                    .value
                ),
                "keep": bool(
                    getattr(listing, "keep", False)
                ),
                "saved_at": float(
                    getattr(listing, "saved_at", 0.0)
                ),
                "description": str(
                    getattr(listing, "description", "")
                ),
            }
            for (
                choice_id,
                listing,
            )
            in (
                self
                ._creator_voice_candidate_choices()
            )
        ]

    def audition_creator_voice_candidate(
        self,
        choice_id,
    ):
        """
        Audition one temporary generated candidate without accepting it.

        Browser-facing candidate ids remain opaque. The provider-owned
        CreatorVoiceCandidate is recovered through the same candidate source
        used for browser listing.

        This method performs no creator-state mutation and no draft save.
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
                "Creator voice setup is not "
                "ready for audition"
            )

        auditioner = (
            self._creator_voice_auditioner
        )

        if auditioner is None:
            raise CreatorVoiceAuditionUnavailable(
                "Creator voice audition is "
                "not configured"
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
                "Voice candidate audition "
                "choice is ambiguous"
            )

        request = (
            CreatorVoiceAuditionRequest(
                target=matches[0],
                text=(
                    DEFAULT_CREATOR_VOICE_AUDITION_TEXT
                ),
            )
        )

        try:
            result = (
                auditioner.audition(
                    request
                )
            )
        except CreatorVoiceAuditionUnavailable:
            raise
        except Exception as exc:
            raise CreatorVoiceAuditionUnavailable(
                "Creator voice audition failed"
            ) from exc

        if not isinstance(
            result,
            CreatorVoiceAuditionResult,
        ):
            raise CreatorVoiceAuditionUnavailable(
                "Creator voice auditioner returned "
                "an invalid result"
            )

        return result

    def _fail_creator_ready_greeting_worker(
        self,
        attempt,
        error_message,
    ):
        """
        Settle one greeting worker failure without allowing an obsolete
        worker to overwrite a later attempt.
        """

        try:
            self._creator_state.fail_ready_greeting_generation(
                attempt,
                error_message,
            )
        except CompanionCreatorPersistenceError:
            raise
        except RuntimeError:
            # A newer greeting attempt or creation session is authoritative.
            return

    def _run_creator_ready_greeting(
        self,
        *,
        attempt,
        request,
        generator,
    ):
        """
        Generate one first visible greeting without holding Creator locks.

        The immutable request contains only accepted reviewed persona data and
        Starting Context. The process-local attempt token prevents a stale
        worker from settling into newer Creator state.
        """

        try:
            result = (
                generator
                .generate_ready_greeting(
                    request
                )
            )

            if not isinstance(
                result,
                ReadyGreetingResult,
            ):
                raise TypeError(
                    "Ready greeting generator "
                    "returned an invalid result"
                )

        except Exception:
            self._fail_creator_ready_greeting_worker(
                attempt,
                (
                    "Ready greeting generation "
                    "failed"
                ),
            )

            return

        try:
            self._creator_state.complete_ready_greeting_generation(
                attempt,
                result.greeting,
            )
        except CompanionCreatorPersistenceError:
            raise
        except RuntimeError:
            # A later session/retry superseded this worker.
            return

    def start_creator_ready_greeting_generation(
        self,
    ):
        """
        Start or retry asynchronous Ready-greeting generation.

        Durable generation state is committed before the worker starts.
        Model latency therefore never blocks the browser request thread or
        holds the Creator mutable-state lock.
        """

        review = (
            self._creator_state
            .review()
        )

        session = (
            self._creator_state
            .session()
        )

        if (
            review is None
            or session is None
            or session.current_stage.id
            != "voice_setup"
        ):
            raise RuntimeError(
                "Creator is not ready for "
                "Ready greeting generation"
            )

        request = ReadyGreetingRequest(
            display_name=(
                review.display_name
            ),
            synthesis=(
                review.synthesis
            ),
            starting_context=(
                review.context
            ),
        )

        attempt = (
            self._creator_state
            .begin_ready_greeting_generation()
        )

        generator = (
            self._creator_ready_greeting_generator
        )

        if generator is None:
            self._fail_creator_ready_greeting_worker(
                attempt,
                (
                    "Ready greeting generation "
                    "is not configured"
                ),
            )

            return attempt

        worker = Thread(
            target=(
                self._run_creator_ready_greeting
            ),
            kwargs={
                "attempt": attempt,
                "request": request,
                "generator": generator,
            },
            name=(
                "creator-ready-greeting-"
                f"{attempt.attempt_number}"
            ),
            daemon=True,
        )

        try:
            worker.start()
        except Exception:
            self._fail_creator_ready_greeting_worker(
                attempt,
                (
                    "Ready greeting worker "
                    "could not be started"
                ),
            )

        return attempt

    def _maybe_start_creator_ready_greeting_generation(
        self,
    ):
        """
        Automatically start the first greeting exactly once.

        Failed and interrupted attempts deliberately require an explicit retry
        rather than being silently restarted by repeated browser actions.
        """

        state = (
            self._creator_state
            .ready_greeting_state()
        )

        if (
            state.status
            is not CreatorReadyGreetingStatus
            .NOT_STARTED
        ):
            return None

        return (
            self
            .start_creator_ready_greeting_generation()
        )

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

    def _register_created_companion_locked(
        self,
        companion,
    ):
        if not isinstance(
            companion,
            CompanionProfile,
        ):
            raise TypeError(
                "companion creator must return "
                "a CompanionProfile"
            )

        if companion.id in self._profiles:
            raise RuntimeError(
                "Created companion already exists "
                "in chooser state"
            )

        self._profiles[
            companion.id
        ] = companion

        self._ordered = tuple(
            sorted(
                (
                    *self._ordered,
                    companion,
                ),
                key=lambda item: (
                    item.display_name.casefold(),
                    item.id,
                ),
            )
        )

    def _cleanup_created_draft_locked(
        self,
    ):
        draft_id = self._created_draft_id

        if draft_id is None:
            self._creator_cleanup_warning = None
            return None

        try:
            self._creator_state.delete_draft(
                draft_id
            )
        except FileNotFoundError:
            # Already absent is equivalent to successful cleanup.
            pass
        except (
            OSError,
            CreatorDraftStorageError,
        ):
            warning = (
                "The companion was created, but "
                "the completed creator draft "
                "could not be removed."
            )

            self._creator_cleanup_warning = (
                warning
            )

            return warning

        self._created_draft_id = None
        self._creator_cleanup_warning = None

        return None

    def create_creator_companion(
        self,
        application_settings=None,
    ):
        """
        Cross the final browser-creator persistence boundary exactly once.

        Repeated requests in this chooser process return the already-created
        profile rather than attempting a second filesystem creation.
        """

        with self._lock:
            if self._selected is not None:
                raise RuntimeError(
                    "A companion has already "
                    "been selected"
                )

            if self._created_companion is not None:
                warning = (
                    self
                    ._cleanup_created_draft_locked()
                )

                return (
                    self._created_companion,
                    warning,
                )

            review = (
                self._creator_state
                .review()
            )

            if review is None:
                raise RuntimeError(
                    "Companion review is not ready"
                )

            session = (
                self._creator_state
                .session()
            )

            if (
                session is None
                or session.current_stage.id
                != "voice_setup"
            ):
                raise RuntimeError(
                    "Creator voice setup is not "
                    "ready for creation"
                )

            voice_resolution = (
                self._creator_state
                .voice_setup_resolution()
            )

            if not voice_resolution.resolved:
                raise ValueError(
                    "Complete Voice Setup, choose "
                    "Not now, or choose No voice "
                    "before creating the companion"
                )

            ready_greeting_state = (
                self._creator_state
                .ready_greeting_state()
            )

            ready_greeting = (
                self._creator_state
                .ready_greeting()
            )

            if (
                not ready_greeting_state.ready
                or ready_greeting is None
            ):
                raise RuntimeError(
                    "The companion's first greeting "
                    "must be ready before creation"
                )

            voice_delivery_state = (
                self._creator_state
                .voice_delivery_state()
            )

            seed = finalize_creation_review(
                review,
                voice_resolution=(
                    voice_resolution
                ),
                voice_delivery_state=(
                    voice_delivery_state
                ),
            )

            if seed.canonical_voice is None:
                companion = create_companion(
                    seed,
                )
            else:
                publisher = (
                    self
                    ._creator_voice_canonical_asset_stager
                )

                if publisher is None:
                    raise (
                        CreatorVoiceCanonicalizationUnavailable(
                            "Canonical voice creation "
                            "storage is not configured"
                        )
                    )

                companion = create_companion(
                    seed,
                    canonical_voice_asset_publisher=(
                        publisher
                    ),
                )

            if not isinstance(
                companion,
                CompanionProfile,
            ):
                raise TypeError(
                    "create_companion() did not "
                    "return a CompanionProfile"
                )

            self._register_created_companion_locked(
                companion
            )

            self._created_companion = companion
            self._created_draft_id = (
                self._creator_state
                .draft_id()
            )

            self._creator_state.mark_creation_succeeded()

            self._created_ready_greeting = (
                ready_greeting
            )

            self._created_ready_audio_path = None
            self._created_ready_greeting_message_id = None

            self._seed_created_ready_greeting(
                companion,
                ready_greeting,
            )

            if application_settings is not None:
                self._attach_created_ready_greeting_audio(
                    application_settings,
                )

            warning = (
                self
                ._cleanup_created_draft_locked()
            )

            return (
                companion,
                warning,
            )

    def _seed_created_ready_greeting(
        self,
        companion,
        greeting,
    ):
        """
        Seed the Ready greeting as the new companion's first message.

        Runs while the creation lock is held, immediately after
        create_companion() succeeded. Seeding failure never unwinds a
        successful creation: the greeting stays on the completion
        screen instead, so failures are logged and swallowed.
        """

        try:
            record = (
                RuntimeConversationStore(
                    companion.runtime_db_path
                )
                .seed_greeting_message(
                    greeting,
                )
            )
        except Exception:
            return

        message = record.messages[0]

        self._created_ready_greeting_message_id = (
            message.message_id
        )

    def _attach_created_ready_greeting_audio(
        self,
        application_settings,
    ):
        """
        Synthesize and retain the seeded greeting's audio for replay.

        Fail-soft: without audio the seeded greeting still renders as
        text in the conversation. Synthesis reuses the completion
        screen's cached audio seam, so the completion screen's autoplay
        then reads the same cached file.
        """

        message_id = (
            self._created_ready_greeting_message_id
        )

        if message_id is None:
            return

        try:
            audio_path = (
                self.created_ready_greeting_audio(
                    application_settings
                )
            )

            data = Path(audio_path).read_bytes()

            with self._lock:
                companion = self._created_companion

            if companion is None:
                return

            self._store_and_attach_greeting_audio(
                companion,
                message_id,
                data,
            )
        except Exception:
            return

    def _store_and_attach_greeting_audio(
        self,
        companion,
        message_id,
        data,
    ):
        """Retain greeting audio and link it to the seeded message."""

        artifact = SpeechArtifactStore(
            companion.id
        ).store(
            data=data,
            provenance=SpeechProvenance(
                provider_id=(
                    companion.voice_provider
                    or "unknown"
                ),
                model=(
                    companion.voice_name
                    or "unknown"
                ),
                voice_id=(
                    companion.voice_name
                    or "unknown"
                ),
            ),
        )

        RuntimeConversationStore(
            companion.runtime_db_path
        ).attach_message_speech(
            message_id,
            artifact.artifact_id,
        )

        return artifact.artifact_id

    def created_companion(
        self,
    ) -> CompanionProfile | None:
        with self._lock:
            return self._created_companion

    def serialized_creator_completion(
        self,
    ):
        """
        Return process-local finalized Creator completion state.

        The Ready greeting is intentionally separate from both the deleted
        Creator draft and runtime conversation history. Creation does not
        select or activate the companion.
        """

        with self._lock:
            companion = (
                self._created_companion
            )

            greeting = (
                self._created_ready_greeting
            )

            warning = (
                self._creator_cleanup_warning
            )

            if (
                companion is None
                or greeting is None
            ):
                return None

            return {
                "created": {
                    "id": companion.id,
                    "display_name": (
                        companion.display_name
                    ),
                },
                "ready_greeting": greeting,
                "audio_available": bool(
                    companion.voice_provider
                    and companion.voice_name
                ),
                "draft_cleanup_warning": (
                    warning
                ),
            }

    def created_ready_greeting_audio(
        self,
        application_settings,
    ) -> Path:
        """
        Synthesize the finalized Creator Ready greeting without activation.

        The created CompanionProfile owns provider/runtime voice identity.
        Application settings own provider transport/configuration.
        """

        with self._lock:
            companion = (
                self._created_companion
            )

            greeting = (
                self._created_ready_greeting
            )

            cached = (
                self._created_ready_audio_path
            )

        if (
            companion is None
            or greeting is None
        ):
            raise LookupError(
                "Creator completion is not available"
            )

        if cached is not None:
            cached_path = Path(
                cached
            ).expanduser()

            if cached_path.is_file():
                self._ensure_ready_greeting_attached(
                    companion, cached_path
                )
                return cached_path

        if (
            companion.voice_provider is None
            or companion.voice_name is None
        ):
            raise ValueError(
                "This companion does not have "
                "a finalized voice"
            )

        spoken_text = prepare_text_for_speech(
            greeting
        )

        if not spoken_text:
            raise ValueError(
                "The Ready greeting contains "
                "no speakable text"
            )

        settings = (
            application_settings.state()
        )

        provider = (
            resolve_runtime_speech_provider(
                companion.voice_provider,
                settings.speech_provider,
            )
        )

        request = SpeechSynthesisRequest(
            text=spoken_text,
            companion_id=companion.id,
            voice_id=companion.voice_name,
        )

        output = provider.synthesize(
            request
        )

        if not output:
            raise RuntimeError(
                "Speech provider returned no "
                "Ready greeting audio"
            )

        output_path = Path(
            output
        ).expanduser()

        if not output_path.is_file():
            raise FileNotFoundError(
                "Ready greeting audio file "
                "was not found"
            )

        with self._lock:
            if (
                self._created_companion
                is not companion
                or self._created_ready_greeting
                != greeting
            ):
                raise RuntimeError(
                    "Creator completion changed "
                    "during greeting synthesis"
                )

            existing = (
                self._created_ready_audio_path
            )

            if existing is not None:
                existing_path = Path(
                    existing
                ).expanduser()

                if existing_path.is_file():
                    return existing_path

            self._created_ready_audio_path = (
                output_path
            )

        self._ensure_ready_greeting_attached(
            companion, output_path
        )
        return output_path

    def _ensure_ready_greeting_attached(
        self,
        companion,
        audio_path,
    ):
        """Link the Ready greeting's audio when the link is missing.

        Fail-soft and idempotent: an existing link is left alone, and
        any failure here must not break playback (the caller still
        has a valid file to serve).
        """

        with self._lock:
            message_id = (
                self._created_ready_greeting_message_id
            )

        if message_id is None:
            return

        try:
            store = RuntimeConversationStore(
                companion.runtime_db_path
            )

            if store.load_message_speech(message_id) is not None:
                return

            self._store_and_attach_greeting_audio(
                companion,
                message_id,
                Path(audio_path).read_bytes(),
            )
        except Exception:
            return

    def serialized_model_status(
        self,
    ):
        with self._lock:
            info = self._model_info
            readiness = self._model_readiness
            error = self._model_error

        if readiness is not None:
            readiness_payload = (
                _serialize_synthesis_readiness(
                    readiness
                )
            )
        else:
            readiness_payload = {
                "ready": False,
                "requested_model": (
                    info.requested_model
                    if info is not None
                    else None
                ),
                "reported_model": None,
                "elapsed_seconds": None,
                "failure_kind": None,
                "message": error,
            }

        if readiness is not None and readiness.ready:
            state = "ready"
        elif readiness is not None or error is not None:
            state = "unavailable"
        else:
            state = "unchecked"

        return {
            "state": state,
            "ready": bool(
                readiness is not None
                and readiness.ready
            ),
            "provider_id": (
                info.provider_id
                if info is not None
                else None
            ),
            "host": (
                info.host
                if info is not None
                else None
            ),
            "endpoint": (
                info.endpoint
                if info is not None
                else None
            ),
            "requested_model": (
                readiness_payload[
                    "requested_model"
                ]
            ),
            "reported_model": (
                readiness_payload[
                    "reported_model"
                ]
            ),
            "elapsed_seconds": (
                readiness_payload[
                    "elapsed_seconds"
                ]
            ),
            "failure_kind": (
                readiness_payload[
                    "failure_kind"
                ]
            ),
            "message": (
                readiness_payload[
                    "message"
                ]
                or error
            ),
        }

    def rebind_model_target(
        self,
    ):
        """
        Rebuild the Creator Model binding from saved settings.

        System Setup saves settings without restarting the chooser, so
        the startup-time model binding goes stale. This rebuilds the
        model info, synthesis backend, and greeting generator from the
        current settings and resets readiness to unchecked only when
        the target actually changed. No-op when no factory is wired.
        """

        factory = self._model_target_factory

        if factory is None:
            return self.serialized_model_status()

        try:
            model_info, synthesis_backend, greeting_generator = (
                factory()
            )
        except Exception as exc:
            message = str(exc).strip() or "factory failed"
            with self._lock:
                self._model_readiness = None
                self._model_error = (
                    "Creator Model rebind failed: "
                    + message
                )
            return self.serialized_model_status()

        with self._lock:
            unchanged = (
                self._model_info is not None
                and model_info is not None
                and self._model_info.host == model_info.host
                and self._model_info.endpoint
                == model_info.endpoint
                and self._model_info.requested_model
                == model_info.requested_model
                and self._model_info.provider_id
                == model_info.provider_id
            )
            if not unchanged:
                self._model_info = model_info
                self._creator_ready_greeting_generator = (
                    greeting_generator
                )
                self._model_readiness = None
                self._model_error = None

        if not unchanged:
            self._creator_state.set_synthesis_backend(
                synthesis_backend
            )

        return self.serialized_model_status()

    def refresh_model_readiness(
        self,
    ):
        try:
            readiness = (
                self._creator_state
                .require_synthesis_readiness()
            )
        except CompanionCreatorSynthesisUnavailable as exc:
            with self._lock:
                self._model_readiness = (
                    exc.readiness
                )
                self._model_error = str(
                    exc
                )

            return self.serialized_model_status()

        with self._lock:
            self._model_readiness = readiness
            self._model_error = None

        return self.serialized_model_status()

    def model_ready(
        self,
    ) -> bool:
        with self._lock:
            return bool(
                self._model_readiness
                is not None
                and self._model_readiness.ready
            )

    def creator_state(
        self,
    ) -> CompanionCreatorWebState:
        return self._creator_state

    def start_creator(
        self,
    ) -> CreationSession:
        with self._lock:
            if self._selected is not None:
                raise RuntimeError(
                    "A companion has already "
                    "been selected"
                )

        # Managed creator resources are explicit. External backends
        # remain untouched because the lifecycle dependency is absent.
        self._creator_state.ensure_creator_resources()

        # Do not hold the chooser selection lock across a network-backed
        # readiness check.
        status = self.refresh_model_readiness()

        if not status["ready"]:
            with self._lock:
                readiness = (
                    self._model_readiness
                )

            raise CompanionCreatorSynthesisUnavailable(
                status["message"]
                or "Companion AI model is not ready",
                readiness=readiness,
            )

        with self._lock:
            if self._selected is not None:
                raise RuntimeError(
                    "A companion has already "
                    "been selected"
                )

            if (
                self._created_companion is not None
                and self._created_draft_id is not None
            ):
                raise RuntimeError(
                    "The previous companion was created, "
                    "but its creator draft still needs "
                    "cleanup"
                )

            session = self._creator_state.start()

            self._created_companion = None
            self._created_draft_id = None
            self._creator_cleanup_warning = None
            self._created_ready_greeting = None
            self._created_ready_audio_path = None
            self._created_ready_greeting_message_id = None

            return session

    def resume_creator(
        self,
        draft_id,
    ) -> CreationSession:
        with self._lock:
            if self._selected is not None:
                raise RuntimeError(
                    "A companion has already "
                    "been selected"
                )

            draft_store = (
                self._draft_store
            )

        if draft_store is None:
            raise CompanionCreatorPersistenceError(
                "Creator draft storage is not configured"
            )

        draft = draft_store.load(
            draft_id
        )

        stage_id = (
            draft
            .session
            .current_stage_id
        )

        requires_synthesis = (
            stage_id
            not in {
                "voice_setup",
                "creation",
            }
        )

        if requires_synthesis:
            # Pre-review drafts may still need creator synthesis. Managed
            # resources must therefore be reacquired before readiness.
            self._creator_state.ensure_creator_resources()

            # Do not hold the chooser lock across network-backed readiness.
            status = self.refresh_model_readiness()

            if not status["ready"]:
                with self._lock:
                    readiness = (
                        self._model_readiness
                    )

                raise CompanionCreatorSynthesisUnavailable(
                    status["message"]
                    or "Companion AI model is not ready",
                    readiness=readiness,
                )

        with self._lock:
            if self._selected is not None:
                raise RuntimeError(
                    "A companion has already "
                    "been selected"
                )

            if (
                self._created_companion is not None
                and self._created_draft_id is not None
            ):
                raise RuntimeError(
                    "The previous companion was created, "
                    "but its creator draft still needs "
                    "cleanup"
                )

            session = self._creator_state.resume(
                draft_id
            )

            self._created_companion = None
            self._created_draft_id = None
            self._creator_cleanup_warning = None
            self._created_ready_greeting = None
            self._created_ready_audio_path = None

            return session

    def delete_creator_draft(
        self,
        draft_id,
    ):
        """
        Delete a creator draft without requiring model readiness.
        """

        return self._creator_state.delete_draft(
            draft_id
        )

    def serialized_creator_drafts(
        self,
    ):
        """
        Expose only chooser-safe metadata for resumable drafts.

        Questionnaire answers, synthesis prose, context, revisions, and
        generation provenance remain private to the creator domain.
        """

        if self._draft_store is None:
            return []

        rows = []

        for draft in self._draft_store.list():
            stage_id = (
                draft.session.current_stage_id
            )

            try:
                stage_title = (
                    CREATOR_STAGE_TITLES[
                        stage_id
                    ]
                )
            except KeyError as exc:
                raise CreatorDraftStorageError(
                    "Creator draft references an "
                    "unknown creation stage"
                ) from exc

            rows.append(
                {
                    "draft_id": draft.draft_id,
                    "display_name": (
                        draft.display_name
                    ),
                    "stage_id": stage_id,
                    "stage_title": stage_title,
                    "progress": (
                        draft.session
                        .overall_floor
                    ),
                    "updated_at": (
                        draft.updated_at
                        .isoformat()
                    ),
                }
            )

        return rows

    def companions(
        self,
    ) -> tuple[CompanionProfile, ...]:
        return self._ordered

    def serialized_companions(self):
        rows = []

        for companion in self._ordered:
            avatar = companion.avatar_for()

            rows.append(
                {
                    "id": companion.id,
                    "display_name": (
                        companion.display_name
                    ),
                    "has_avatar": bool(
                        avatar is not None
                        and avatar.is_file()
                    ),
                }
            )

        return rows

    def companion(
        self,
        companion_id,
    ) -> CompanionProfile | None:
        return self._profiles.get(
            companion_id
        )

    def select(
        self,
        companion_id,
    ) -> CompanionProfile:
        companion = self.companion(
            companion_id
        )

        if companion is None:
            raise KeyError(
                companion_id
            )

        # A cold readiness cache means no /api/model/check has run
        # since this chooser started. The browser page warms it on
        # load; programmatic selects do not, so probing once here
        # avoids rejecting a healthy model. The network-backed check
        # runs outside the selection lock, matching the creator
        # paths above.
        with self._lock:
            readiness_cold = self._model_readiness is None

        if readiness_cold:
            self.refresh_model_readiness()

        if not self.model_ready():
            raise CompanionModelUnavailable(
                "Companion AI model is not ready"
            )

        with self._lock:
            if (
                self._selected is not None
                and self._selected.id
                != companion.id
            ):
                raise RuntimeError(
                    "A companion has already "
                    "been selected"
                )

            self._selected = companion
            self._selected_event.set()

            return companion

    def selected_companion(
        self,
    ) -> CompanionProfile | None:
        with self._lock:
            return self._selected

    def _trash(self):
        """Trash facade, defaulting to the real path layout."""

        if self._companion_trash is None:
            self._companion_trash = CompanionTrash()
        return self._companion_trash

    def delete_companion(self, companion_id):
        """Move one companion to the trash and drop it from the chooser.

        Deleting the active companion clears the selection so the
        browser returns to the chooser; the caller is responsible for
        clearing the remember-last pointer in application settings.
        """

        companion_id = str(companion_id or "").strip()

        with self._lock:
            companion = self._profiles.get(companion_id)

        if companion is None:
            raise KeyError(companion_id)

        meta = self._trash().delete(
            companion_id,
            display_name=companion.display_name,
        )

        with self._lock:
            self._profiles.pop(companion_id, None)
            self._ordered = tuple(
                item
                for item in self._ordered
                if item.id != companion_id
            )
            was_selected = (
                self._selected is not None
                and self._selected.id == companion_id
            )
            if was_selected:
                self._selected = None
                self._selected_event.clear()

        return {
            "meta": meta,
            "was_selected": was_selected,
        }

    def list_trash(self):
        return self._trash().list()

    def restore_companion(self, companion_id):
        """Restore a trashed companion back into the chooser list."""

        companion_id = str(companion_id or "").strip()

        with self._lock:
            if companion_id in self._profiles:
                raise RuntimeError(
                    "A companion with this id already exists"
                )

        meta = self._trash().restore(companion_id)

        companion = load_companion(companion_id)

        with self._lock:
            self._profiles[companion.id] = companion
            self._ordered = tuple(
                sorted(
                    (*self._ordered, companion),
                    key=lambda item: (
                        item.display_name.casefold(),
                        item.id,
                    ),
                )
            )

        return meta

    def register_companion(self, companion_id):
        """Add a companion that just appeared on disk to the chooser list.

        Used by the bundle import route: import_bundle writes the
        definition into the definitions directory, and this loads it
        and inserts it into the ordered list. Re-importing an id that
        is already listed replaces the profile in place.
        """

        companion_id = str(companion_id or "").strip()

        if not companion_id:
            return False

        companion = load_companion(companion_id)

        with self._lock:
            self._profiles[companion.id] = companion
            self._ordered = tuple(
                sorted(
                    (
                        *(
                            item
                            for item in self._ordered
                            if item.id != companion.id
                        ),
                        companion,
                    ),
                    key=lambda item: (
                        item.display_name.casefold(),
                        item.id,
                    ),
                )
            )

        return True

    def purge_companion(self, companion_id):
        """Permanently delete one trashed companion."""

        companion_id = str(companion_id or "").strip()
        return self._trash().purge(companion_id)

    def wait_for_selection(
        self,
        timeout=None,
    ) -> CompanionProfile | None:
        if not self._selected_event.wait(
            timeout
        ):
            return None

        return self.selected_companion()
