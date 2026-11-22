from dataclasses import dataclass
import math
import unicodedata

from app.creator.flow import (
    CreationProgress,
    CreationStage,
    DEFAULT_CREATION_STAGES,
    QUESTIONNAIRE_STAGE_IDS,
    calculate_creation_progress,
)
from app.creator.questions import (
    QuestionDefinition,
    QuestionnaireDefinition,
    QuestionKind,
)


@dataclass(frozen=True)
class SectionProgress:
    """
    Resolution state for one questionnaire section.

    A question is resolved when it has either:
    - a validated answer, or
    - an explicit skip for an optional visible question.
    """

    stage_id: str
    visible_questions: int
    resolved_questions: int

    @property
    def fraction(self) -> float:
        if self.visible_questions == 0:
            return 1.0

        return (
            self.resolved_questions
            / self.visible_questions
        )

    @property
    def percent(self) -> int:
        return round(
            self.fraction * 100
        )

    @property
    def complete(self) -> bool:
        return (
            self.resolved_questions
            == self.visible_questions
        )


@dataclass(frozen=True)
class CreationSessionSnapshot:
    """
    Presentation-safe snapshot of creator state.

    The web layer should render this state rather than duplicating
    navigation or progress calculations.
    """

    current_stage_id: str
    current_stage_title: str
    current_question_id: str | None

    answers: dict
    skipped_question_ids: tuple[str, ...]
    completed_stage_ids: tuple[str, ...]

    section_progress: SectionProgress
    creation_progress: CreationProgress


def _normalize_short_text(
    value,
):
    if not isinstance(value, str):
        raise TypeError(
            "Text answer must be a string"
        )

    return " ".join(
        unicodedata.normalize(
            "NFKC",
            value,
        ).split()
    )


def _normalize_long_text(
    value,
):
    if not isinstance(value, str):
        raise TypeError(
            "Text answer must be a string"
        )

    normalized = unicodedata.normalize(
        "NFKC",
        value,
    )

    lines = [
        line.rstrip()
        for line in normalized.splitlines()
    ]

    while lines and not lines[0].strip():
        lines.pop(0)

    while lines and not lines[-1].strip():
        lines.pop()

    return "\n".join(lines)


def validate_question_answer(
    question,
    value,
):
    """
    Validate and normalize one answer according to its question kind.

    Optional questions are still answered explicitly. To intentionally
    leave one unanswered, callers use CreationSession.skip_question().
    """

    if not isinstance(
        question,
        QuestionDefinition,
    ):
        raise TypeError(
            "question must be a QuestionDefinition"
        )

    if question.kind is QuestionKind.SCALE:
        if (
            isinstance(value, bool)
            or not isinstance(value, int)
        ):
            raise TypeError(
                "Scale answer must be an integer "
                "from 1 through 5"
            )

        if not 1 <= value <= 5:
            raise ValueError(
                "Scale answer must be between "
                "1 and 5"
            )

        return value

    if question.kind is QuestionKind.SINGLE_CHOICE:
        if not isinstance(value, str):
            raise TypeError(
                "Single-choice answer must be "
                "a string"
            )

        allowed = {
            option.value
            for option in question.options
        }

        if value not in allowed:
            raise ValueError(
                "Answer is not an available "
                f"option for {question.id!r}"
            )

        return value

    if question.kind is QuestionKind.MULTI_CHOICE:
        if isinstance(value, str):
            raise TypeError(
                "Multi-choice answer must be "
                "a collection of option values"
            )

        try:
            selected = tuple(value)
        except TypeError as exc:
            raise TypeError(
                "Multi-choice answer must be "
                "a collection of option values"
            ) from exc

        if not all(
            isinstance(item, str)
            for item in selected
        ):
            raise TypeError(
                "Multi-choice option values "
                "must be strings"
            )

        if len(selected) != len(
            set(selected)
        ):
            raise ValueError(
                "Multi-choice answer contains "
                "duplicate values"
            )

        allowed = {
            option.value
            for option in question.options
        }

        unknown = (
            set(selected)
            - allowed
        )

        if unknown:
            raise ValueError(
                "Multi-choice answer contains "
                "an unavailable option"
            )

        if not selected:
            raise ValueError(
                "An empty multi-choice answer "
                "must be skipped explicitly"
            )

        if (
            question.min_selections is not None
            and len(selected)
            < question.min_selections
        ):
            raise ValueError(
                "Multi-choice answer requires at least "
                f"{question.min_selections} selections"
            )

        if (
            question.max_selections is not None
            and len(selected)
            > question.max_selections
        ):
            raise ValueError(
                "Multi-choice answer allows at most "
                f"{question.max_selections} selections"
            )

        # Store choices in question-definition order rather than browser
        # click order so identical answers serialize deterministically.
        selected_set = set(
            selected
        )

        return tuple(
            option.value
            for option in question.options
            if option.value in selected_set
        )

    if question.kind is QuestionKind.SHORT_TEXT:
        answer = _normalize_short_text(
            value
        )

        if not answer:
            raise ValueError(
                "A blank text answer must be "
                "skipped explicitly"
            )

        return answer

    if question.kind is QuestionKind.LONG_TEXT:
        answer = _normalize_long_text(
            value
        )

        if not answer.strip():
            raise ValueError(
                "A blank text answer must be "
                "skipped explicitly"
            )

        return answer

    raise RuntimeError(
        "Unhandled question kind"
    )


