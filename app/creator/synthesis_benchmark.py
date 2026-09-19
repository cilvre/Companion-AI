from dataclasses import dataclass
import time
from typing import Iterable

from app.creator.catalog import (
    DEFAULT_CREATOR_QUESTIONNAIRE,
)
from app.creator.flow import (
    DEFAULT_CREATION_STAGES,
    QUESTIONNAIRE_STAGE_IDS,
)
from app.creator.openai_synthesis import (
    OpenAICompatibleSynthesisBackend,
    SynthesisGenerationMetadata,
)
from app.creator.section_generation import (
    SectionGenerationStatus,
)
from app.creator.section_ownership import (
    SynthesisOutput,
)
from app.creator.section_revision import (
    SectionInputSnapshot,
    confirm_section_revision,
)
from app.creator.section_review import (
    build_section_review,
)
from app.creator.section_synthesis import (
    SectionSynthesisState,
    complete_section_synthesis_task,
    execute_section_synthesis_task,
    fail_section_synthesis_task,
    plan_confirmed_section,
)
from app.creator.session import (
    CreationSession,
)
from app.creator.synthesis import (
    PersonaSynthesisResult,
    SectionSynthesisRequest,
)


_QUESTIONNAIRE_STAGE_ORDER = tuple(
    stage.id
    for stage in DEFAULT_CREATION_STAGES
    if stage.id in QUESTIONNAIRE_STAGE_IDS
)


@dataclass(frozen=True)
class SynthesisBenchmarkCase:
    """
    One complete production-questionnaire workload.

    The case contains real questionnaire answers/skips rather than a
    preconstructed synthesis request. The runner must derive every model
    request through the production ownership/provenance/orchestration path.
    """

    id: str
    answers: tuple[
        tuple[str, object],
        ...,
    ]
    skipped_question_ids: tuple[
        str,
        ...,
    ] = ()

    __hash__ = None

    def __post_init__(
        self,
    ):
        if (
            not isinstance(
                self.id,
                str,
            )
            or not self.id.strip()
        ):
            raise ValueError(
                "benchmark case id is required"
            )

        if not isinstance(
            self.answers,
            tuple,
        ):
            raise TypeError(
                "answers must be an immutable tuple"
            )

        cleaned_answers = []

        for item in self.answers:
            if (
                not isinstance(
                    item,
                    tuple,
                )
                or len(item) != 2
            ):
                raise TypeError(
                    "answers must contain "
                    "(question_id, value) pairs"
                )

            question_id = item[0]

            if (
                not isinstance(
                    question_id,
                    str,
                )
                or not question_id.strip()
            ):
                raise ValueError(
                    "benchmark answer question id "
                    "is required"
                )

            cleaned_answers.append(
                (
                    question_id.strip(),
                    item[1],
                )
            )

        answer_ids = [
            question_id
            for question_id, _value
            in cleaned_answers
        ]

        if len(
            answer_ids
        ) != len(
            set(
                answer_ids
            )
        ):
            raise ValueError(
                "benchmark answers contain "
                "duplicate question ids"
            )

        if not isinstance(
            self.skipped_question_ids,
            tuple,
        ):
            raise TypeError(
                "skipped_question_ids must be "
                "an immutable tuple"
            )

        cleaned_skipped = tuple(
            sorted(
                question_id.strip()
                for question_id
                in self.skipped_question_ids
                if (
                    isinstance(
                        question_id,
                        str,
                    )
                    and question_id.strip()
                )
            )
        )

        if len(
            cleaned_skipped
        ) != len(
            self.skipped_question_ids
        ):
            raise ValueError(
                "benchmark skipped question ids "
                "must be nonblank strings"
            )

        if len(
            cleaned_skipped
        ) != len(
            set(
                cleaned_skipped
            )
        ):
            raise ValueError(
                "benchmark skipped question ids "
                "must be unique"
            )

        if (
            set(
                answer_ids
            )
            & set(
                cleaned_skipped
            )
        ):
            raise ValueError(
                "benchmark question cannot be "
                "both answered and skipped"
            )

        object.__setattr__(
            self,
            "id",
            self.id.strip(),
        )

        object.__setattr__(
            self,
            "answers",
            tuple(
                sorted(
                    cleaned_answers,
                    key=lambda item: item[0],
                )
            ),
        )

        object.__setattr__(
            self,
            "skipped_question_ids",
            cleaned_skipped,
        )

    def answer_mapping(
        self,
    ):
        return dict(
            self.answers
        )


