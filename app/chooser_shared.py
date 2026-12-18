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


WEB_ROOT = PROJECT_ROOT / "web"
MAX_REQUEST_BYTES = 64 * 1024

MAX_CONSECUTIVE_SYNTHESIS_FAILURES = 3

CREATOR_STAGE_TITLES = {
    stage.id: stage.title
    for stage
    in DEFAULT_CREATION_STAGES
}


@dataclass(frozen=True)
class BootstrapModelInfo:
    """
    Safe presentation metadata for the pre-runtime model connection.

    This deliberately contains no credentials, headers, query parameters,
    or provider-specific request fields.
    """

    host: str
    endpoint: str
    requested_model: str
    provider_id: str | None = None

    def __post_init__(
        self,
    ):
        for field_name in (
            "host",
            "endpoint",
            "requested_model",
        ):
            value = getattr(
                self,
                field_name,
            )

            if (
                not isinstance(
                    value,
                    str,
                )
                or not value.strip()
            ):
                raise ValueError(
                    f"{field_name} is required"
                )

            object.__setattr__(
                self,
                field_name,
                value.strip(),
            )


class CompanionModelUnavailable(
    RuntimeError
):
    pass


class CompanionCreatorProgressionBlocked(
    RuntimeError
):
    pass


class CompanionCreatorSynthesisUnavailable(
    CompanionModelUnavailable
):
    """
    Creator entrance failed because its synthesis backend is unavailable.
    """

    def __init__(
        self,
        message,
        *,
        readiness=None,
    ):
        super().__init__(
            message
        )

        self.readiness = readiness


def _serialize_synthesis_readiness(
    readiness,
):
    if not isinstance(
        readiness,
        SynthesisReadiness,
    ):
        raise TypeError(
            "readiness must be a SynthesisReadiness"
        )

    return {
        "ready": readiness.ready,
        "requested_model": (
            readiness.requested_model
        ),
        "reported_model": (
            readiness.reported_model
        ),
        "elapsed_seconds": (
            readiness.elapsed_seconds
        ),
        "failure_kind": (
            readiness.failure_kind.value
            if readiness.failure_kind
            is not None
            else None
        ),
        "message": readiness.message,
    }


def _serialize_creator_question(
    question,
    snapshot,
):
    """
    Serialize only presentation-safe questionnaire fields.

    Binding paths and conditional implementation details remain inside the
    creator domain model and are not browser API surface.
    """

    answered = (
        question.id
        in snapshot.answers
    )

    skipped = (
        question.id
        in snapshot.skipped_question_ids
    )

    return {
        "id": question.id,
        "prompt": question.prompt,
        "kind": question.kind.value,
        "required": question.required,
        "help_text": question.help_text,
        "examples": list(
            question.examples
        ),
        "guidance_note": (
            question.guidance_note
        ),
        "placeholder": (
            question.placeholder
        ),
        "options": [
            {
                "value": option.value,
                "label": option.label,
                "description": (
                    option.description
                ),
            }
            for option
            in question.options
        ],
        "min_selections": (
            question.min_selections
        ),
        "max_selections": (
            question.max_selections
        ),
        "scale_min_label": (
            question.scale_min_label
        ),
        "scale_max_label": (
            question.scale_max_label
        ),
        "answered": answered,
        "answer": (
            snapshot.answers[
                question.id
            ]
            if answered
            else None
        ),
        "skipped": skipped,
    }


class CompanionCreatorPersistenceError(
    RuntimeError,
):
    """The current creator draft could not be safely persisted."""
