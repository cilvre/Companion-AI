"""Increment 3a split of app/companion_chooser.py: ChooserCreatorFlowMixin."""
from app.creator.session import (
    CreationSession,
)
from app.creator.creator_draft import (
    CreatorDraft,
)
from app.creator.creator_draft_storage import (
    CreatorDraftStorageError,
    CreatorDraftStore,
)
from app.creator.ready_greeting_state import (
    CreatorReadyGreetingAttempt,
    CreatorReadyGreetingState,
    CreatorReadyGreetingStatus,
)
from app.creator.voice_delivery import (
    CreatorVoiceDeliveryAttempt,
    CreatorVoiceDeliveryState,
    CreatorVoiceDeliveryStatus,
)
from app.creator.voice_resolution import (
    CreatorVoiceSetupResolution,
)
from app.creator.voice_workspace import (
    CreatorVoiceSetupFlow,
    CreatorVoiceSetupWorkspace,
)
from app.creator.catalog import (
    DEFAULT_CREATOR_QUESTIONNAIRE,
)
from app.creator.flow import (
    DEFAULT_CREATION_STAGES,
    QUESTIONNAIRE_STAGE_IDS,
)
from app.creator.section_synthesis import (
    SectionSynthesisState,
    complete_section_synthesis_task,
    execute_section_synthesis_task,
    fail_section_synthesis_task,
    plan_confirmed_section,
    retry_synthesis_output as plan_retry_synthesis_output,
)
from app.creator.section_review import (
    build_section_review,
    restore_section_review,
)
from datetime import (
    datetime,
    timezone,
)
from uuid import uuid4

from app.chooser_shared import (
    CompanionCreatorPersistenceError,
)


class ChooserCreatorFlowMixin:
    """Concern mixin split out of CompanionCreatorWebState."""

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