@dataclass(frozen=True)
class SynthesisBenchmarkOutputResult:
    """
    Evidence for one isolated production synthesis output.
    """

    output: SynthesisOutput
    generated: bool
    succeeded: bool
    request: SectionSynthesisRequest | None
    text: str | None
    metadata: SynthesisGenerationMetadata | None
    raw_content: str | None = None
    error_type: str | None = None
    error_message: str | None = None

    __hash__ = None

    def __post_init__(
        self,
    ):
        if not isinstance(
            self.output,
            SynthesisOutput,
        ):
            raise TypeError(
                "output must be a SynthesisOutput"
            )

        if not isinstance(
            self.generated,
            bool,
        ):
            raise TypeError(
                "generated must be boolean"
            )

        if not isinstance(
            self.succeeded,
            bool,
        ):
            raise TypeError(
                "succeeded must be boolean"
            )

        if self.generated:
            if not isinstance(
                self.request,
                SectionSynthesisRequest,
            ):
                raise ValueError(
                    "generated output requires "
                    "its SectionSynthesisRequest"
                )

            if (
                self.request.output
                is not self.output
            ):
                raise ValueError(
                    "benchmark request belongs to "
                    "a different output"
                )

        elif self.request is not None:
            raise ValueError(
                "deterministic output cannot "
                "contain a model request"
            )

        if self.succeeded:
            if (
                self.error_type is not None
                or self.error_message is not None
            ):
                raise ValueError(
                    "successful output cannot "
                    "contain an error"
                )

            if (
                self.generated
                and (
                    not isinstance(
                        self.text,
                        str,
                    )
                    or not self.text.strip()
                )
            ):
                raise ValueError(
                    "successful generated output "
                    "requires nonblank text"
                )

        else:
            if self.text is not None:
                raise ValueError(
                    "failed output cannot contain text"
                )

            if not self.error_type:
                raise ValueError(
                    "failed output requires error_type"
                )


@dataclass(frozen=True)
class SynthesisBenchmarkResult:
    case_id: str
    succeeded: bool
    synthesis: PersonaSynthesisResult | None
    outputs: tuple[
        SynthesisBenchmarkOutputResult,
        ...,
    ]
    elapsed_seconds: float
    error_type: str | None = None
    error_message: str | None = None

    __hash__ = None

    def __post_init__(
        self,
    ):
        if not isinstance(
            self.outputs,
            tuple,
        ):
            raise TypeError(
                "outputs must be an immutable tuple"
            )

        if not all(
            isinstance(
                output,
                SynthesisBenchmarkOutputResult,
            )
            for output
            in self.outputs
        ):
            raise TypeError(
                "outputs must contain "
                "SynthesisBenchmarkOutputResult values"
            )

        output_ids = [
            output.output
            for output in self.outputs
        ]

        if len(
            output_ids
        ) != len(
            set(
                output_ids
            )
        ):
            raise ValueError(
                "benchmark result contains "
                "duplicate outputs"
            )

        if self.succeeded:
            if not isinstance(
                self.synthesis,
                PersonaSynthesisResult,
            ):
                raise ValueError(
                    "successful benchmark result "
                    "requires synthesis"
                )

            if not all(
                output.succeeded
                for output
                in self.outputs
            ):
                raise ValueError(
                    "successful benchmark result "
                    "cannot contain failed outputs"
                )

            if (
                self.error_type is not None
                or self.error_message is not None
            ):
                raise ValueError(
                    "successful benchmark result "
                    "cannot contain an error"
                )

        else:
            if self.synthesis is not None:
                raise ValueError(
                    "failed benchmark result cannot "
                    "contain synthesis"
                )

            if not self.error_type:
                raise ValueError(
                    "failed benchmark result requires "
                    "error_type"
                )


