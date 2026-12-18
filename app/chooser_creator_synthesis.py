"""Increment 3a split of app/companion_chooser.py: ChooserCreatorSynthesisMixin."""
from app.creator.flow import (
    DEFAULT_CREATION_STAGES,
    QUESTIONNAIRE_STAGE_IDS,
)
from app.creator.section_revision import (
    SectionInputSnapshot,
    confirm_section_revision,
)
from app.creator.synthesis import (
    SectionSynthesisBackend,
    SynthesisReadiness,
    SynthesisReadinessBackend,
)
from app.creator.section_synthesis import (
    SectionSynthesisState,
    complete_section_synthesis_task,
    execute_section_synthesis_task,
    fail_section_synthesis_task,
    plan_confirmed_section,
    retry_synthesis_output as plan_retry_synthesis_output,
)
from threading import Event, RLock, Thread
from dataclasses import asdict, dataclass

from app.chooser_shared import (
    CompanionCreatorProgressionBlocked,
    CompanionCreatorSynthesisUnavailable,
    MAX_CONSECUTIVE_SYNTHESIS_FAILURES,
    _serialize_creator_question,
)


class ChooserCreatorSynthesisMixin:
    """Concern mixin split out of CompanionCreatorWebState."""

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

    def synthesis_state(
        self,
    ) -> SectionSynthesisState | None:
        with self._lock:
            return self._synthesis_state
