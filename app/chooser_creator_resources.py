"""Increment 3a split of app/companion_chooser.py: ChooserCreatorResourcesMixin."""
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
from datetime import (
    datetime,
    timezone,
)

from app.chooser_shared import (
    CompanionCreatorPersistenceError,
    CompanionCreatorSynthesisUnavailable,
)


class ChooserCreatorResourcesMixin:
    """Concern mixin split out of CompanionCreatorWebState."""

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
