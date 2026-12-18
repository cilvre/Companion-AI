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
from app.chooser_state_voicedesign import ChooserStateVoiceDesignMixin
from app.chooser_state_candidates import ChooserStateCandidatesMixin
from app.chooser_state_greeting import ChooserStateGreetingMixin
from app.chooser_state_delivery import ChooserStateDeliveryMixin
from app.chooser_state_setup import ChooserStateSetupMixin
from app.chooser_state_creation import ChooserStateCreationMixin
from app.chooser_state_model import ChooserStateModelMixin
from app.chooser_state_creator import ChooserStateCreatorMixin
from app.chooser_state_registry import ChooserStateRegistryMixin


class CompanionChooserState(
    ChooserStateVoiceDesignMixin,
    ChooserStateCandidatesMixin,
    ChooserStateGreetingMixin,
    ChooserStateDeliveryMixin,
    ChooserStateSetupMixin,
    ChooserStateCreationMixin,
    ChooserStateModelMixin,
    ChooserStateCreatorMixin,
    ChooserStateRegistryMixin,
):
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

    def creator_state(
        self,
    ) -> CompanionCreatorWebState:
        return self._creator_state
