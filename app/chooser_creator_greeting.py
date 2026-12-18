"""Increment 3a split of app/companion_chooser.py: ChooserCreatorGreetingMixin."""
from app.creator.ready_greeting_state import (
    CreatorReadyGreetingAttempt,
    CreatorReadyGreetingState,
    CreatorReadyGreetingStatus,
)
from app.creator.ready_greeting import (
    ReadyGreetingGenerator,
    ReadyGreetingRequest,
    ReadyGreetingResult,
)

from app.chooser_shared import (
    CompanionCreatorPersistenceError,
)


class ChooserCreatorGreetingMixin:
    """Concern mixin split out of CompanionCreatorWebState."""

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