@dataclass(frozen=True)
class SynthesisBenchmarkRun:
    results: tuple[
        SynthesisBenchmarkResult,
        ...,
    ]

    @property
    def total_cases(
        self,
    ):
        return len(
            self.results
        )

    @property
    def successful_cases(
        self,
    ):
        return sum(
            result.succeeded
            for result
            in self.results
        )

    @property
    def failed_cases(
        self,
    ):
        return (
            self.total_cases
            - self.successful_cases
        )

    @property
    def contract_success_rate(
        self,
    ):
        if not self.results:
            return 0.0

        return (
            self.successful_cases
            / self.total_cases
        )

    @property
    def generated_requests(
        self,
    ):
        return sum(
            output.generated
            for result
            in self.results
            for output
            in result.outputs
        )

    @property
    def successful_outputs(
        self,
    ):
        return sum(
            output.succeeded
            for result
            in self.results
            for output
            in result.outputs
        )

    @property
    def failed_outputs(
        self,
    ):
        return sum(
            not output.succeeded
            for result
            in self.results
            for output
            in result.outputs
        )


def _build_session(
    case,
):
    session = CreationSession(
        DEFAULT_CREATOR_QUESTIONNAIRE
    )

    answers = case.answer_mapping()

    skipped = set(
        case.skipped_question_ids
    )

    consumed = set()

    for stage_id in (
        _QUESTIONNAIRE_STAGE_ORDER
    ):
        while True:
            visible = (
                session.visible_questions(
                    stage_id
                )
            )

            unresolved = [
                question
                for question in visible
                if question.id not in consumed
            ]

            if not unresolved:
                break

            question = unresolved[0]

            if question.id in answers:
                session.answer_question(
                    question.id,
                    answers[
                        question.id
                    ],
                )

                consumed.add(
                    question.id
                )

                continue

            if question.id in skipped:
                session.skip_question(
                    question.id
                )

                consumed.add(
                    question.id
                )

                continue

            raise ValueError(
                "benchmark case "
                f"{case.id!r} leaves visible "
                "question unresolved: "
                f"{question.id!r}"
            )

    supplied = (
        set(
            answers
        )
        | skipped
    )

    unused = (
        supplied
        - consumed
    )

    if unused:
        question_id = sorted(
            unused
        )[0]

        raise ValueError(
            "benchmark case "
            f"{case.id!r} supplies hidden "
            "or unknown question: "
            f"{question_id!r}"
        )

    return session


def _section_snapshot(
    session,
    stage_id,
):
    questions = (
        session.questionnaire
        .questions_for_stage(
            stage_id
        )
    )

    answers = (
        session.answers
    )

    skipped = set(
        session.skipped_question_ids
    )

    return SectionInputSnapshot.capture(
        stage_id,
        {
            question.id: answers[
                question.id
            ]
            for question
            in questions
            if question.id in answers
        },
        skipped_question_ids=tuple(
            question.id
            for question
            in questions
            if question.id in skipped
        ),
    )


def _failed_case_result(
    case,
    started,
    exc,
):
    return SynthesisBenchmarkResult(
        case_id=case.id,
        succeeded=False,
        synthesis=None,
        outputs=(),
        elapsed_seconds=(
            time.monotonic()
            - started
        ),
        error_type=(
            type(exc).__name__
        ),
        error_message=(
            str(
                exc
            )
            or type(
                exc
            ).__name__
        ),
    )


