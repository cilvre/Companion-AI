"""Increment 3b split of app/companion_chooser.py: ChooserStateGreetingMixin."""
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
from threading import Event, RLock, Thread

from app.chooser_shared import (
    CompanionCreatorPersistenceError,
)


class ChooserStateGreetingMixin:
    """Concern mixin split out of CompanionChooserState."""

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
