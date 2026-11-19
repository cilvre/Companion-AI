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
from http.server import (
    BaseHTTPRequestHandler,
    ThreadingHTTPServer,
)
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
from app.speech_text import (
    prepare_text_for_speech,
)

from app.companion import CompanionProfile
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
from app.creator.voice_selection import (
    DeferredVoiceSelection,
    ClonedVoiceSelection,
    ExistingVoiceSelection,
    VoiceSelection,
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
from app.voice_catalog import (
    AvailableVoice,
    VoiceCatalog,
    VoiceCatalogUnavailable,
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


class CompanionCreatorWebState:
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
        self._ready_greeting_state = (
            CreatorReadyGreetingState()
        )
        self._ready_greeting = None

        self._reset_resource_release_state_locked()


    def _reset_resource_release_state_locked(
        self,
    ):
        if self._resource_lifecycle is None:
            self._resource_release_state = (
                "external"
            )
        else:
            self._resource_release_state = (
                "pending"
            )

        self._resource_release_error = None

    def _serialize_resource_status_locked(
        self,
    ):
        return {
            "management": (
                "external"
                if self._resource_lifecycle
                is None
                else "managed"
            ),
            "release_state": (
                self._resource_release_state
            ),
            "release_error": (
                self._resource_release_error
            ),
        }

    def ensure_creator_resources(
        self,
    ):
        """
        Prepare explicitly managed creator-only resources.

        External backends are deliberately untouched.
        """

        with self._lock:
            lifecycle = (
                self._resource_lifecycle
            )

        if lifecycle is None:
            return False

        try:
            lifecycle.ensure_creator_resources()
        except Exception as exc:
            raise (
                CompanionCreatorSynthesisUnavailable(
                    "Companion creator resources "
                    "could not be prepared"
                )
            ) from exc

        with self._lock:
            self._resource_release_state = (
                "pending"
            )
            self._resource_release_error = None

        return True

    def release_creator_resources(
        self,
    ):
        """
        Complete the creator-resource handoff once.

        The injected managed lifecycle decides whether an actual release is
        necessary. External backends are never touched. A deliberate retain
        is recorded separately from an actual release.

        Failure does not undo the accepted persona or move the creator back
        out of Voice Setup.
        """

        with self._lock:
            lifecycle = (
                self._resource_lifecycle
            )

            if lifecycle is None:
                self._resource_release_state = (
                    "external"
                )
                self._resource_release_error = None
                return False

            if self._resource_release_state in {
                "deciding",
                "releasing",
                "released",
                "retained",
                "failed",
            }:
                return (
                    self._resource_release_state
                    in {
                        "released",
                        "retained",
                    }
                )

            self._resource_release_state = (
                "deciding"
            )
            self._resource_release_error = None

        try:
            should_release = (
                lifecycle
                .should_release_creator_resources()
            )

            if not isinstance(
                should_release,
                bool,
            ):
                raise TypeError(
                    "creator resource release policy "
                    "must return boolean"
                )

        except Exception:
            with self._lock:
                self._resource_release_state = (
                    "failed"
                )
                self._resource_release_error = (
                    "Creator model resource handoff "
                    "could not be determined."
                )

            return False

        if not should_release:
            with self._lock:
                self._resource_release_state = (
                    "retained"
                )
                self._resource_release_error = None

            return True

        with self._lock:
            self._resource_release_state = (
                "releasing"
            )

        try:
            lifecycle.release_creator_resources()
        except Exception:
            with self._lock:
                self._resource_release_state = (
                    "failed"
                )
                self._resource_release_error = (
                    "Creator model resources "
                    "could not be released."
                )

            return False

        with self._lock:
            self._resource_release_state = (
                "released"
            )
            self._resource_release_error = None

        return True

    def _next_draft_timestamp_locked(
        self,
    ):
        now = datetime.now(
            timezone.utc
        )

        candidates = [
            now,
        ]

        if self._draft_created_at is not None:
            candidates.append(
                self._draft_created_at
            )

        if self._draft_last_saved_at is not None:
            candidates.append(
                self._draft_last_saved_at
            )

        return max(
            candidates
        )

    def _autosave_locked(
        self,
    ):
        if self._draft_store is None:
            return None

        if (
            self._session is None
            or self._synthesis_state is None
            or self._draft_id is None
            or self._draft_created_at is None
        ):
            raise RuntimeError(
                "Creator draft persistence state "
                "is incomplete"
            )

        updated_at = (
            self._next_draft_timestamp_locked()
        )

        draft = CreatorDraft.capture(
            draft_id=self._draft_id,
            created_at=(
                self._draft_created_at
            ),
            updated_at=updated_at,
            session=self._session,
            revisions=self._revisions,
            synthesis_state=(
                self._synthesis_state
            ),
            consecutive_synthesis_failures=(
                self
                ._consecutive_synthesis_failures
            ),
            voice_setup_workspace=(
                self._voice_setup_workspace
            ),
            voice_setup_resolution=(
                self._voice_setup_resolution
            ),
            voice_delivery_state=(
                self._voice_delivery_state
            ),
            ready_greeting_state=(
                self._ready_greeting_state
            ),
            ready_greeting=(
                self._ready_greeting
            ),
            review=self._review,
        )

        try:
            self._draft_store.save_existing(
                draft
            )
        except (
            OSError,
            CreatorDraftStorageError,
        ) as exc:
            message = str(
                exc
            ).strip()

            self._draft_save_error = (
                message
                or exc.__class__.__name__
            )

            return None

        self._draft_last_saved_at = (
            draft.updated_at
        )

        self._draft_save_error = None

        return draft

    def _serialize_draft_locked(
        self,
    ):
        if self._draft_id is None:
            return None

        return {
            "id": self._draft_id,
            "saved": (
                self._draft_save_error
                is None
            ),
            "last_saved_at": (
                self._draft_last_saved_at
                .isoformat()
                if self._draft_last_saved_at
                is not None
                else None
            ),
            "error_message": (
                self._draft_save_error
            ),
        }

    def draft_id(
        self,
    ):
        with self._lock:
            return self._draft_id

    def delete_draft(
        self,
        draft_id,
    ):
        """
        Permanently delete one durable draft.

        The creator lock is held across deletion so an active worker cannot
        autosave the same draft concurrently. If the deleted draft is the
        active creator, its session token and in-memory state are invalidated.
        """

        with self._lock:
            if self._draft_store is None:
                raise CompanionCreatorPersistenceError(
                    "Creator draft storage is not configured"
                )

            normalized = (
                self._draft_store.delete(
                    draft_id
                )
            )

            if self._draft_id == normalized:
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
                self._ready_greeting_state = (
                    CreatorReadyGreetingState()
                )
                self._ready_greeting = None

                self._draft_id = None
                self._draft_created_at = None
                self._draft_last_saved_at = None
                self._draft_save_error = None

            return normalized

    def set_synthesis_backend(
        self,
        synthesis_backend,
    ):
        """
        Replace the bound synthesis backend after a settings rebind.

        Validates exactly as construction does so a rebound backend
        keeps the same readiness and synthesis contracts.
        """

        if synthesis_backend is not None and (
            not isinstance(
                synthesis_backend,
                SynthesisReadinessBackend,
            )
            or not isinstance(
                synthesis_backend,
                SectionSynthesisBackend,
            )
        ):
            raise TypeError(
                "synthesis_backend must implement "
                "SynthesisReadinessBackend and "
                "SectionSynthesisBackend"
            )

        with self._lock:
            self._synthesis_backend = (
                synthesis_backend
            )

    def require_synthesis_readiness(
        self,
    ) -> SynthesisReadiness:
        with self._lock:
            backend = (
                self._synthesis_backend
            )

        if backend is None:
            raise CompanionCreatorSynthesisUnavailable(
                "Companion creator synthesis backend "
                "is not configured"
            )

        try:
            readiness = (
                backend.check_readiness()
            )
        except Exception as exc:
            message = str(
                exc
            ).strip()

            raise CompanionCreatorSynthesisUnavailable(
                "Companion creator synthesis readiness "
                "check failed"
                + (
                    f": {message}"
                    if message
                    else ""
                )
            ) from exc

        if not isinstance(
            readiness,
            SynthesisReadiness,
        ):
            raise CompanionCreatorSynthesisUnavailable(
                "Companion creator synthesis backend "
                "returned an invalid readiness result"
            )

        if not readiness.ready:
            raise CompanionCreatorSynthesisUnavailable(
                readiness.message
                or (
                    "Companion creator synthesis "
                    "backend is not ready"
                ),
                readiness=readiness,
            )

        return readiness

    def start(
        self,
    ) -> CreationSession:
        session = CreationSession(
            DEFAULT_CREATOR_QUESTIONNAIRE
        )

        synthesis_state = (
            SectionSynthesisState.empty()
        )

        session_token = object()

        with self._lock:
            draft_id = None
            created_at = None
            last_saved_at = None

            if self._draft_store is not None:
                draft_id = str(
                    uuid4()
                )

                created_at = datetime.now(
                    timezone.utc
                )

                draft = CreatorDraft.capture(
                    draft_id=draft_id,
                    created_at=created_at,
                    updated_at=created_at,
                    session=session,
                    revisions={},
                    synthesis_state=(
                        synthesis_state
                    ),
                )

                try:
                    self._draft_store.save(
                        draft
                    )
                except (
                    OSError,
                    CreatorDraftStorageError,
                ) as exc:
                    message = str(
                        exc
                    ).strip()

                    raise (
                        CompanionCreatorPersistenceError(
                            "Could not create a durable "
                            "companion draft"
                            + (
                                f": {message}"
                                if message
                                else ""
                            )
                        )
                    ) from exc

                last_saved_at = (
                    draft.updated_at
                )

            self._session = session
            self._revisions = {}
            self._synthesis_state = (
                synthesis_state
            )
            self._session_token = (
                session_token
            )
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
            self._ready_greeting_state = (
                CreatorReadyGreetingState()
            )
            self._ready_greeting = None

            self._reset_resource_release_state_locked()

            self._draft_id = draft_id
            self._draft_created_at = (
                created_at
            )
            self._draft_last_saved_at = (
                last_saved_at
            )
            self._draft_save_error = None

        return session

    def resume(
        self,
        draft_id,
    ) -> CreationSession:
        """
        Restore one durable creator draft into active browser state.

        A fresh session token ensures workers from any previously active
        creation attempt can never settle into the restored draft.
        """

        with self._lock:
            if self._draft_store is None:
                raise CompanionCreatorPersistenceError(
                    "Creator draft storage is not configured"
                )

            try:
                draft = self._draft_store.load(
                    draft_id
                )
            except CreatorDraftStorageError as exc:
                message = str(
                    exc
                ).strip()

                raise (
                    CompanionCreatorPersistenceError(
                        "Could not load companion draft"
                        + (
                            f": {message}"
                            if message
                            else ""
                        )
                    )
                ) from exc

            session_state = draft.session

            session = CreationSession.restore(
                DEFAULT_CREATOR_QUESTIONNAIRE,
                current_stage_id=(
                    session_state.current_stage_id
                ),
                current_question_id=(
                    session_state.current_question_id
                ),
                answers=(
                    session_state.answer_mapping()
                ),
                skipped_question_ids=(
                    session_state
                    .skipped_question_ids
                ),
                completed_stage_ids=(
                    session_state
                    .completed_stage_ids
                ),
                overall_floor=(
                    session_state.overall_floor
                ),
            )

            revisions = {
                revision.stage_id: revision
                for revision
                in draft.revisions
            }

            synthesis_state = (
                draft.synthesis_state
            )

            review = None

            if draft.review_synthesis is not None:
                review = restore_section_review(
                    session,
                    revisions,
                    synthesis_state,
                    synthesis=(
                        draft.review_synthesis
                    ),
                    synthesis_edited=(
                        draft
                        .review_synthesis_edited
                    ),
                )

            if (
                review is not None
                and draft.review_voice_selection
                is not None
            ):
                review = (
                    review
                    .with_voice_selection(
                        draft
                        .review_voice_selection
                    )
                )

            self._session = session
            self._revisions = revisions
            self._synthesis_state = (
                synthesis_state
            )

            self._session_token = object()

            self._consecutive_synthesis_failures = (
                draft
                .consecutive_synthesis_failures
            )

            self._review = review
            self._voice_setup_workspace = (
                draft.voice_setup_workspace
            )
            self._voice_setup_resolution = (
                draft.voice_setup_resolution
            )
            self._voice_delivery_state = (
                draft.voice_delivery_state
            )
            self._ready_greeting_state = (
                draft.ready_greeting_state
            )

            self._ready_greeting = (
                draft.ready_greeting
            )

            self._reset_resource_release_state_locked()

            self._draft_id = draft.draft_id
            self._draft_created_at = (
                draft.created_at
            )
            self._draft_last_saved_at = (
                draft.updated_at
            )
            self._draft_save_error = None



        return session

    def started(
        self,
    ) -> bool:
        with self._lock:
            return self._session is not None

    def session(
        self,
    ) -> CreationSession | None:
        with self._lock:
            return self._session

    def _require_current_question(
        self,
        question_id,
    ):
        if self._session is None:
            raise RuntimeError(
                "Companion creator has not "
                "been started"
            )

        current = (
            self._session
            .current_question()
        )

        if current is None:
            raise RuntimeError(
                "Current creator stage has "
                "no active question"
            )

        if current.id != question_id:
            raise RuntimeError(
                "Question is no longer the "
                "current creator question"
            )

        return current

    def _advance_within_section(
        self,
        question_id,
    ):
        """
        Move to the next visible question without leaving the section.

        This remains sequential when revisiting previously resolved answers:
        Save & continue advances one card rather than jumping over existing
        answers.
        """

        visible = (
            self._session
            .visible_questions()
        )

        current_index = next(
            index
            for index, question
            in enumerate(visible)
            if question.id == question_id
        )

        next_index = (
            current_index + 1
        )

        if next_index < len(
            visible
        ):
            self._session.go_to_question(
                visible[
                    next_index
                ].id
            )

    def answer_current(
        self,
        question_id,
        value,
    ):
        with self._lock:
            self._require_current_question(
                question_id
            )

            normalized = (
                self._session
                .answer_question(
                    question_id,
                    value,
                )
            )

            self._advance_within_section(
                question_id
            )

            self._autosave_locked()

            return normalized

    def skip_current(
        self,
        question_id,
    ):
        with self._lock:
            self._require_current_question(
                question_id
            )

            self._session.skip_question(
                question_id
            )

            self._advance_within_section(
                question_id
            )

            self._autosave_locked()

    def go_back(
        self,
    ):
        """
        Navigate backward through questionnaire questions and sections.

        Navigation alone changes no answers, revisions, or synthesis state.
        The cursor is autosaved so a resumed draft returns to the same place.
        """

        with self._lock:
            if self._session is None:
                raise RuntimeError(
                    "Companion creator has not "
                    "been started"
                )

            if (
                self._session
                .current_stage
                .id
                not in QUESTIONNAIRE_STAGE_IDS
            ):
                raise RuntimeError(
                    "Creator back navigation is only "
                    "available during the questionnaire"
                )

            self._session.back()

            self._autosave_locked()

            return (
                self._session
                .snapshot()
            )

    def _review_status_locked(
        self,
    ):
        if self._review is not None:
            return "ready"

        if (
            self._session is not None
            and self._session.current_stage.id
            == "persona_synthesis"
        ):
            return "preparing"

        return "unavailable"

    def _maybe_build_review_locked(
        self,
    ):
        """
        Enter review once every isolated synthesis output is READY.

        Review assembly is deterministic and performs no model generation,
        persistence, voice materialization, or filesystem work.
        """

        if (
            self._session is None
            or self._synthesis_state is None
            or self._review is not None
            or self._session.current_stage.id
            != "persona_synthesis"
        ):
            return

        if any(
            generation.status.value != "ready"
            for generation
            in self._synthesis_state.generations
        ):
            return

        review = build_section_review(
            self._session,
            self._revisions,
            self._synthesis_state,
        )

        self._session.mark_current_stage_complete()
        self._session.next()

        self._review = review

    def _serialize_review_locked(
        self,
    ):
        status = self._review_status_locked()

        payload = {
            "status": status,
        }

        if self._review is None:
            return payload

        payload.update(
            {
                "display_name": (
                    self._review.display_name
                ),
                "synthesis": (
                    self._review
                    .synthesis
                    .to_mapping()
                ),
                "synthesis_edited": (
                    self._review
                    .synthesis_edited
                ),
            }
        )

        return payload

    def _run_synthesis_task(
        self,
        task,
        session_token,
    ):
        """
        Execute one model request without holding creator mutable-state locks.

        Settlement is accepted only while this is still the same creation
        session and the generation attempt remains current.
        """

        with self._lock:
            if (
                session_token
                is not self._session_token
            ):
                return

            backend = self._synthesis_backend

        try:
            result = (
                execute_section_synthesis_task(
                    backend,
                    task,
                )
            )
        except Exception as exc:
            with self._lock:
                if (
                    session_token
                    is not self._session_token
                    or self._session is None
                    or self._synthesis_state
                    is None
                ):
                    return

                try:
                    next_state = (
                        fail_section_synthesis_task(
                            self._session
                            .questionnaire,
                            self._revisions,
                            self._synthesis_state,
                            task,
                            exc,
                        )
                    )
                except ValueError:
                    # The task became obsolete while its model request
                    # was in flight. Fail closed and leave newer state
                    # authoritative.
                    return

                self._synthesis_state = (
                    next_state
                )

                self._consecutive_synthesis_failures += 1

                self._autosave_locked()

            return

        with self._lock:
            if (
                session_token
                is not self._session_token
                or self._session is None
                or self._synthesis_state
                is None
            ):
                return

            try:
                next_state = (
                    complete_section_synthesis_task(
                        self._session
                        .questionnaire,
                        self._revisions,
                        self._synthesis_state,
                        task,
                        result,
                    )
                )
            except ValueError:
                # A later revision or retry superseded this result.
                return

            self._synthesis_state = (
                next_state
            )

            self._consecutive_synthesis_failures = 0

            self._maybe_build_review_locked()

            self._autosave_locked()

    def retry_synthesis_output(
        self,
        output,
    ):
        """
        Explicitly retry one current FAILED or STALE synthesis output.

        Retry remains available even when the consecutive-failure safety
        threshold is blocking questionnaire progression.
        """

        with self._lock:
            if self._session is None:
                raise RuntimeError(
                    "Companion creator has not "
                    "been started"
                )

            if self._synthesis_state is None:
                raise RuntimeError(
                    "Companion creator synthesis "
                    "state is unavailable"
                )

            plan = plan_retry_synthesis_output(
                self._session.questionnaire,
                output,
                self._revisions,
                self._synthesis_state,
            )

            if len(plan.tasks) != 1:
                raise RuntimeError(
                    "Synthesis retry did not produce "
                    "exactly one task"
                )

            self._synthesis_state = (
                plan.state
            )

            self._autosave_locked()

            tasks = plan.tasks
            session_token = (
                self._session_token
            )

        self._launch_synthesis_tasks(
            tasks,
            session_token,
        )

    def _launch_synthesis_tasks(
        self,
        tasks,
        session_token,
    ):
        for task in tasks:
            worker = Thread(
                target=self._run_synthesis_task,
                args=(
                    task,
                    session_token,
                ),
                name=(
                    "creator-synthesis-"
                    f"{task.output.value}"
                ),
                daemon=True,
            )

            worker.start()

    def confirm_current_section(
        self,
    ):
        """
        Confirm the current section, plan its isolated synthesis, and advance.

        Model requests run after the mutable checkpoint is committed and after
        the creator lock is released, so questionnaire navigation never waits
        for synthesis network latency.
        """

        with self._lock:
            if self._session is None:
                raise RuntimeError(
                    "Companion creator has not "
                    "been started"
                )

            if self._synthesis_state is None:
                raise RuntimeError(
                    "Companion creator synthesis "
                    "state is unavailable"
                )

            if (
                self._consecutive_synthesis_failures
                >= MAX_CONSECUTIVE_SYNTHESIS_FAILURES
            ):
                raise CompanionCreatorProgressionBlocked(
                    "Three consecutive synthesis attempts "
                    "have failed. Retry a failed persona "
                    "section successfully before continuing."
                )

            stage_id = (
                self._session
                .current_stage
                .id
            )

            if (
                stage_id
                not in QUESTIONNAIRE_STAGE_IDS
            ):
                raise RuntimeError(
                    "Current creator stage is not "
                    "a questionnaire section"
                )

            progress = (
                self._session
                .section_progress(
                    stage_id
                )
            )

            if not progress.complete:
                raise ValueError(
                    "Current questionnaire section "
                    "is not complete"
                )

            stage_questions = (
                self._session
                .questionnaire
                .questions_for_stage(
                    stage_id
                )
            )

            stage_question_ids = {
                question.id
                for question
                in stage_questions
            }

            session_answers = (
                self._session.answers
            )

            stage_answers = {
                question_id: value
                for question_id, value
                in session_answers.items()
                if question_id
                in stage_question_ids
            }

            stage_skips = tuple(
                question_id
                for question_id
                in (
                    self._session
                    .skipped_question_ids
                )
                if question_id
                in stage_question_ids
            )

            snapshot = (
                SectionInputSnapshot.capture(
                    stage_id,
                    stage_answers,
                    skipped_question_ids=(
                        stage_skips
                    ),
                )
            )

            revision = (
                confirm_section_revision(
                    snapshot,
                    previous=(
                        self._revisions.get(
                            stage_id
                        )
                    ),
                )
            )

            next_revisions = dict(
                self._revisions
            )

            next_revisions[
                stage_id
            ] = revision

            plan = plan_confirmed_section(
                self._session.questionnaire,
                revision,
                next_revisions,
                self._synthesis_state,
            )

            # Review & continue advances the whole completed section,
            # regardless of which question was most recently visited.
            visible = (
                self._session
                .visible_questions(
                    stage_id
                )
            )

            if visible:
                self._session.go_to_question(
                    visible[-1].id
                )

            self._session.next()

            self._revisions = (
                next_revisions
            )

            self._synthesis_state = (
                plan.state
            )

            self._maybe_build_review_locked()

            self._autosave_locked()

            tasks = plan.tasks
            session_token = (
                self._session_token
            )

        self._launch_synthesis_tasks(
            tasks,
            session_token,
        )

        return revision

    def serialized_state(
        self,
    ):
        with self._lock:
            if self._session is None:
                return None

            snapshot = (
                self._session.snapshot()
            )

            questions = (
                self._session
                .visible_questions(
                    snapshot.current_stage_id
                )
            )

            return {
                "started": True,
                "stage": {
                    "id": (
                        snapshot
                        .current_stage_id
                    ),
                    "title": (
                        snapshot
                        .current_stage_title
                    ),
                },
                "current_question_id": (
                    snapshot
                    .current_question_id
                ),
                "questions": [
                    _serialize_creator_question(
                        question,
                        snapshot,
                    )
                    for question
                    in questions
                ],
                "section_progress": asdict(
                    snapshot.section_progress
                ),
                "creation_progress": asdict(
                    snapshot.creation_progress
                ),
                "completed_stage_ids": list(
                    snapshot
                    .completed_stage_ids
                ),
                "draft": (
                    self._serialize_draft_locked()
                ),
                "review": (
                    self._serialize_review_locked()
                ),
                "resources": (
                    self
                    ._serialize_resource_status_locked()
                ),
                "synthesis": {
                    generation.output.value: {
                        "status": (
                            generation
                            .status
                            .value
                        ),
                        "attempt_number": (
                            generation
                            .attempt_number
                        ),
                        "error_message": (
                            generation
                            .error_message
                        ),
                    }
                    for generation
                    in (
                        self._synthesis_state
                        .generations
                    )
                },
                "synthesis_health": {
                    "consecutive_failures": (
                        self
                        ._consecutive_synthesis_failures
                    ),
                    "failure_limit": (
                        MAX_CONSECUTIVE_SYNTHESIS_FAILURES
                    ),
                    "progression_blocked": (
                        self
                        ._consecutive_synthesis_failures
                        >= (
                            MAX_CONSECUTIVE_SYNTHESIS_FAILURES
                        )
                    ),
                },
                "voice_setup": (
                    self._serialize_voice_setup_locked()
                ),
                "ready_greeting_generation": (
                    self
                    ._ready_greeting_state
                    .to_mapping()
                ),
                "ready_greeting": (
                    self._ready_greeting
                ),
            }

    def update_review_synthesis(
        self,
        changes,
    ):
        """
        Apply human edits to synthesized review prose.

        Starting Context and other structured questionnaire data remain
        authoritative in the review draft and cannot be edited here.
        """

        if not isinstance(
            changes,
            dict,
        ):
            raise TypeError(
                "changes must be an object"
            )

        with self._lock:
            if self._session is None:
                raise RuntimeError(
                    "Companion creator has not "
                    "been started"
                )

            if (
                self._review is None
                or self._session.current_stage.id
                != "review"
            ):
                raise RuntimeError(
                    "Companion review is not ready"
                )

            if not changes:
                return self._review

            self._review = (
                self._review
                .with_synthesis_edits(
                    **changes
                )
            )

            self._autosave_locked()

            return self._review

    def accept_review(
        self,
    ):
        """
        Accept the reviewed persona and enter Voice Setup.

        The reviewed synthesis remains authoritative and the transition is
        durably autosaved. Entering Voice Setup does not itself request a
        resource handoff; a concrete voice workload owns that decision.
        """

        with self._lock:
            if self._session is None:
                raise RuntimeError(
                    "Companion creator has not "
                    "been started"
                )

            if (
                self._review is None
                or self._session.current_stage.id
                != "review"
            ):
                raise RuntimeError(
                    "Companion review is not ready"
                )

            self._session.mark_current_stage_complete()
            self._session.next()

            if (
                self._session.current_stage.id
                != "voice_setup"
            ):
                raise RuntimeError(
                    "Creator did not enter "
                    "Voice Setup"
                )

            self._autosave_locked()

            snapshot = (
                self._session
                .snapshot()
            )



        return snapshot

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

    def ready_greeting_state(
        self,
    ):
        with self._lock:
            return (
                self._ready_greeting_state
            )

    def ready_greeting(
        self,
    ):
        with self._lock:
            return self._ready_greeting

    def _save_ready_greeting_transition_locked(
        self,
        next_state,
        *,
        greeting,
        failure_message,
    ):
        """
        Commit one Ready-greeting lifecycle transition durably.

        The exact finalized greeting and its READY lifecycle state cross the
        persistence boundary together. Failed persistence restores both live
        values so browser state never outruns the durable Creator draft.
        """

        if not isinstance(
            next_state,
            CreatorReadyGreetingState,
        ):
            raise TypeError(
                "next_state must be a "
                "CreatorReadyGreetingState"
            )

        previous_state = (
            self._ready_greeting_state
        )

        previous_greeting = (
            self._ready_greeting
        )

        self._ready_greeting_state = (
            next_state
        )

        self._ready_greeting = greeting

        saved = self._autosave_locked()

        if (
            self._draft_store is not None
            and saved is None
        ):
            self._ready_greeting_state = (
                previous_state
            )

            self._ready_greeting = (
                previous_greeting
            )

            raise CompanionCreatorPersistenceError(
                failure_message
            )

        return self._ready_greeting_state

    def _require_current_ready_greeting_attempt_locked(
        self,
        attempt,
    ):
        if not isinstance(
            attempt,
            CreatorReadyGreetingAttempt,
        ):
            raise TypeError(
                "attempt must be a "
                "CreatorReadyGreetingAttempt"
            )

        current = (
            self._ready_greeting_state
        )

        if (
            current.status
            is not CreatorReadyGreetingStatus
            .GENERATING
        ):
            raise RuntimeError(
                "Ready greeting generation "
                "is not in progress"
            )

        if (
            current.attempt_number
            != attempt.attempt_number
        ):
            raise RuntimeError(
                "Ready greeting generation attempt "
                "has been superseded"
            )

        return current

    def begin_ready_greeting_generation(
        self,
    ):
        """
        Start or retry one provider-neutral Ready-greeting generation attempt.

        This commits live GENERATING state before an external model request is
        launched. CreatorDraft.capture() converts that in-flight state to an
        INTERRUPTED durable checkpoint, so process loss never leaves a saved
        draft claiming that a dead request is still running.
        """

        with self._lock:
            self._require_voice_setup_locked()

            resolution = (
                self._voice_setup_resolution
            )

            if not resolution.resolved:
                raise RuntimeError(
                    "Voice Setup must be resolved before "
                    "Ready greeting generation"
                )

            if (
                resolution.has_voice
                and not (
                    self._voice_delivery_state
                    .ready
                )
            ):
                raise RuntimeError(
                    "Voice delivery must be ready before "
                    "Ready greeting generation"
                )

            current = (
                self._ready_greeting_state
            )

            if (
                current.status
                is CreatorReadyGreetingStatus
                .GENERATING
            ):
                raise RuntimeError(
                    "Ready greeting generation "
                    "is already in progress"
                )

            if current.ready:
                raise RuntimeError(
                    "Ready greeting is already ready"
                )

            next_state = (
                CreatorReadyGreetingState
                .generating(
                    attempt_number=(
                        current.attempt_number
                        + 1
                    )
                )
            )

            live = (
                self
                ._save_ready_greeting_transition_locked(
                    next_state,
                    greeting=None,
                    failure_message=(
                        "Could not durably start "
                        "Ready greeting generation"
                    ),
                )
            )

            return CreatorReadyGreetingAttempt(
                attempt_number=(
                    live.attempt_number
                )
            )

    def fail_ready_greeting_generation(
        self,
        attempt,
        error_message,
    ):
        """
        Record failure only for the exact active greeting attempt.
        """

        with self._lock:
            current = (
                self
                ._require_current_ready_greeting_attempt_locked(
                    attempt
                )
            )

            next_state = (
                CreatorReadyGreetingState
                .failed(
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
                ._save_ready_greeting_transition_locked(
                    next_state,
                    greeting=None,
                    failure_message=(
                        "Could not durably save "
                        "Ready greeting failure"
                    ),
                )
            )

    def complete_ready_greeting_generation(
        self,
        attempt,
        greeting,
    ):
        """
        Persist the exact finalized greeting for the active attempt.

        ReadyGreetingResult owns the canonical outer-whitespace validation so
        the in-memory value and durable draft contain the same exact text.
        """

        result = ReadyGreetingResult(
            greeting=greeting
        )

        with self._lock:
            current = (
                self
                ._require_current_ready_greeting_attempt_locked(
                    attempt
                )
            )

            next_state = (
                CreatorReadyGreetingState
                .succeeded(
                    attempt_number=(
                        current.attempt_number
                    )
                )
            )

            self._save_ready_greeting_transition_locked(
                next_state,
                greeting=result.greeting,
                failure_message=(
                    "Could not durably save "
                    "Ready greeting result"
                ),
            )

            return self._ready_greeting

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


    def mark_creation_succeeded(
        self,
    ):
        """
        Complete Voice Setup and the final creation stage after persistence.

        This method performs no companion filesystem persistence itself.
        The caller must cross create_companion() successfully first.
        """

        with self._lock:
            if (
                self._session is None
                or self._review is None
            ):
                raise RuntimeError(
                    "Companion review is not ready"
                )

            if not (
                self
                ._voice_setup_resolution
                .resolved
            ):
                raise ValueError(
                    "Voice Setup must be completed "
                    "before creation can complete"
                )

            stage_id = (
                self._session
                .current_stage
                .id
            )

            if stage_id == "voice_setup":
                self._session.mark_current_stage_complete()
                self._session.next()

                stage_id = (
                    self._session
                    .current_stage
                    .id
                )

            if stage_id != "creation":
                raise RuntimeError(
                    "Creator is not at the "
                    "final creation stage"
                )

            if (
                "creation"
                not in self._session
                .completed_stage_ids
            ):
                self._session.mark_current_stage_complete()

            # Capture a durable completion checkpoint before the draft is
            # removed. If deletion fails, the surviving draft cannot claim
            # that final persistence is still pending.
            self._autosave_locked()

            return self._session.snapshot()

    def review(
        self,
    ):
        with self._lock:
            return self._review

    def revisions(
        self,
    ):
        with self._lock:
            return dict(
                self._revisions
            )

    def synthesis_state(
        self,
    ) -> SectionSynthesisState | None:
        with self._lock:
            return self._synthesis_state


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
        voice_catalog=None,
        creator_resource_lifecycle=None,
        creator_voice_auditioner=None,
        creator_voice_candidate_source=None,
        creator_voice_design_generator=None,
        creator_voice_canonical_asset_stager=None,
        creator_voice_canonical_asset_source=None,
        creator_voice_delivery_provisioner=None,
        creator_voice_gpu_swap=None,
        model_target_factory=None,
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
            voice_catalog is not None
            and not isinstance(
                voice_catalog,
                VoiceCatalog,
            )
        ):
            raise TypeError(
                "voice_catalog must implement "
                "VoiceCatalog or be None"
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
        self._selected = None
        self._created_companion = None
        self._created_draft_id = None
        self._creator_cleanup_warning = None
        self._created_ready_greeting = None
        self._created_ready_audio_path = None

        self._model_info = model_info
        self._model_readiness = None
        self._model_error = None

        self._creator_ready_greeting_generator = (
            creator_ready_greeting_generator
        )

        self._draft_store = draft_store
        self._voice_catalog = (
            voice_catalog
        )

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

    def available_creator_voices(
        self,
    ):
        catalog = self._voice_catalog

        if catalog is None:
            raise VoiceCatalogUnavailable(
                "Creator voice catalog "
                "is not configured"
            )

        voices = tuple(
            catalog.list_voices()
        )

        seen = set()

        for voice in voices:
            if not isinstance(
                voice,
                AvailableVoice,
            ):
                raise TypeError(
                    "voice catalog must return "
                    "AvailableVoice values"
                )

            key = (
                voice.provider_id,
                voice.voice_id,
            )

            if key in seen:
                raise ValueError(
                    "voice catalog returned "
                    "duplicate voices"
                )

            seen.add(
                key
            )

        return tuple(
            sorted(
                voices,
                key=lambda voice: (
                    voice
                    .display_name
                    .casefold(),
                    voice.voice_id,
                ),
            )
        )

    @staticmethod
    def _creator_voice_choice_id(
        voice,
    ):
        if not isinstance(
            voice,
            AvailableVoice,
        ):
            raise TypeError(
                "voice must be an AvailableVoice"
            )

        digest = sha256(
            (
                voice.provider_id
                + "\0"
                + voice.voice_id
            ).encode(
                "utf-8"
            )
        ).hexdigest()[:24]

        return (
            "voice-"
            + digest
        )

    def _creator_voice_choices(
        self,
    ):
        choices = []
        seen = set()

        for voice in (
            self.available_creator_voices()
        ):
            choice_id = (
                self._creator_voice_choice_id(
                    voice
                )
            )

            if choice_id in seen:
                raise ValueError(
                    "Creator voice catalog produced "
                    "an ambiguous selection id"
                )

            seen.add(
                choice_id
            )

            choices.append(
                (
                    choice_id,
                    voice,
                )
            )

        return tuple(
            choices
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

    def serialized_creator_voices(
        self,
    ):
        return [
            {
                "id": choice_id,
                "display_name": (
                    voice.display_name
                ),
            }
            for (
                choice_id,
                voice,
            )
            in self._creator_voice_choices()
        ]

    def audition_creator_voice(
        self,
        choice_id,
    ):
        """
        Audition one available creator voice without accepting it.

        Browser-facing choice ids remain opaque. The exact AvailableVoice is
        resolved through the same catalog inventory used for selection.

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
                "voice_id is required"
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
            voice
            for (
                candidate_id,
                voice,
            )
            in self._creator_voice_choices()
            if candidate_id == choice_id
        ]

        if not matches:
            raise KeyError(
                choice_id
            )

        if len(matches) != 1:
            raise ValueError(
                "Voice audition choice is ambiguous"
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

    def serialized_creator_voice_selection(
        self,
    ):
        review = (
            self._creator_state.review()
        )

        if (
            review is None
            or review.voice_selection
            is None
        ):
            return None

        selection = (
            review.voice_selection
        )

        if isinstance(
            selection,
            ExistingVoiceSelection,
        ):
            voice = AvailableVoice(
                provider_id=(
                    selection.provider_id
                ),
                voice_id=(
                    selection.voice_id
                ),
                display_name=(
                    selection.display_name
                ),
            )

            return {
                "kind": "existing",
                "id": (
                    self
                    ._creator_voice_choice_id(
                        voice
                    )
                ),
                "display_name": (
                    selection.display_name
                ),
            }

        if isinstance(
            selection,
            DeferredVoiceSelection,
        ):
            return {
                "kind": "deferred",
                "display_name": "Not now",
            }

        if isinstance(
            selection,
            ClonedVoiceSelection,
        ):
            return {
                "kind": "clone",
                "display_name": (
                    selection
                    .sample
                    .original_filename
                ),
            }

        raise TypeError(
            "Unsupported creator voice selection"
        )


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

            warning = (
                self
                ._cleanup_created_draft_locked()
            )

            return (
                companion,
                warning,
            )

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

        return output_path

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

    def wait_for_selection(
        self,
        timeout=None,
    ) -> CompanionProfile | None:
        if not self._selected_event.wait(
            timeout
        ):
            return None

        return self.selected_companion()


class CompanionChooserRequestHandler(
    BaseHTTPRequestHandler
):
    server_version = "CompanionChooser/0.1"

    def log_message(
        self,
        format,
        *args,
    ):
        return

    @property
    def chooser_state(
        self,
    ) -> CompanionChooserState:
        return self.server.chooser_state

    def _send_bytes(
        self,
        content,
        *,
        content_type,
        status=200,
    ):
        self.send_response(status)
        self.send_header(
            "Content-Type",
            content_type,
        )
        self.send_header(
            "Content-Length",
            str(len(content)),
        )
        self.send_header(
            "Cache-Control",
            "no-store",
        )
        self.end_headers()
        self.wfile.write(content)

    def _send_json(
        self,
        payload,
        *,
        status=200,
    ):
        self._send_bytes(
            json.dumps(
                payload
            ).encode("utf-8"),
            content_type=(
                "application/json; charset=utf-8"
            ),
            status=status,
        )

    def _send_json_error(
        self,
        message,
        *,
        status,
    ):
        self._send_json(
            {
                "error": message,
            },
            status=status,
        )

    def _read_json(self):
        raw_length = self.headers.get(
            "Content-Length",
            "0",
        )

        try:
            length = int(
                raw_length
            )
        except ValueError as exc:
            raise ValueError(
                "Invalid Content-Length"
            ) from exc

        if length <= 0:
            raise ValueError(
                "Request body is required"
            )

        if length > MAX_REQUEST_BYTES:
            raise ValueError(
                "Request body is too large"
            )

        raw = self.rfile.read(
            length
        )

        try:
            payload = json.loads(
                raw.decode("utf-8")
            )
        except (
            UnicodeDecodeError,
            json.JSONDecodeError,
        ) as exc:
            raise ValueError(
                "Request body must be valid JSON"
            ) from exc

        if not isinstance(
            payload,
            dict,
        ):
            raise ValueError(
                "JSON body must be an object"
            )

        return payload

    def _send_static(
        self,
        filename,
    ):
        path = WEB_ROOT / filename

        if not path.is_file():
            self.send_error(404)
            return

        content_type = (
            mimetypes.guess_type(
                path.name
            )[0]
            or "application/octet-stream"
        )

        self._send_bytes(
            path.read_bytes(),
            content_type=content_type,
        )

    def _handle_creator_answer(
        self,
    ):
        try:
            payload = self._read_json()
        except ValueError as exc:
            self._send_json_error(
                str(exc),
                status=400,
            )
            return

        allowed = {
            "question_id",
            "answer",
        }

        unknown = set(payload) - allowed

        if unknown:
            self._send_json_error(
                "Unknown creator answer field: "
                + sorted(unknown)[0],
                status=400,
            )
            return

        question_id = payload.get(
            "question_id"
        )

        if (
            not isinstance(
                question_id,
                str,
            )
            or not question_id.strip()
        ):
            self._send_json_error(
                "question_id is required",
                status=400,
            )
            return

        if "answer" not in payload:
            self._send_json_error(
                "answer is required",
                status=400,
            )
            return

        creator_state = (
            self.chooser_state
            .creator_state()
        )

        try:
            creator_state.answer_current(
                question_id,
                payload["answer"],
            )
        except RuntimeError as exc:
            self._send_json_error(
                str(exc),
                status=409,
            )
            return
        except (
            TypeError,
            ValueError,
        ) as exc:
            self._send_json_error(
                str(exc),
                status=400,
            )
            return

        self._send_json(
            {
                "creator": (
                    creator_state
                    .serialized_state()
                ),
            }
        )

    def _handle_creator_skip(
        self,
    ):
        try:
            payload = self._read_json()
        except ValueError as exc:
            self._send_json_error(
                str(exc),
                status=400,
            )
            return

        allowed = {
            "question_id",
        }

        unknown = set(payload) - allowed

        if unknown:
            self._send_json_error(
                "Unknown creator skip field: "
                + sorted(unknown)[0],
                status=400,
            )
            return

        question_id = payload.get(
            "question_id"
        )

        if (
            not isinstance(
                question_id,
                str,
            )
            or not question_id.strip()
        ):
            self._send_json_error(
                "question_id is required",
                status=400,
            )
            return

        creator_state = (
            self.chooser_state
            .creator_state()
        )

        try:
            creator_state.skip_current(
                question_id
            )
        except RuntimeError as exc:
            self._send_json_error(
                str(exc),
                status=409,
            )
            return
        except (
            TypeError,
            ValueError,
        ) as exc:
            self._send_json_error(
                str(exc),
                status=400,
            )
            return

        self._send_json(
            {
                "creator": (
                    creator_state
                    .serialized_state()
                ),
            }
        )

    def _handle_creator_back(
        self,
    ):
        try:
            payload = self._read_json()
        except ValueError as exc:
            self._send_json_error(
                str(exc),
                status=400,
            )
            return

        if payload:
            self._send_json_error(
                "Creator back request "
                "must be an empty object",
                status=400,
            )
            return

        creator_state = (
            self.chooser_state
            .creator_state()
        )

        try:
            creator_state.go_back()
        except RuntimeError as exc:
            self._send_json_error(
                str(exc),
                status=409,
            )
            return

        self._send_json(
            {
                "creator": (
                    creator_state
                    .serialized_state()
                ),
            }
        )

    def _handle_creator_retry(
        self,
    ):
        try:
            payload = self._read_json()
        except ValueError as exc:
            self._send_json_error(
                str(exc),
                status=400,
            )
            return

        allowed = {
            "output",
        }

        unknown = set(payload) - allowed

        if unknown:
            self._send_json_error(
                "Unknown creator retry field: "
                + sorted(unknown)[0],
                status=400,
            )
            return

        output = payload.get(
            "output"
        )

        if (
            not isinstance(
                output,
                str,
            )
            or not output.strip()
        ):
            self._send_json_error(
                "output is required",
                status=400,
            )
            return

        creator_state = (
            self.chooser_state
            .creator_state()
        )

        try:
            creator_state.retry_synthesis_output(
                output
            )
        except RuntimeError as exc:
            self._send_json_error(
                str(exc),
                status=409,
            )
            return
        except (
            TypeError,
            ValueError,
        ) as exc:
            self._send_json_error(
                str(exc),
                status=400,
            )
            return

        self._send_json(
            {
                "creator": (
                    creator_state
                    .serialized_state()
                ),
            }
        )

    def _handle_creator_create(
        self,
    ):
        try:
            payload = self._read_json()
        except ValueError as exc:
            self._send_json_error(
                str(exc),
                status=400,
            )
            return

        if (
            not isinstance(
                payload,
                dict,
            )
            or payload
        ):
            self._send_json_error(
                "Creator create request "
                "must be an empty object",
                status=400,
            )
            return

        try:
            companion, warning = (
                self.chooser_state
                .create_creator_companion()
            )
        except CompanionCreationConflict as exc:
            self._send_json_error(
                str(exc),
                status=409,
            )
            return
        except (
            CreatorVoiceCanonicalizationUnavailable
        ) as exc:
            self._send_json_error(
                str(exc),
                status=500,
            )
            return
        except RuntimeError as exc:
            self._send_json_error(
                str(exc),
                status=409,
            )
            return
        except (
            TypeError,
            ValueError,
        ) as exc:
            self._send_json_error(
                str(exc),
                status=400,
            )
            return
        except Exception:
            self._send_json_error(
                "Could not create companion",
                status=500,
            )
            return

        response_payload = {
            "created": {
                "id": companion.id,
                "display_name": (
                    companion.display_name
                ),
            },
        }

        if warning is not None:
            response_payload[
                "draft_cleanup_warning"
            ] = warning

        self._send_json(
            response_payload
        )



    def _handle_creator_voice_design(
        self,
    ):
        try:
            payload = self._read_json()
        except ValueError as exc:
            self._send_json_error(
                str(exc),
                status=400,
            )
            return

        unknown = (
            set(payload)
            - {
                "description",
            }
        )

        if unknown:
            self._send_json_error(
                "Unknown Creator Voice Design field: "
                + sorted(
                    unknown
                )[0],
                status=400,
            )
            return

        description = payload.get(
            "description"
        )

        if (
            not isinstance(
                description,
                str,
            )
            or not description.strip()
        ):
            self._send_json_error(
                "description is required",
                status=400,
            )
            return

        try:
            generation = (
                self.chooser_state
                .start_creator_voice_design_generation(
                    description
                )
            )
        except CreatorVoiceDesignUnavailable as exc:
            self._send_json_error(
                str(exc),
                status=503,
            )
            return
        except (
            CreatorVoiceCandidateSourceUnavailable
        ) as exc:
            self._send_json_error(
                str(exc),
                status=503,
            )
            return
        except RuntimeError as exc:
            self._send_json_error(
                str(exc),
                status=409,
            )
            return
        except (
            TypeError,
            ValueError,
        ) as exc:
            self._send_json_error(
                str(exc),
                status=400,
            )
            return

        self._send_json(
            {
                "generation": generation,
            }
        )


    def _handle_creator_voice_candidate_keep(
        self,
    ):
        try:
            payload = self._read_json()
        except ValueError as exc:
            self._send_json_error(
                str(exc),
                status=400,
            )
            return

        unknown = (
            set(payload)
            - {
                "candidate_id",
                "keep",
            }
        )

        if unknown:
            self._send_json_error(
                "Unknown Creator Voice Candidate field: "
                + sorted(
                    unknown
                )[0],
                status=400,
            )
            return

        candidate_id = payload.get(
            "candidate_id"
        )

        keep = payload.get("keep")

        if (
            not isinstance(
                candidate_id,
                str,
            )
            or not candidate_id.strip()
        ):
            self._send_json_error(
                "candidate_id is required",
                status=400,
            )
            return

        if not isinstance(keep, bool):
            self._send_json_error(
                "keep must be a boolean",
                status=400,
            )
            return

        try:
            candidates = (
                self.chooser_state
                .set_creator_voice_candidate_keep(
                    candidate_id,
                    keep,
                )
            )
        except KeyError:
            self._send_json_error(
                "Unknown voice candidate.",
                status=404,
            )
            return
        except CreatorVoiceCandidateSourceUnavailable as exc:
            self._send_json_error(
                str(exc),
                status=503,
            )
            return
        except RuntimeError as exc:
            self._send_json_error(
                str(exc),
                status=409,
            )
            return
        except (
            TypeError,
            ValueError,
        ) as exc:
            self._send_json_error(
                str(exc),
                status=400,
            )
            return

        self._send_json(
            {
                "candidates": candidates,
            }
        )


    def _handle_creator_voice_candidate_audition(
        self,
    ):
        try:
            payload = self._read_json()
        except ValueError as exc:
            self._send_json_error(
                str(exc),
                status=400,
            )
            return

        unknown = (
            set(payload)
            - {
                "candidate_id",
            }
        )

        if unknown:
            self._send_json_error(
                "Unknown creator voice candidate "
                "audition field: "
                + sorted(unknown)[0],
                status=400,
            )
            return

        candidate_id = payload.get(
            "candidate_id"
        )

        if (
            not isinstance(
                candidate_id,
                str,
            )
            or not candidate_id.strip()
        ):
            self._send_json_error(
                "candidate_id is required",
                status=400,
            )
            return

        try:
            result = (
                self.chooser_state
                .audition_creator_voice_candidate(
                    candidate_id
                )
            )
        except (
            CreatorVoiceCandidateSourceUnavailable
        ) as exc:
            self._send_json_error(
                str(exc),
                status=503,
            )
            return
        except CreatorVoiceAuditionUnavailable as exc:
            self._send_json_error(
                str(exc),
                status=503,
            )
            return
        except KeyError:
            self._send_json_error(
                "Voice candidate not found",
                status=404,
            )
            return
        except RuntimeError as exc:
            self._send_json_error(
                str(exc),
                status=409,
            )
            return
        except ValueError as exc:
            self._send_json_error(
                str(exc),
                status=400,
            )
            return

        self._send_bytes(
            result.audio,
            content_type=(
                result.media_type
            ),
        )

    def _handle_creator_voice_candidate_accept(
        self,
    ):
        try:
            payload = self._read_json()
        except ValueError as exc:
            self._send_json_error(
                str(exc),
                status=400,
            )
            return

        if not isinstance(
            payload,
            dict,
        ):
            self._send_json_error(
                "Voice candidate acceptance "
                "request must be an object",
                status=400,
            )
            return

        unknown = (
            set(payload)
            - {
                "candidate_id",
            }
        )

        if unknown:
            self._send_json_error(
                "Unknown creator voice candidate "
                "acceptance field: "
                + sorted(unknown)[0],
                status=400,
            )
            return

        candidate_id = payload.get(
            "candidate_id"
        )

        if (
            not isinstance(
                candidate_id,
                str,
            )
            or not candidate_id.strip()
        ):
            self._send_json_error(
                "candidate_id is required",
                status=400,
            )
            return

        try:
            (
                self.chooser_state
                .accept_creator_voice_candidate(
                    candidate_id
                )
            )
        except (
            CreatorVoiceCandidateSourceUnavailable,
            CreatorVoiceCanonicalizationUnavailable,
            CreatorVoiceDeliveryProvisioningUnavailable,
        ) as exc:
            self._send_json_error(
                str(exc),
                status=503,
            )
            return
        except KeyError:
            self._send_json_error(
                "Voice candidate not found",
                status=404,
            )
            return
        except CompanionCreatorPersistenceError as exc:
            self._send_json_error(
                str(exc),
                status=500,
            )
            return
        except RuntimeError as exc:
            self._send_json_error(
                str(exc),
                status=409,
            )
            return
        except (
            TypeError,
            ValueError,
        ) as exc:
            self._send_json_error(
                str(exc),
                status=400,
            )
            return

        self._send_json(
            {
                "creator": (
                    self.chooser_state
                    .creator_state()
                    .serialized_state()
                ),
            }
        )

    def _handle_creator_voice_delivery_retry(
        self,
    ):
        """
        Retry hidden delivery provisioning for an accepted canonical voice.

        The chooser owns retry/idempotency semantics. This HTTP boundary does
        not accept provider, operation, canonical, or runtime voice identity
        from the browser.
        """

        try:
            payload = self._read_json()
        except ValueError as exc:
            self._send_json_error(
                str(exc),
                status=400,
            )
            return

        if (
            not isinstance(
                payload,
                dict,
            )
            or payload
        ):
            self._send_json_error(
                "Voice delivery retry request "
                "must be an empty object",
                status=400,
            )
            return

        try:
            (
                self.chooser_state
                .start_creator_voice_delivery()
            )
        except (
            CreatorVoiceDeliveryProvisioningUnavailable
        ) as exc:
            self._send_json_error(
                str(exc),
                status=503,
            )
            return
        except CompanionCreatorPersistenceError as exc:
            self._send_json_error(
                str(exc),
                status=500,
            )
            return
        except RuntimeError as exc:
            self._send_json_error(
                str(exc),
                status=409,
            )
            return
        except (
            TypeError,
            ValueError,
        ) as exc:
            self._send_json_error(
                str(exc),
                status=400,
            )
            return

        self._send_json(
            {
                "creator": (
                    self.chooser_state
                    .creator_state()
                    .serialized_state()
                ),
            }
        )


    def _handle_creator_ready_greeting_retry(
        self,
    ):
        """
        Retry first-greeting generation from authoritative Creator state.

        The browser supplies no persona, context, model, provider, or attempt
        identity. The chooser rebuilds the immutable request from the accepted
        review and starts a new durable attempt.
        """

        try:
            payload = self._read_json()
        except ValueError as exc:
            self._send_json_error(
                str(exc),
                status=400,
            )
            return

        if (
            not isinstance(
                payload,
                dict,
            )
            or payload
        ):
            self._send_json_error(
                "Ready greeting retry request "
                "must be an empty object",
                status=400,
            )
            return

        try:
            (
                self.chooser_state
                .start_creator_ready_greeting_generation()
            )
        except CompanionCreatorPersistenceError as exc:
            self._send_json_error(
                str(exc),
                status=500,
            )
            return
        except RuntimeError as exc:
            self._send_json_error(
                str(exc),
                status=409,
            )
            return
        except (
            TypeError,
            ValueError,
        ) as exc:
            self._send_json_error(
                str(exc),
                status=400,
            )
            return

        self._send_json(
            {
                "creator": (
                    self.chooser_state
                    .creator_state()
                    .serialized_state()
                ),
            }
        )


    def _handle_creator_voice_no_voice(
        self,
    ):
        try:
            payload = self._read_json()
        except ValueError as exc:
            self._send_json_error(
                str(exc),
                status=400,
            )
            return

        if (
            not isinstance(
                payload,
                dict,
            )
            or payload
        ):
            self._send_json_error(
                "No-voice request must be an empty object",
                status=400,
            )
            return

        try:
            (
                self.chooser_state
                .choose_no_creator_voice()
            )
        except RuntimeError as exc:
            self._send_json_error(
                str(exc),
                status=409,
            )
            return
        except (
            TypeError,
            ValueError,
        ) as exc:
            self._send_json_error(
                str(exc),
                status=400,
            )
            return

        self._send_json(
            {
                "creator": (
                    self.chooser_state
                    .creator_state()
                    .serialized_state()
                ),
            }
        )

    def _handle_creator_voice_setup_flow(
        self,
    ):
        try:
            payload = self._read_json()
        except ValueError as exc:
            self._send_json_error(
                str(exc),
                status=400,
            )
            return

        if not isinstance(
            payload,
            dict,
        ):
            self._send_json_error(
                "Voice Setup flow request must be an object",
                status=400,
            )
            return

        unknown = (
            set(payload)
            - {
                "flow",
            }
        )

        if unknown:
            self._send_json_error(
                "Unknown Voice Setup flow field: "
                + sorted(unknown)[0],
                status=400,
            )
            return

        if "flow" not in payload:
            self._send_json_error(
                "flow is required",
                status=400,
            )
            return

        try:
            (
                self.chooser_state
                .set_creator_voice_setup_flow(
                    payload[
                        "flow"
                    ]
                )
            )
        except RuntimeError as exc:
            self._send_json_error(
                str(exc),
                status=409,
            )
            return
        except (
            TypeError,
            ValueError,
        ) as exc:
            self._send_json_error(
                str(exc),
                status=400,
            )
            return

        self._send_json(
            {
                "creator": (
                    self.chooser_state
                    .creator_state()
                    .serialized_state()
                ),
            }
        )

    def _handle_creator_voice_defer(
        self,
    ):
        try:
            payload = self._read_json()
        except ValueError as exc:
            self._send_json_error(
                str(exc),
                status=400,
            )
            return

        if not isinstance(
            payload,
            dict,
        ):
            self._send_json_error(
                "Deferred voice request must be an object",
                status=400,
            )
            return

        if payload:
            self._send_json_error(
                "Deferred voice selection does not accept fields",
                status=400,
            )
            return

        try:
            self.chooser_state.defer_creator_voice()
        except RuntimeError as exc:
            self._send_json_error(
                str(exc),
                status=409,
            )
            return
        except (
            TypeError,
            ValueError,
        ) as exc:
            self._send_json_error(
                str(exc),
                status=400,
            )
            return

        self._send_json(
            {
                "creator": (
                    self.chooser_state
                    .creator_state()
                    .serialized_state()
                ),
            }
        )

    def _handle_creator_accept_review(
        self,
    ):
        try:
            payload = self._read_json()
        except ValueError as exc:
            self._send_json_error(
                str(exc),
                status=400,
            )
            return

        if not isinstance(
            payload,
            dict,
        ):
            self._send_json_error(
                "Creator review acceptance "
                "payload must be an object",
                status=400,
            )
            return

        if payload:
            self._send_json_error(
                "Unknown creator review acceptance field: "
                + sorted(payload)[0],
                status=400,
            )
            return

        creator_state = (
            self.chooser_state
            .creator_state()
        )

        try:
            creator_state.accept_review()
        except RuntimeError as exc:
            self._send_json_error(
                str(exc),
                status=409,
            )
            return

        self._send_json(
            {
                "creator": (
                    creator_state
                    .serialized_state()
                ),
            }
        )

    def _handle_creator_review(
        self,
    ):
        try:
            payload = self._read_json()
        except ValueError as exc:
            self._send_json_error(
                str(exc),
                status=400,
            )
            return

        allowed = {
            "changes",
        }

        unknown = set(payload) - allowed

        if unknown:
            self._send_json_error(
                "Unknown creator review field: "
                + sorted(unknown)[0],
                status=400,
            )
            return

        if "changes" not in payload:
            self._send_json_error(
                "changes is required",
                status=400,
            )
            return

        creator_state = (
            self.chooser_state
            .creator_state()
        )

        try:
            creator_state.update_review_synthesis(
                payload["changes"]
            )
        except RuntimeError as exc:
            self._send_json_error(
                str(exc),
                status=409,
            )
            return
        except (
            TypeError,
            ValueError,
        ) as exc:
            self._send_json_error(
                str(exc),
                status=400,
            )
            return

        self._send_json(
            {
                "creator": (
                    creator_state
                    .serialized_state()
                ),
            }
        )

    def _handle_creator_continue(
        self,
    ):
        try:
            payload = self._read_json()
        except ValueError as exc:
            self._send_json_error(
                str(exc),
                status=400,
            )
            return

        if payload:
            self._send_json_error(
                "Creator continue request "
                "must be an empty object",
                status=400,
            )
            return

        creator_state = (
            self.chooser_state
            .creator_state()
        )

        try:
            revision = (
                creator_state
                .confirm_current_section()
            )
        except CompanionCreatorProgressionBlocked as exc:
            self._send_json(
                {
                    "error": str(exc),
                    "creator": (
                        creator_state
                        .serialized_state()
                    ),
                },
                status=409,
            )
            return
        except RuntimeError as exc:
            self._send_json_error(
                str(exc),
                status=409,
            )
            return
        except (
            TypeError,
            ValueError,
        ) as exc:
            self._send_json_error(
                str(exc),
                status=400,
            )
            return

        self._send_json(
            {
                "creator": (
                    creator_state
                    .serialized_state()
                ),
                "confirmed_revision": {
                    "stage_id": (
                        revision.stage_id
                    ),
                    "number": (
                        revision.number
                    ),
                },
            }
        )

    def _handle_model_check(
        self,
    ):
        status = (
            self.chooser_state
            .refresh_model_readiness()
        )

        self._send_json(
            {
                "model": status,
            }
        )

    def _serve_creator_state(
        self,
    ):
        state = (
            self.chooser_state
            .creator_state()
            .serialized_state()
        )

        if state is None:
            self._send_json_error(
                "Companion creator has not "
                "been started",
                status=409,
            )
            return

        self._send_json(
            {
                "creator": state,
            }
        )

    def _serve_creator_completion(
        self,
    ):
        completion = (
            self.chooser_state
            .serialized_creator_completion()
        )

        if completion is None:
            self._send_json_error(
                "Creator completion is not available",
                status=409,
            )
            return

        self._send_json(
            {
                "completion": completion,
            }
        )

    def _handle_creator_ready_audio(
        self,
    ):
        try:
            payload = self._read_json()
        except ValueError as exc:
            self._send_json_error(
                str(exc),
                status=400,
            )
            return

        if payload:
            self._send_json_error(
                "Ready greeting audio request "
                "must be an empty object",
                status=400,
            )
            return

        try:
            audio_path = (
                self.chooser_state
                .created_ready_greeting_audio(
                    self.server
                    .application_settings
                )
            )
        except (
            LookupError,
            ValueError,
        ) as exc:
            self._send_json_error(
                str(exc),
                status=409,
            )
            return
        except (
            RuntimeSpeechProviderUnavailable,
            FileNotFoundError,
            OSError,
            RuntimeError,
        ) as exc:
            self._send_json_error(
                str(exc),
                status=503,
            )
            return

        try:
            content = audio_path.read_bytes()
        except OSError as exc:
            self._send_json_error(
                str(exc),
                status=503,
            )
            return

        if not content:
            self._send_json_error(
                "Ready greeting audio is empty",
                status=503,
            )
            return

        content_type = (
            mimetypes.guess_type(
                audio_path.name
            )[0]
            or "audio/wav"
        )

        self._send_bytes(
            content,
            content_type=content_type,
        )

    def _send_avatar(
        self,
        companion_id,
    ):
        companion = (
            self.chooser_state.companion(
                companion_id
            )
        )

        if companion is None:
            self._send_json_error(
                "Companion not found",
                status=404,
            )
            return

        avatar = companion.avatar_for()

        if (
            avatar is None
            or not avatar.is_file()
        ):
            self.send_error(404)
            return

        content_type = (
            mimetypes.guess_type(
                avatar.name
            )[0]
            or "application/octet-stream"
        )

        self._send_bytes(
            avatar.read_bytes(),
            content_type=content_type,
        )


    def _serve_preflight_settings(
        self,
    ):
        store = (
            self.server
            .application_settings
        )

        self._send_json(
            {
                "settings": (
                    preflight_application_settings_payload(
                        store.state()
                    )
                ),
            }
        )

    def _handle_preflight_settings(
        self,
    ):
        try:
            payload = self._read_json()
        except ValueError as exc:
            self._send_json_error(
                str(exc),
                status=400,
            )
            return

        if not isinstance(
            payload,
            dict,
        ):
            self._send_json_error(
                "JSON body must be an object",
                status=400,
            )
            return

        blocked = (
            blocked_preflight_application_settings(
                payload
            )
        )

        if blocked:
            self._send_json_error(
                "Runtime-only application "
                "settings cannot be changed "
                "from System Setup: "
                + ", ".join(blocked),
                status=409,
            )
            return

        try:
            state = (
                self.server
                .application_settings
                .update(
                    **payload
                )
            )
        except (
            TypeError,
            ValueError,
        ) as exc:
            self._send_json_error(
                str(exc),
                status=400,
            )
            return

        # Rebind the Creator Model target so the model step and
        # readiness checks reflect saved settings without a process
        # restart. The response payload is deliberately unchanged
        # (frozen contract).
        self.chooser_state.rebind_model_target()

        self._send_json(
            {
                "settings": (
                    preflight_application_settings_payload(
                        state
                    )
                ),
            }
        )

    def _serve_preflight_models(
        self,
    ):
        factory = getattr(
            self.server,
            "model_catalog_factory",
            None,
        )

        if factory is None:
            self._send_json_error(
                "Model discovery is not configured",
                status=503,
            )
            return

        try:
            catalog = factory()

            models = tuple(
                catalog.list_models()
            )
        except (
            ModelCatalogUnavailable,
            TypeError,
            ValueError,
            RuntimeError,
        ) as exc:
            self._send_json_error(
                str(exc),
                status=503,
            )
            return

        self._send_json(
            {
                "models": [
                    asdict(model)
                    for model in models
                ],
            }
        )

    def _serve_preflight_recommendations(
        self,
    ):
        """
        Return advisory fitment for the current System Setup selections.

        Recommendations use only explicit deployment topology, provider-owned
        discovery/estimation, and local host telemetry. Model discovery state
        is never treated as lifecycle ownership.
        """

        factory = getattr(
            self.server,
            "hardware_snapshot_factory",
            None,
        )

        try:
            hardware = (
                factory()
                if factory is not None
                else LocalHardwareSnapshot()
            )

            if not isinstance(
                hardware,
                LocalHardwareSnapshot,
            ):
                raise TypeError(
                    "Local hardware telemetry "
                    "returned an invalid snapshot"
                )

            settings = (
                self.server
                .application_settings
                .state()
            )

            catalog = getattr(
                self.server,
                "speech_provider_catalog",
                None,
            )

            providers = (
                tuple(
                    catalog.list_providers()
                )
                if catalog is not None
                else ()
            )

            speech_workload_state = None

            speech_provider = getattr(
                settings,
                "speech_provider",
                None,
            )

            if (
                speech_provider is not None
                and speech_provider.deployment
                == "local"
            ):
                speech_descriptor = next(
                    (
                        provider
                        for provider
                        in providers
                        if (
                            provider.provider_id
                            == speech_provider.provider_id
                        )
                    ),
                    None,
                )

                state_resolver = getattr(
                    self.server,
                    (
                        "speech_workload_"
                        "state_resolver"
                    ),
                    None,
                )

                if (
                    speech_descriptor is not None
                    and (
                        speech_descriptor
                        .runtime_fitment
                        is not None
                    )
                    and state_resolver
                    is not None
                ):
                    try:
                        resolver = (
                            state_resolver(
                                speech_provider
                                .provider_id
                            )
                        )

                        speech_workload_state = (
                            resolver.inspect(
                                speech_provider,
                                speech_descriptor,
                            )
                        )

                    except (
                        AttributeError,
                        OSError,
                        TypeError,
                        ValueError,
                        RuntimeError,
                    ):
                        # Residency is optional advisory
                        # evidence. Failure to resolve it
                        # means unknown, never "absent".
                        speech_workload_state = None

            discovered_models = None
            model_workload_estimator = None

            model_provider = getattr(
                settings,
                "model_provider",
                None,
            )

            has_model_workload = (
                getattr(
                    settings,
                    "creator_model",
                    None,
                )
                is not None
                or getattr(
                    settings,
                    "chat_model",
                    None,
                )
                is not None
            )

            if (
                model_provider is not None
                and model_provider.deployment
                == "local"
                and has_model_workload
            ):
                model_catalog_factory = getattr(
                    self.server,
                    "model_catalog_factory",
                    None,
                )

                estimator_resolver = getattr(
                    self.server,
                    (
                        "model_workload_"
                        "estimator_resolver"
                    ),
                    None,
                )

                if (
                    model_catalog_factory
                    is not None
                    and estimator_resolver
                    is not None
                ):
                    try:
                        model_catalog = (
                            model_catalog_factory()
                        )

                        discovered_models = tuple(
                            model_catalog
                            .list_models()
                        )

                        model_workload_estimator = (
                            estimator_resolver(
                                model_provider
                                .provider_id
                            )
                        )

                    except (
                        ModelCatalogUnavailable,
                        TypeError,
                        ValueError,
                        RuntimeError,
                    ):
                        # Model fitment is optional advisory guidance.
                        # Discovery/resolver failure must not make the rest
                        # of System Setup recommendations unavailable.
                        discovered_models = None
                        model_workload_estimator = None

            recommendations = (
                build_system_fitment_recommendations(
                    settings,
                    hardware,
                    providers,
                    discovered_models=(
                        discovered_models
                    ),
                    model_workload_estimator=(
                        model_workload_estimator
                    ),
                    speech_workload_state=(
                        speech_workload_state
                    ),
                )
            )

        except (
            OSError,
            SpeechProviderCatalogUnavailable,
            TypeError,
            ValueError,
            RuntimeError,
        ) as exc:
            self._send_json_error(
                str(exc),
                status=503,
            )
            return

        self._send_json(
            {
                "recommendations": [
                    asdict(
                        recommendation
                    )
                    for recommendation
                    in recommendations
                ],
            }
        )

    def _serve_preflight_speech_status(
        self,
    ):
        """
        Report the saved speech provider's observable runtime status.

        This endpoint is read-only. It does not start, stop, install, load,
        unload, or reconfigure provider-owned resources.
        """

        settings = (
            self.server
            .application_settings
            .state()
        )

        selection = getattr(
            settings,
            "speech_provider",
            None,
        )

        if selection is None:
            self._send_json(
                {
                    "speech": {
                        "status": "not_configured",
                        "provider_id": None,
                        "endpoint_url": None,
                        "configured_model": None,
                        "reported_model": None,
                        "configured_attention": None,
                        "reported_attention": None,
                        "resource_id": None,
                        "notes": [],
                    },
                }
            )
            return

        resolver_factory = getattr(
            self.server,
            "speech_workload_state_resolver",
            None,
        )

        if resolver_factory is None:
            self._send_json(
                {
                    "speech": {
                        "status": "status_unavailable",
                        "provider_id": (
                            selection.provider_id
                        ),
                        "endpoint_url": (
                            selection.endpoint_url
                        ),
                        "configured_model": None,
                        "reported_model": None,
                        "configured_attention": None,
                        "reported_attention": None,
                        "resource_id": None,
                        "notes": [
                            (
                                "Speech provider status "
                                "discovery is unavailable."
                            ),
                        ],
                    },
                }
            )
            return

        try:
            resolver = resolver_factory(
                selection.provider_id
            )

            inspector = getattr(
                resolver,
                "inspect_status",
            )

            status = inspector(
                selection
            )

            payload = asdict(
                status
            )

        except (
            AttributeError,
            OSError,
            TypeError,
            ValueError,
            RuntimeError,
        ) as exc:
            message = str(
                exc
            ).strip()

            if not message:
                message = (
                    "Speech provider status "
                    "could not be checked."
                )

            self._send_json(
                {
                    "speech": {
                        "status": "status_unavailable",
                        "provider_id": (
                            selection.provider_id
                        ),
                        "endpoint_url": (
                            selection.endpoint_url
                        ),
                        "configured_model": None,
                        "reported_model": None,
                        "configured_attention": None,
                        "reported_attention": None,
                        "resource_id": None,
                        "notes": [
                            message,
                        ],
                    },
                }
            )
            return

        self._send_json(
            {
                "speech": payload,
            }
        )


    def _serve_preflight_hardware(
        self,
    ):
        """
        Return facts about the Companion AI host only.

        The injected factory may perform platform-specific telemetry, but this
        endpoint never discovers model processes, assigns workloads, launches
        services, or infers whether an endpoint is local.
        """

        factory = getattr(
            self.server,
            "hardware_snapshot_factory",
            None,
        )

        if factory is None:
            self._send_json_error(
                "Local hardware telemetry "
                "is not configured",
                status=503,
            )
            return

        try:
            snapshot = factory()
        except (
            OSError,
            TypeError,
            ValueError,
            RuntimeError,
        ) as exc:
            self._send_json_error(
                str(exc),
                status=503,
            )
            return

        if not isinstance(
            snapshot,
            LocalHardwareSnapshot,
        ):
            self._send_json_error(
                "Local hardware telemetry "
                "returned an invalid snapshot",
                status=503,
            )
            return

        system_memory = (
            asdict(
                snapshot.system_memory
            )
            if (
                snapshot.system_memory
                is not None
            )
            else None
        )

        self._send_json(
            {
                "hardware": {
                    "system_memory": (
                        system_memory
                    ),
                    "detected_accelerators": [
                        asdict(resource)
                        for resource
                        in (
                            snapshot
                            .detected_accelerators
                        )
                    ],
                    "accelerators": [
                        {
                            "backend": (
                                accelerator_backend(
                                    resource
                                )
                            ),
                            **asdict(resource),
                        }
                        for resource
                        in snapshot.accelerators
                    ],
                },
            }
        )


    def _serve_preflight_speech_providers(
        self,
    ):
        catalog = getattr(
            self.server,
            "speech_provider_catalog",
            None,
        )

        if catalog is None:
            self._send_json_error(
                "Speech provider catalog "
                "is unavailable",
                status=503,
            )
            return

        try:
            providers = tuple(
                catalog.list_providers()
            )
        except (
            SpeechProviderCatalogUnavailable
        ) as exc:
            self._send_json_error(
                str(exc),
                status=503,
            )
            return

        self._send_json(
            {
                "providers": [
                    asdict(provider)
                    for provider
                    in providers
                ],
            }
        )

    def _serve_file(
        self,
        path,
        *,
        content_type=None,
    ):
        """
        Serve one application-owned static asset.

        Routes choose the path explicitly; this helper does
        not translate arbitrary request paths into filesystem
        paths.
        """

        from pathlib import Path

        path = Path(path)

        try:
            content = path.read_bytes()
        except FileNotFoundError:
            self.send_error(404)
            return
        except OSError:
            self.send_error(500)
            return

        if content_type is None:
            content_type = {
                ".html": (
                    "text/html; charset=utf-8"
                ),
                ".js": (
                    "application/javascript; "
                    "charset=utf-8"
                ),
                ".css": (
                    "text/css; charset=utf-8"
                ),
            }.get(
                path.suffix.lower(),
                "application/octet-stream",
            )

        self.send_response(200)
        self.send_header(
            "Content-Type",
            content_type,
        )
        self.send_header(
            "Content-Length",
            str(len(content)),
        )
        self.end_headers()
        self.wfile.write(content)


    def do_GET(self):
        preflight_path = urlparse(
            self.path
        ).path

        if preflight_path == "/settings":
            self._serve_file(
                WEB_ROOT
                / "system_settings.html"
            )
            return

        if preflight_path == "/settings.js":
            self._serve_file(
                WEB_ROOT
                / "system_settings.js",
                content_type=(
                    "application/javascript"
                ),
            )
            return

        if preflight_path == "/api/settings":
            self._serve_preflight_settings()
            return

        if preflight_path == "/api/models":
            self._serve_preflight_models()
            return

        if (
            preflight_path
            == "/api/speech/providers"
        ):
            (
                self
                ._serve_preflight_speech_providers()
            )
            return

        if (
            preflight_path
            == "/api/speech/status"
        ):
            (
                self
                ._serve_preflight_speech_status()
            )
            return

        if (
            preflight_path
            == "/api/system/hardware"
        ):
            self._serve_preflight_hardware()
            return

        if (
            preflight_path
            == "/api/system/recommendations"
        ):
            (
                self
                ._serve_preflight_recommendations()
            )
            return

        parsed = urlparse(
            self.path
        )

        if parsed.path == "/":
            self._send_static(
                "chooser.html"
            )
            return

        if parsed.path == "/creator":
            if not (
                self.chooser_state
                .creator_state()
                .started()
                or (
                    self.chooser_state
                    .created_companion()
                    is not None
                )
            ):
                self._send_json_error(
                    "Companion creator has not "
                    "been started",
                    status=409,
                )
                return

            self._send_static(
                "creator.html"
            )
            return

        if parsed.path in (
            "/creator-core.js",
            "/creator-synthesis.js",
            "/creator-review.js",
            "/creator-voice.js",
            "/creator-state.js",
        ):
            self._send_static(
                parsed.path[1:]
            )
            return

        if parsed.path == "/chooser.js":
            self._send_static(
                "chooser.js"
            )
            return

        if parsed.path == "/styles.css":
            self._send_static(
                "styles.css"
            )
            return

        if (
            parsed.path
            == "/api/model/status"
        ):
            self._send_json(
                {
                    "model": (
                        self.chooser_state
                        .serialized_model_status()
                    ),
                }
            )
            return

        if (
            parsed.path
            == "/api/creator/completion"
        ):
            self._serve_creator_completion()
            return

        if (
            parsed.path
            == "/api/creator/state"
        ):
            self._serve_creator_state()
            return

        if (
            parsed.path
            == "/api/creator/drafts"
        ):
            try:
                drafts = (
                    self.chooser_state
                    .serialized_creator_drafts()
                )
            except (
                OSError,
                CreatorDraftStorageError,
            ):
                self._send_json_error(
                    "Could not load creator drafts",
                    status=500,
                )
                return

            self._send_json(
                {
                    "drafts": drafts,
                }
            )
            return

        if (
            parsed.path
            == "/api/creator/voice-candidates"
        ):
            try:
                candidates = (
                    self.chooser_state
                    .serialized_creator_voice_candidates()
                )
            except (
                CreatorVoiceCandidateSourceUnavailable
            ) as exc:
                self._send_json_error(
                    str(exc),
                    status=503,
                )
                return
            except RuntimeError as exc:
                self._send_json_error(
                    str(exc),
                    status=409,
                )
                return
            except (
                TypeError,
                ValueError,
            ):
                self._send_json_error(
                    "Creator voice candidate source "
                    "returned invalid data",
                    status=500,
                )
                return

            self._send_json(
                {
                    "candidates": candidates,
                }
            )
            return


        if parsed.path == "/api/companions":
            self._send_json(
                {
                    "companions": (
                        self.chooser_state
                        .serialized_companions()
                    )
                }
            )
            return

        if parsed.path == "/api/avatar":
            query = parse_qs(
                parsed.query
            )

            companion_ids = query.get(
                "companion_id",
                [],
            )

            if len(companion_ids) != 1:
                self._send_json_error(
                    "companion_id is required",
                    status=400,
                )
                return

            self._send_avatar(
                companion_ids[0]
            )
            return

        self.send_error(404)

    def do_POST(self):
        preflight_path = urlparse(
            self.path
        ).path

        if preflight_path == "/api/settings":
            self._handle_preflight_settings()
            return

        parsed = urlparse(
            self.path
        )

        if (
            parsed.path
            == "/api/creator/ready-audio"
        ):
            self._handle_creator_ready_audio()
            return

        if (
            parsed.path
            == "/api/model/check"
        ):
            self._handle_model_check()
            return

        if (
            parsed.path
            == "/api/creator/start"
        ):
            try:
                self.chooser_state.start_creator()
            except CompanionCreatorSynthesisUnavailable as exc:
                payload = {
                    "error": str(exc),
                }

                if exc.readiness is not None:
                    payload[
                        "readiness"
                    ] = (
                        _serialize_synthesis_readiness(
                            exc.readiness
                        )
                    )

                payload["model"] = (
                    self.chooser_state
                    .serialized_model_status()
                )

                self._send_json(
                    payload,
                    status=503,
                )
                return
            except RuntimeError as exc:
                self._send_json_error(
                    str(exc),
                    status=409,
                )
                return

            self._send_json(
                {
                    "creator": (
                        self.chooser_state
                        .creator_state()
                        .serialized_state()
                    ),
                }
            )
            return

        if (
            parsed.path
            == "/api/creator/drafts/delete"
        ):
            try:
                payload = self._read_json()
            except ValueError as exc:
                self._send_json_error(
                    str(exc),
                    status=400,
                )
                return

            allowed = {
                "draft_id",
            }

            unknown = (
                set(payload)
                - allowed
            )

            if unknown:
                self._send_json_error(
                    "Unknown creator draft deletion field: "
                    + sorted(unknown)[0],
                    status=400,
                )
                return

            draft_id = payload.get(
                "draft_id"
            )

            if (
                not isinstance(
                    draft_id,
                    str,
                )
                or not draft_id.strip()
            ):
                self._send_json_error(
                    "draft_id is required",
                    status=400,
                )
                return

            try:
                deleted_id = (
                    self.chooser_state
                    .delete_creator_draft(
                        draft_id
                    )
                )

            except FileNotFoundError:
                self._send_json_error(
                    "Creator draft not found",
                    status=404,
                )
                return

            except (
                TypeError,
                ValueError,
            ) as exc:
                self._send_json_error(
                    str(exc),
                    status=400,
                )
                return

            except (
                OSError,
                CreatorDraftStorageError,
                CompanionCreatorPersistenceError,
            ):
                self._send_json_error(
                    "Could not delete creator draft",
                    status=500,
                )
                return

            self.chooser_state.creator_gpu_swap_back_if_needed()

            self._send_json(
                {
                    "deleted": {
                        "draft_id": deleted_id,
                    },
                }
            )
            return

        if (
            parsed.path
            == "/api/creator/resume"
        ):
            try:
                payload = self._read_json()
            except ValueError as exc:
                self._send_json_error(
                    str(exc),
                    status=400,
                )
                return

            allowed = {
                "draft_id",
            }

            unknown = (
                set(payload)
                - allowed
            )

            if unknown:
                self._send_json_error(
                    "Unknown creator resume field: "
                    + sorted(unknown)[0],
                    status=400,
                )
                return

            draft_id = payload.get(
                "draft_id"
            )

            if (
                not isinstance(
                    draft_id,
                    str,
                )
                or not draft_id.strip()
            ):
                self._send_json_error(
                    "draft_id is required",
                    status=400,
                )
                return

            try:
                self.chooser_state.resume_creator(
                    draft_id
                )

            except CompanionCreatorSynthesisUnavailable as exc:
                response_payload = {
                    "error": str(exc),
                    "model": (
                        self.chooser_state
                        .serialized_model_status()
                    ),
                }

                if exc.readiness is not None:
                    response_payload[
                        "readiness"
                    ] = (
                        _serialize_synthesis_readiness(
                            exc.readiness
                        )
                    )

                self._send_json(
                    response_payload,
                    status=503,
                )
                return

            except FileNotFoundError:
                self._send_json_error(
                    "Creator draft not found",
                    status=404,
                )
                return

            except (
                TypeError,
                ValueError,
            ) as exc:
                self._send_json_error(
                    str(exc),
                    status=400,
                )
                return

            except CompanionCreatorPersistenceError:
                self._send_json_error(
                    "Could not restore creator draft",
                    status=500,
                )
                return

            except RuntimeError as exc:
                self._send_json_error(
                    str(exc),
                    status=409,
                )
                return

            self._send_json(
                {
                    "creator": (
                        self.chooser_state
                        .creator_state()
                        .serialized_state()
                    ),
                }
            )
            return

        if (
            parsed.path
            == "/api/creator/back"
        ):
            self._handle_creator_back()
            self.chooser_state.creator_gpu_swap_back_if_needed()
            return

        if (
            parsed.path
            == "/api/creator/answer"
        ):
            self._handle_creator_answer()
            return

        if (
            parsed.path
            == "/api/creator/skip"
        ):
            self._handle_creator_skip()
            return

        if (
            parsed.path
            == "/api/creator/retry"
        ):
            self._handle_creator_retry()
            return

        if (
            parsed.path
            == "/api/creator/create"
        ):
            self._handle_creator_create()
            self.chooser_state.creator_gpu_swap_back_if_needed()
            return



        if (
            parsed.path
            == "/api/creator/voice-design"
        ):
            self._handle_creator_voice_design()
            return

        if (
            parsed.path
            == "/api/creator/voice-candidates/keep"
        ):
            (
                self
                ._handle_creator_voice_candidate_keep()
            )
            return

        if (
            parsed.path
            == "/api/creator/voice-candidates/audition"
        ):
            (
                self
                ._handle_creator_voice_candidate_audition()
            )
            return

        if (
            parsed.path
            == "/api/creator/voice-candidates/accept"
        ):
            (
                self
                ._handle_creator_voice_candidate_accept()
            )
            return

        if (
            parsed.path
            == "/api/creator/voice-delivery/retry"
        ):
            (
                self
                ._handle_creator_voice_delivery_retry()
            )
            return

        if (
            parsed.path
            == "/api/creator/ready-greeting/retry"
        ):
            (
                self
                ._handle_creator_ready_greeting_retry()
            )
            return

        if (
            parsed.path
            == "/api/creator/voice/defer"
        ):
            self._handle_creator_voice_defer()
            self.chooser_state.creator_gpu_swap_back_if_needed()
            return
        if (
            parsed.path
            == "/api/creator/voice/no-voice"
        ):
            self._handle_creator_voice_no_voice()
            self.chooser_state.creator_gpu_swap_back_if_needed()
            return

        if (
            parsed.path
            == "/api/creator/voice-setup/flow"
        ):
            self._handle_creator_voice_setup_flow()
            return

        if (
            parsed.path
            == "/api/creator/review/accept"
        ):
            self._handle_creator_accept_review()
            return

        if (
            parsed.path
            == "/api/creator/review"
        ):
            self._handle_creator_review()
            return

        if (
            parsed.path
            == "/api/creator/continue"
        ):
            self._handle_creator_continue()
            return

        if parsed.path != "/api/select":
            self.send_error(404)
            return

        try:
            payload = self._read_json()
        except ValueError as exc:
            self._send_json_error(
                str(exc),
                status=400,
            )
            return

        companion_id = payload.get(
            "companion_id"
        )

        if (
            not isinstance(
                companion_id,
                str,
            )
            or not companion_id
        ):
            self._send_json_error(
                "companion_id is required",
                status=400,
            )
            return

        try:
            companion = (
                self.chooser_state.select(
                    companion_id
                )
            )
        except KeyError:
            self._send_json_error(
                "Companion not found",
                status=404,
            )
            return
        except CompanionModelUnavailable as exc:
            self._send_json_error(
                str(exc),
                status=503,
            )
            return
        except RuntimeError as exc:
            self._send_json_error(
                str(exc),
                status=409,
            )
            return

        self._send_json(
            {
                "selected": {
                    "id": companion.id,
                    "display_name": (
                        companion.display_name
                    ),
                }
            }
        )


def create_companion_chooser_server(
    companions,
    *,
    synthesis_backend=None,
    creator_ready_greeting_generator=None,
    model_info=None,
    draft_store=None,
    voice_catalog=None,
    creator_resource_lifecycle=None,
    creator_voice_auditioner=None,
    creator_voice_candidate_source=None,
    creator_voice_design_generator=None,
    creator_voice_canonical_asset_stager=None,
    creator_voice_canonical_asset_source=None,
    creator_voice_delivery_provisioner=None,
    creator_voice_gpu_swap=None,
    model_target_factory=None,
    host="127.0.0.1",
    port=0,
    application_settings=None,
    model_catalog_factory=None,
    model_workload_estimator_resolver=None,
    speech_provider_catalog=None,
    speech_workload_state_resolver=None,
    hardware_snapshot_factory=None,
):
    if draft_store is None:
        draft_store = CreatorDraftStore()

    state = CompanionChooserState(
        companions,
        synthesis_backend=synthesis_backend,
        creator_ready_greeting_generator=(
            creator_ready_greeting_generator
        ),
        model_info=model_info,
        draft_store=draft_store,
        voice_catalog=voice_catalog,
        creator_resource_lifecycle=(
            creator_resource_lifecycle
        ),
        creator_voice_auditioner=(
            creator_voice_auditioner
        ),
        creator_voice_candidate_source=(
            creator_voice_candidate_source
        ),
        creator_voice_design_generator=(
            creator_voice_design_generator
        ),
        creator_voice_canonical_asset_stager=(
            creator_voice_canonical_asset_stager
        ),
        creator_voice_canonical_asset_source=(
            creator_voice_canonical_asset_source
        ),
        creator_voice_delivery_provisioner=(
            creator_voice_delivery_provisioner
        ),
        creator_voice_gpu_swap=(
            creator_voice_gpu_swap
        ),
        model_target_factory=(
            model_target_factory
        ),
    )

    server = ThreadingHTTPServer(
        (host, port),
        CompanionChooserRequestHandler,
    )

    server.chooser_state = state

    server.application_settings = (
        application_settings
        if application_settings is not None
        else APPLICATION_SETTINGS
    )

    server.model_catalog_factory = (
        model_catalog_factory
    )

    if (
        model_workload_estimator_resolver
        is not None
        and not callable(
            model_workload_estimator_resolver
        )
    ):
        raise TypeError(
            "model_workload_estimator_resolver "
            "must be callable or None"
        )

    server.model_workload_estimator_resolver = (
        model_workload_estimator_resolver
    )

    server.speech_provider_catalog = (
        speech_provider_catalog
    )

    if (
        speech_workload_state_resolver
        is not None
        and not callable(
            speech_workload_state_resolver
        )
    ):
        raise TypeError(
            "speech_workload_state_resolver "
            "must be callable or None"
        )

    server.speech_workload_state_resolver = (
        speech_workload_state_resolver
    )

    if (
        hardware_snapshot_factory
        is not None
        and not callable(
            hardware_snapshot_factory
        )
    ):
        raise TypeError(
            "hardware_snapshot_factory "
            "must be callable or None"
        )

    server.hardware_snapshot_factory = (
        hardware_snapshot_factory
    )

    return server