class CreationSession:
    """
    Mutable in-progress companion creation session.

    This object owns questionnaire navigation and progress truth. It
    does not create files, import the active runtime, synthesize a
    persona, or persist a companion.
    """

    def __init__(
        self,
        questionnaire,
        *,
        stages=DEFAULT_CREATION_STAGES,
    ):
        if not isinstance(
            questionnaire,
            QuestionnaireDefinition,
        ):
            raise TypeError(
                "questionnaire must be a "
                "QuestionnaireDefinition"
            )

        stages = tuple(
            stages
        )

        if not stages:
            raise ValueError(
                "Creation session requires "
                "at least one stage"
            )

        if not all(
            isinstance(
                stage,
                CreationStage,
            )
            for stage in stages
        ):
            raise TypeError(
                "stages must contain "
                "CreationStage records"
            )

        stage_ids = [
            stage.id
            for stage in stages
        ]

        if len(stage_ids) != len(
            set(stage_ids)
        ):
            raise ValueError(
                "Creation stage ids must be unique"
            )

        missing_stages = {
            question.stage_id
            for question in questionnaire.questions
            if question.stage_id not in stage_ids
        }

        if missing_stages:
            missing = sorted(
                missing_stages
            )[0]

            raise ValueError(
                "Questionnaire references a stage "
                "not present in this creation flow: "
                f"{missing!r}"
            )

        self._questionnaire = questionnaire
        self._stages = stages
        self._stage_by_id = {
            stage.id: stage
            for stage in stages
        }

        self._answers = {}
        self._skipped = set()
        self._completed_stages = set()

        self._current_stage_index = 0
        self._current_question_id = None

        self._overall_floor = 0.0

        self._select_initial_question()
        self._raise_overall_floor()

    @property
    def questionnaire(
        self,
    ):
        return self._questionnaire

    @property
    def stages(
        self,
    ):
        return self._stages

    @property
    def current_stage(
        self,
    ):
        return self._stages[
            self._current_stage_index
        ]

    @property
    def answers(
        self,
    ):
        return dict(
            self._answers
        )

    @property
    def skipped_question_ids(
        self,
    ):
        return tuple(
            sorted(
                self._skipped
            )
        )

    @property
    def completed_stage_ids(
        self,
    ):
        return tuple(
            stage.id
            for stage in self._stages
            if stage.id in self._completed_stages
        )

    def _stage_index(
        self,
        stage_id,
    ):
        for index, stage in enumerate(
            self._stages
        ):
            if stage.id == stage_id:
                return index

        raise KeyError(
            stage_id
        )

    def _visible_questions(
        self,
        stage_id,
    ):
        if stage_id not in QUESTIONNAIRE_STAGE_IDS:
            return ()

        return (
            self._questionnaire
            .visible_questions(
                stage_id,
                self._answers,
            )
        )

    def visible_questions(
        self,
        stage_id=None,
    ):
        if stage_id is None:
            stage_id = self.current_stage.id

        if stage_id not in self._stage_by_id:
            raise KeyError(
                stage_id
            )

        return self._visible_questions(
            stage_id
        )

    def _select_initial_question(
        self,
    ):
        visible = self._visible_questions(
            self.current_stage.id
        )

        self._current_question_id = (
            visible[0].id
            if visible
            else None
        )

    def current_question(
        self,
    ):
        if self._current_question_id is None:
            return None

        visible = self._visible_questions(
            self.current_stage.id
        )

        for question in visible:
            if (
                question.id
                == self._current_question_id
            ):
                return question

        return None

    def question(
        self,
        question_id,
    ):
        return self._questionnaire.question(
            question_id
        )

    def _question_resolved(
        self,
        question,
    ):
        return (
            question.id in self._answers
            or question.id in self._skipped
        )

    def section_progress(
        self,
        stage_id=None,
    ):
        if stage_id is None:
            stage_id = self.current_stage.id

        if stage_id not in self._stage_by_id:
            raise KeyError(
                stage_id
            )

        visible = self._visible_questions(
            stage_id
        )

        resolved = sum(
            1
            for question in visible
            if self._question_resolved(
                question
            )
        )

        return SectionProgress(
            stage_id=stage_id,
            visible_questions=len(
                visible
            ),
            resolved_questions=resolved,
        )

    def _raw_creation_progress(
        self,
    ):
        section = self.section_progress()

        return calculate_creation_progress(
            self._stages,
            current_stage_id=(
                self.current_stage.id
            ),
            completed_stage_ids=(
                self._completed_stages
            ),
            section_completed=(
                section.resolved_questions
            ),
            section_total=max(
                1,
                section.visible_questions,
            ),
            overall_floor=0.0,
        )

    def _raise_overall_floor(
        self,
    ):
        raw = self._raw_creation_progress()

        self._overall_floor = max(
            self._overall_floor,
            raw.overall_fraction,
        )

    def creation_progress(
        self,
    ):
        section = self.section_progress()

        return calculate_creation_progress(
            self._stages,
            current_stage_id=(
                self.current_stage.id
            ),
            completed_stage_ids=(
                self._completed_stages
            ),
            section_completed=(
                section.resolved_questions
            ),
            section_total=max(
                1,
                section.visible_questions,
            ),
            overall_floor=(
                self._overall_floor
            ),
        )

    def snapshot(
        self,
    ):
        current_question = (
            self.current_question()
        )

        return CreationSessionSnapshot(
            current_stage_id=(
                self.current_stage.id
            ),
            current_stage_title=(
                self.current_stage.title
            ),
            current_question_id=(
                current_question.id
                if current_question is not None
                else None
            ),
            answers=self.answers,
            skipped_question_ids=(
                self.skipped_question_ids
            ),
            completed_stage_ids=(
                self.completed_stage_ids
            ),
            section_progress=(
                self.section_progress()
            ),
            creation_progress=(
                self.creation_progress()
            ),
        )

    @classmethod
    def restore(
        cls,
        questionnaire,
        *,
        current_stage_id,
        current_question_id,
        answers,
        skipped_question_ids=(),
        completed_stage_ids=(),
        overall_floor=0.0,
        stages=DEFAULT_CREATION_STAGES,
    ):
        """
        Reconstruct one CreationSession from durable state.

        Persisted questionnaire data is replayed through the normal
        answer/skip validators so visibility, conditions, normalization,
        and hidden-answer cleanup remain authoritative.
        """

        session = cls(
            questionnaire,
            stages=stages,
        )

        try:
            restored_answers = dict(
                answers
            )
        except (
            TypeError,
            ValueError,
        ) as exc:
            raise TypeError(
                "answers must be a mapping"
            ) from exc

        skipped = tuple(
            skipped_question_ids
        )

        if len(
            skipped
        ) != len(
            set(
                skipped
            )
        ):
            raise ValueError(
                "skipped question ids must be unique"
            )

        if (
            set(
                restored_answers
            )
            & set(
                skipped
            )
        ):
            raise ValueError(
                "a restored creator question cannot "
                "be both answered and skipped"
            )

        known_question_ids = {
            question.id
            for question
            in questionnaire.questions
        }

        unknown_answer_ids = (
            set(
                restored_answers
            )
            - known_question_ids
        )

        if unknown_answer_ids:
            question_id = sorted(
                unknown_answer_ids
            )[0]

            raise ValueError(
                "restored creator answer references "
                "an unknown question: "
                f"{question_id!r}"
            )

        unknown_skipped_ids = (
            set(
                skipped
            )
            - known_question_ids
        )

        if unknown_skipped_ids:
            question_id = sorted(
                unknown_skipped_ids
            )[0]

            raise ValueError(
                "restored skipped state references "
                "an unknown question: "
                f"{question_id!r}"
            )

        skipped_set = set(
            skipped
        )

        for question in questionnaire.questions:
            if question.id in restored_answers:
                session.answer_question(
                    question.id,
                    restored_answers[
                        question.id
                    ],
                )

            elif question.id in skipped_set:
                session.skip_question(
                    question.id
                )

        if (
            session.answers
            != restored_answers
        ):
            raise ValueError(
                "restored creator answers are not "
                "canonical and currently visible"
            )

        if (
            set(
                session.skipped_question_ids
            )
            != skipped_set
        ):
            raise ValueError(
                "restored skipped questions are not "
                "currently valid"
            )

        try:
            stage_index = (
                session._stage_index(
                    current_stage_id
                )
            )
        except KeyError as exc:
            raise ValueError(
                "restored current stage is unknown"
            ) from exc

        completed = tuple(
            completed_stage_ids
        )

        if len(
            completed
        ) != len(
            set(
                completed
            )
        ):
            raise ValueError(
                "completed stage ids must be unique"
            )

        stage_order = tuple(
            stage.id
            for stage
            in session._stages
        )

        # Normal forward progress keeps completed stages immediately
        # behind the current stage. Backward review may temporarily put
        # the cursor inside that already-completed prefix. Both states
        # are valid as long as completion remains one contiguous prefix
        # and every stage before the current cursor is completed.
        if (
            completed
            != stage_order[
                :len(completed)
            ]
            or len(completed)
            < stage_index
        ):
            # A questionnaire reorder can insert new stages into a
            # durable draft's completed prefix. An inserted stage
            # counts as completed when every visible question is
            # already resolved (forward progress only advances past
            # fully answered sections), then the prefix rule is
            # re-checked before accepting the resume.
            repaired = [
                stage_id
                for stage_id
                in completed
            ]

            for stage_id in stage_order[:stage_index]:
                if stage_id in repaired:
                    continue

                if (
                    stage_id
                    in QUESTIONNAIRE_STAGE_IDS
                    and session.section_progress(
                        stage_id
                    ).complete
                ):
                    repaired.append(
                        stage_id
                    )

            completed = tuple(
                stage_id
                for stage_id
                in stage_order
                if stage_id in repaired
            )

            if (
                completed
                != stage_order[
                    :len(completed)
                ]
                or len(completed)
                < stage_index
            ):
                raise ValueError(
                    "restored completed stages do not "
                    "match the current creation stage"
                )

        session._completed_stages = set(
            completed
        )

        for stage_id in completed:
            if (
                stage_id
                in QUESTIONNAIRE_STAGE_IDS
                and not session.section_progress(
                    stage_id
                ).complete
            ):
                raise ValueError(
                    "restored completed questionnaire "
                    "stage is incomplete: "
                    f"{stage_id!r}"
                )

        session._current_stage_index = (
            stage_index
        )

        visible = (
            session._visible_questions(
                current_stage_id
            )
        )

        if (
            current_stage_id
            in QUESTIONNAIRE_STAGE_IDS
        ):
            visible_ids = {
                question.id
                for question
                in visible
            }

            if visible_ids:
                if (
                    current_question_id
                    not in visible_ids
                ):
                    if (
                        current_question_id
                        is not None
                        and current_question_id
                        not in known_question_ids
                    ):
                        raise ValueError(
                            "restored current question "
                            "is unknown: "
                            f"{current_question_id!r}"
                        )

                    # A questionnaire reorder can strand a durable
                    # cursor on a question that now belongs to a
                    # different stage. Repair to the first unresolved
                    # question of the stored stage instead of failing
                    # the resume; answers themselves are re-validated
                    # above and remain authoritative.
                    session._repair_current_question()
                else:
                    session._current_question_id = (
                        current_question_id
                    )

            else:
                if current_question_id is not None:
                    raise ValueError(
                        "restored current question exists "
                        "for a stage with no visible questions"
                    )

                session._current_question_id = None

        else:
            if current_question_id is not None:
                raise ValueError(
                    "non-questionnaire restored stage "
                    "cannot have a current question"
                )

            session._current_question_id = None

        if (
            isinstance(
                overall_floor,
                bool,
            )
            or not isinstance(
                overall_floor,
                (int, float),
            )
            or not 0.0
            <= overall_floor
            <= 1.0
        ):
            raise ValueError(
                "overall_floor must be a number "
                "from 0.0 through 1.0"
            )

        raw_progress = (
            session
            ._raw_creation_progress()
            .overall_fraction
        )

        if overall_floor < raw_progress:
            raise ValueError(
                "restored overall progress floor "
                "is below current raw progress"
            )

        session._overall_floor = float(
            overall_floor
        )

        return session

    def _invalidate_from_stage(
        self,
        stage_id,
    ):
        start = self._stage_index(
            stage_id
        )

        invalidated = {
            stage.id
            for stage in self._stages[
                start:
            ]
        }

        self._completed_stages.difference_update(
            invalidated
        )

    def _remove_hidden_answers(
        self,
    ):
        """
        Remove stale answers/skips for questions that are no longer
        visible after an upstream answer changed.
        """

        changed = True

        while changed:
            changed = False

            visible_ids = {
                question.id
                for stage in self._stages
                for question in (
                    self._visible_questions(
                        stage.id
                    )
                )
            }

            stale_answers = (
                set(self._answers)
                - visible_ids
            )

            stale_skips = (
                self._skipped
                - visible_ids
            )

            if stale_answers:
                for question_id in stale_answers:
                    self._answers.pop(
                        question_id,
                        None,
                    )

                changed = True

            if stale_skips:
                self._skipped.difference_update(
                    stale_skips
                )

                changed = True

    def _repair_current_question(
        self,
    ):
        visible = self._visible_questions(
            self.current_stage.id
        )

        if not visible:
            self._current_question_id = None
            return

        visible_ids = {
            question.id
            for question in visible
        }

        if (
            self._current_question_id
            in visible_ids
        ):
            return

        unresolved = [
            question
            for question in visible
            if not self._question_resolved(
                question
            )
        ]

        self._current_question_id = (
            unresolved[0].id
            if unresolved
            else visible[-1].id
        )

    def answer_question(
        self,
        question_id,
        value,
    ):
        question = self.question(
            question_id
        )

        visible_ids = {
            item.id
            for item in self._visible_questions(
                question.stage_id
            )
        }

        if question.id not in visible_ids:
            raise ValueError(
                "Cannot answer a question that "
                "is not currently visible"
            )

        normalized = validate_question_answer(
            question,
            value,
        )

        # Browsing backward through existing answers must not invalidate
        # downstream completion merely because the user confirms the
        # exact same value again.
        if (
            question.id
            in self._answers
            and question.id
            not in self._skipped
            and self._answers[
                question.id
            ] == normalized
        ):
            return normalized

        self._answers[
            question.id
        ] = normalized

        self._skipped.discard(
            question.id
        )

        self._invalidate_from_stage(
            question.stage_id
        )

        self._remove_hidden_answers()
        self._repair_current_question()
        self._raise_overall_floor()

        return normalized

    def skip_question(
        self,
        question_id,
    ):
        question = self.question(
            question_id
        )

        if question.required:
            raise ValueError(
                "Required questions cannot "
                "be skipped"
            )

        visible_ids = {
            item.id
            for item in self._visible_questions(
                question.stage_id
            )
        }

        if question.id not in visible_ids:
            raise ValueError(
                "Cannot skip a question that "
                "is not currently visible"
            )

        # Reconfirming an existing skip is navigation, not a
        # semantic edit, so it must not invalidate later work.
        if (
            question.id
            in self._skipped
            and question.id
            not in self._answers
        ):
            return

        self._answers.pop(
            question.id,
            None,
        )

        self._skipped.add(
            question.id
        )

        self._invalidate_from_stage(
            question.stage_id
        )

        self._remove_hidden_answers()
        self._repair_current_question()
        self._raise_overall_floor()

    def go_to_question(
        self,
        question_id,
    ):
        question = self.question(
            question_id
        )

        stage_index = self._stage_index(
            question.stage_id
        )

        visible_ids = {
            item.id
            for item in self._visible_questions(
                question.stage_id
            )
        }

        if question.id not in visible_ids:
            raise ValueError(
                "Cannot navigate to a question "
                "that is not currently visible"
            )

        self._current_stage_index = (
            stage_index
        )

        self._current_question_id = (
            question.id
        )

        self._raise_overall_floor()

    def complete_current_stage(
        self,
    ):
        stage = self.current_stage

        if (
            stage.id
            in QUESTIONNAIRE_STAGE_IDS
        ):
            progress = self.section_progress(
                stage.id
            )

            if not progress.complete:
                raise ValueError(
                    "Current questionnaire section "
                    "is not complete"
                )

        self._completed_stages.add(
            stage.id
        )

        self._raise_overall_floor()

    def next(
        self,
    ):
        stage = self.current_stage

        if stage.id in QUESTIONNAIRE_STAGE_IDS:
            visible = list(
                self._visible_questions(
                    stage.id
                )
            )

            current = self.current_question()

            if current is not None:
                if not self._question_resolved(
                    current
                ):
                    raise ValueError(
                        "Current question must be "
                        "answered or skipped first"
                    )

                current_index = next(
                    index
                    for index, question in enumerate(
                        visible
                    )
                    if question.id == current.id
                )

                if (
                    current_index + 1
                    < len(visible)
                ):
                    self._current_question_id = (
                        visible[
                            current_index + 1
                        ].id
                    )

                    self._raise_overall_floor()
                    return

            self.complete_current_stage()

        elif stage.id not in self._completed_stages:
            raise ValueError(
                "Current creation stage must be "
                "completed before continuing"
            )

        if (
            self._current_stage_index
            >= len(self._stages) - 1
        ):
            return

        self._current_stage_index += 1
        self._select_initial_question()
        self._raise_overall_floor()

    def back(
        self,
    ):
        stage = self.current_stage

        if stage.id in QUESTIONNAIRE_STAGE_IDS:
            visible = list(
                self._visible_questions(
                    stage.id
                )
            )

            current = self.current_question()

            if (
                current is not None
                and visible
            ):
                current_index = next(
                    index
                    for index, question in enumerate(
                        visible
                    )
                    if question.id == current.id
                )

                if current_index > 0:
                    self._current_question_id = (
                        visible[
                            current_index - 1
                        ].id
                    )
                    return

        if self._current_stage_index == 0:
            return

        self._current_stage_index -= 1

        visible = self._visible_questions(
            self.current_stage.id
        )

        self._current_question_id = (
            visible[-1].id
            if visible
            else None
        )

    def mark_current_stage_complete(
        self,
    ):
        """
        Complete a non-questionnaire stage.

        Persona synthesis, review, and final persistence will eventually
        call this only after their authoritative work succeeds.
        """

        if (
            self.current_stage.id
            in QUESTIONNAIRE_STAGE_IDS
        ):
            raise ValueError(
                "Questionnaire stages must be "
                "completed through their questions"
            )

        self._completed_stages.add(
            self.current_stage.id
        )

        self._raise_overall_floor()
