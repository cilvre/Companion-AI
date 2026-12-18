"""Increment 3b split of app/companion_chooser.py: ChooserStateCreatorMixin."""
from app.creator.session import (
    CreationSession,
)
from app.creator.creator_draft_storage import (
    CreatorDraftStorageError,
    CreatorDraftStore,
)

from app.chooser_shared import (
    CREATOR_STAGE_TITLES,
    CompanionCreatorPersistenceError,
    CompanionCreatorSynthesisUnavailable,
)


class ChooserStateCreatorMixin:
    """Concern mixin split out of CompanionChooserState."""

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