def _run_case(
    backend,
    case,
):
    started = time.monotonic()

    try:
        session = _build_session(
            case
        )

        revisions = {}

        state = (
            SectionSynthesisState.empty()
        )

        output_results = {}

        for stage_id in (
            _QUESTIONNAIRE_STAGE_ORDER
        ):
            revision = (
                confirm_section_revision(
                    _section_snapshot(
                        session,
                        stage_id,
                    )
                )
            )

            revisions[
                stage_id
            ] = revision

            plan = (
                plan_confirmed_section(
                    session.questionnaire,
                    revision,
                    revisions,
                    state,
                )
            )

            state = plan.state

            for task in plan.tasks:
                try:
                    result = (
                        execute_section_synthesis_task(
                            backend,
                            task,
                        )
                    )

                except Exception as exc:
                    metadata = (
                        backend
                        .last_generation_metadata
                    )

                    state = (
                        fail_section_synthesis_task(
                            session.questionnaire,
                            revisions,
                            state,
                            task,
                            exc,
                        )
                    )

                    output_results[
                        task.output
                    ] = (
                        SynthesisBenchmarkOutputResult(
                            output=task.output,
                            generated=True,
                            succeeded=False,
                            request=task.request,
                            text=None,
                            metadata=metadata,
                            raw_content=getattr(
                                exc,
                                "raw_content",
                                None,
                            ),
                            error_type=(
                                type(
                                    exc
                                ).__name__
                            ),
                            error_message=(
                                str(
                                    exc
                                )
                                or type(
                                    exc
                                ).__name__
                            ),
                        )
                    )

                    continue

                metadata = (
                    backend
                    .last_generation_metadata
                )

                state = (
                    complete_section_synthesis_task(
                        session.questionnaire,
                        revisions,
                        state,
                        task,
                        result,
                    )
                )

                output_results[
                    task.output
                ] = (
                    SynthesisBenchmarkOutputResult(
                        output=task.output,
                        generated=True,
                        succeeded=True,
                        request=task.request,
                        text=result.text,
                        metadata=metadata,
                    )
                )

        for output in SynthesisOutput:
            if output in output_results:
                continue

            generation = (
                state.generation(
                    output
                )
            )

            if (
                generation.status
                is SectionGenerationStatus.READY
            ):
                output_results[
                    output
                ] = (
                    SynthesisBenchmarkOutputResult(
                        output=output,
                        generated=False,
                        succeeded=True,
                        request=None,
                        text=generation.text,
                        metadata=None,
                    )
                )

                continue

            output_results[
                output
            ] = (
                SynthesisBenchmarkOutputResult(
                    output=output,
                    generated=False,
                    succeeded=False,
                    request=None,
                    text=None,
                    metadata=None,
                    error_type=(
                        "SectionGenerationIncomplete"
                    ),
                    error_message=(
                        "Synthesis output "
                        f"{output.value!r} ended "
                        "in state "
                        f"{generation.status.value!r}"
                    ),
                )
            )

        outputs = tuple(
            output_results[
                output
            ]
            for output
            in SynthesisOutput
        )

        failed = [
            output
            for output
            in outputs
            if not output.succeeded
        ]

        if failed:
            first = failed[0]

            return SynthesisBenchmarkResult(
                case_id=case.id,
                succeeded=False,
                synthesis=None,
                outputs=outputs,
                elapsed_seconds=(
                    time.monotonic()
                    - started
                ),
                error_type=(
                    first.error_type
                ),
                error_message=(
                    f"{first.output.value}: "
                    f"{first.error_message}"
                ),
            )

        try:
            review = build_section_review(
                session,
                revisions,
                state,
            )

        except Exception as exc:
            return SynthesisBenchmarkResult(
                case_id=case.id,
                succeeded=False,
                synthesis=None,
                outputs=outputs,
                elapsed_seconds=(
                    time.monotonic()
                    - started
                ),
                error_type=(
                    type(
                        exc
                    ).__name__
                ),
                error_message=(
                    str(
                        exc
                    )
                    or type(
                        exc
                    ).__name__
                ),
            )

        return SynthesisBenchmarkResult(
            case_id=case.id,
            succeeded=True,
            synthesis=review.synthesis,
            outputs=outputs,
            elapsed_seconds=(
                time.monotonic()
                - started
            ),
        )

    except Exception as exc:
        return _failed_case_result(
            case,
            started,
            exc,
        )


def run_synthesis_benchmark(
    backend,
    cases: Iterable[
        SynthesisBenchmarkCase
    ],
):
    """
    Run benchmark cases through the production isolated synthesis path.

    Cases begin as real questionnaire input. Production section ownership,
    semantic provenance, task planning, the real section backend, generation
    settlement, deterministic empty-domain handling, and final review assembly
    all remain authoritative.

    Contract-invalid model output fails only its output/case and does not abort
    later benchmark cases.
    """

    if not isinstance(
        backend,
        OpenAICompatibleSynthesisBackend,
    ):
        raise TypeError(
            "backend must be an "
            "OpenAICompatibleSynthesisBackend"
        )

    results = []

    for case in cases:
        if not isinstance(
            case,
            SynthesisBenchmarkCase,
        ):
            raise TypeError(
                "cases must contain "
                "SynthesisBenchmarkCase records"
            )

        results.append(
            _run_case(
                backend,
                case,
            )
        )

    return SynthesisBenchmarkRun(
        results=tuple(
            results
        )
    )
