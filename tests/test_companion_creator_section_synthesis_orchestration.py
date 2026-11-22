import pytest

from app.creator.catalog import (
    DEFAULT_CREATOR_QUESTIONNAIRE,
)
from app.creator.questions import (
    AnswerBinding,
    BindingMode,
    QuestionDefinition,
    QuestionKind,
    QuestionnaireDefinition,
    question_is_visible,
)
from app.creator.section_generation import (
    SectionGeneration,
    SectionGenerationStatus,
    begin_section_generation,
    fail_section_generation,
    mark_section_generation_stale,
)
from app.creator.section_ownership import (
    SynthesisOutput,
)
from app.creator.section_revision import (
    SectionInputSnapshot,
    confirm_section_revision,
)
from app.creator.section_synthesis import (
    SectionSynthesisState,
    assemble_persona_synthesis_result,
    complete_section_synthesis_task,
    execute_section_synthesis_task,
    fail_section_synthesis_task,
    plan_confirmed_section,
    retry_failed_output,
)
from app.creator.session import (
    validate_question_answer,
)
from app.creator.synthesis import (
    PersonaSynthesisResult,
    SectionSynthesisResult,
)


CONTROL_VALUES = {
    "something_else",
    "none_fit",
}


def _default_answer(
    question,
):
    if question.kind is QuestionKind.SCALE:
        return 3

    if (
        question.kind
        is QuestionKind.SINGLE_CHOICE
    ):
        return next(
            option.value
            for option
            in question.options
            if option.value
            not in CONTROL_VALUES
        )

    if (
        question.kind
        is QuestionKind.MULTI_CHOICE
    ):
        options = [
            option.value
            for option
            in question.options
            if option.value
            not in CONTROL_VALUES
        ]

        count = (
            question.min_selections
            or 1
        )

        return tuple(
            options[
                :count
            ]
        )

    if question.kind in (
        QuestionKind.SHORT_TEXT,
        QuestionKind.LONG_TEXT,
    ):
        return (
            f"{question.id} detail"
        )

    raise RuntimeError(
        "Unhandled question kind"
    )


def _resolved_answers(
    *,
    overrides=None,
):
    overrides = dict(
        overrides
        or {}
    )

    answers = {}
    normalized = {}

    for question in (
        DEFAULT_CREATOR_QUESTIONNAIRE
        .questions
    ):
        if not question_is_visible(
            question,
            normalized,
        ):
            continue

        raw = overrides.get(
            question.id,
            _default_answer(
                question
            ),
        )

        value = validate_question_answer(
            question,
            raw,
        )

        answers[
            question.id
        ] = value

        normalized[
            question.id
        ] = value

    return answers


def _snapshot(
    stage_id,
    answers,
):
    stage_answers = {
        question.id: answers[
            question.id
        ]
        for question
        in (
            DEFAULT_CREATOR_QUESTIONNAIRE
            .questions_for_stage(
                stage_id
            )
        )
        if question.id
        in answers
    }

    return SectionInputSnapshot.capture(
        stage_id,
        stage_answers,
    )


def _revision(
    stage_id,
    answers,
    previous=None,
):
    return confirm_section_revision(
        _snapshot(
            stage_id,
            answers,
        ),
        previous,
    )


class RecordingBackend:
    def __init__(
        self,
        *,
        fail=False,
    ):
        self.calls = []
        self.fail = fail

    def synthesize_section(
        self,
        request,
    ):
        self.calls.append(
            request.output
        )

        if self.fail:
            raise RuntimeError(
                "model unavailable"
            )

        return SectionSynthesisResult(
            output=request.output,
            text=(
                f"{request.output.value} prose"
            ),
        )


def _execute_plan(
    plan,
    revisions,
    backend,
    questionnaire=(
        DEFAULT_CREATOR_QUESTIONNAIRE
    ),
):
    state = plan.state

    for task in plan.tasks:
        result = (
            execute_section_synthesis_task(
                backend,
                task,
            )
        )

        state = (
            complete_section_synthesis_task(
                questionnaire,
                revisions,
                state,
                task,
                result,
            )
        )

    return state


def _ready_basics_and_personality(
    *,
    overrides=None,
):
    answers = _resolved_answers(
        overrides=overrides
    )

    basics = _revision(
        "basics",
        answers,
    )

    naming = _revision(
        "naming",
        answers,
    )

    revisions = {
        "basics": basics,
        "naming": naming,
    }

    state = SectionSynthesisState.empty()
    backend = RecordingBackend()

    plan = plan_confirmed_section(
        DEFAULT_CREATOR_QUESTIONNAIRE,
        basics,
        revisions,
        state,
    )

    state = _execute_plan(
        plan,
        revisions,
        backend,
    )

    personality = _revision(
        "personality",
        answers,
    )

    revisions[
        "personality"
    ] = personality

    plan = plan_confirmed_section(
        DEFAULT_CREATOR_QUESTIONNAIRE,
        personality,
        revisions,
        state,
    )

    state = _execute_plan(
        plan,
        revisions,
        backend,
    )

    return (
        answers,
        basics,
        personality,
        revisions,
        state,
    )


def test_state_starts_with_every_output_absent():
    state = SectionSynthesisState.empty()

    for output in SynthesisOutput:
        generation = state.generation(
            output
        )

        assert (
            generation.status
            is SectionGenerationStatus.ABSENT
        )


def test_basics_generates_identity_before_personality_is_available():
    answers = _resolved_answers()

    basics = _revision(
        "basics",
        answers,
    )

    naming = _revision(
        "naming",
        answers,
    )

    revisions = {
        "basics": basics,
        "naming": naming,
    }

    plan = plan_confirmed_section(
        DEFAULT_CREATOR_QUESTIONNAIRE,
        basics,
        revisions,
        SectionSynthesisState.empty(),
    )

    assert [
        task.output
        for task
        in plan.tasks
    ] == [
        SynthesisOutput.IDENTITY,
    ]

    assert (
        plan.state
        .generation(
            SynthesisOutput.PERSONALITY
        )
        .status
        is SectionGenerationStatus.ABSENT
    )

    backend = RecordingBackend()

    state = _execute_plan(
        plan,
        revisions,
        backend,
    )

    assert (
        state
        .generation(
            SynthesisOutput.IDENTITY
        )
        .status
        is SectionGenerationStatus.READY
    )

    assert backend.calls == [
        SynthesisOutput.IDENTITY,
    ]


def test_personality_runs_when_both_source_revisions_exist():
    answers = _resolved_answers()

    basics = _revision(
        "basics",
        answers,
    )

    personality = _revision(
        "personality",
        answers,
    )

    revisions = {
        "basics": basics,
        "personality": personality,
    }

    plan = plan_confirmed_section(
        DEFAULT_CREATOR_QUESTIONNAIRE,
        personality,
        revisions,
        SectionSynthesisState.empty(),
    )

    assert [
        task.output
        for task
        in plan.tasks
    ] == [
        SynthesisOutput.PERSONALITY,
    ]

    assert {
        source.stage_id
        for source
        in (
            plan.tasks[
                0
            ]
            .request
            .provenance
            .sources
        )
    } == {
        "basics",
        "personality",
    }


def test_equivalent_current_generation_does_not_duplicate_work():
    answers = _resolved_answers()

    basics = _revision(
        "basics",
        answers,
    )

    revisions = {
        "basics": basics,
    }

    first = plan_confirmed_section(
        DEFAULT_CREATOR_QUESTIONNAIRE,
        basics,
        revisions,
        SectionSynthesisState.empty(),
    )

    backend = RecordingBackend()

    state = _execute_plan(
        first,
        revisions,
        backend,
    )

    second = plan_confirmed_section(
        DEFAULT_CREATOR_QUESTIONNAIRE,
        basics,
        revisions,
        state,
    )

    assert second.tasks == ()
    assert second.state == state


def test_active_equivalent_attempt_is_not_duplicated():
    answers = _resolved_answers()

    basics = _revision(
        "basics",
        answers,
    )

    revisions = {
        "basics": basics,
    }

    first = plan_confirmed_section(
        DEFAULT_CREATOR_QUESTIONNAIRE,
        basics,
        revisions,
        SectionSynthesisState.empty(),
    )

    second = plan_confirmed_section(
        DEFAULT_CREATOR_QUESTIONNAIRE,
        basics,
        revisions,
        first.state,
    )

    assert second.tasks == ()
    assert second.state == first.state


def test_identity_only_basics_edit_does_not_regenerate_personality():
    (
        _answers,
        basics,
        personality,
        prior_revisions,
        state,
    ) = _ready_basics_and_personality()

    changed_answers = _resolved_answers(
        overrides={
            "essential_identity_detail": (
                "A newly authored identity detail."
            ),
        },
    )

    changed_basics = _revision(
        "basics",
        changed_answers,
        basics,
    )

    revisions = {
        **prior_revisions,
        "basics": changed_basics,
    }

    plan = plan_confirmed_section(
        DEFAULT_CREATOR_QUESTIONNAIRE,
        changed_basics,
        revisions,
        state,
    )

    assert [
        task.output
        for task
        in plan.tasks
    ] == [
        SynthesisOutput.IDENTITY,
    ]


def test_presence_edit_regenerates_personality_not_identity():
    (
        _answers,
        basics,
        personality,
        prior_revisions,
        state,
    ) = _ready_basics_and_personality(
        overrides={
            "overall_presence": (
                "quiet",
            ),
        },
    )

    changed_answers = _resolved_answers(
        overrides={
            "overall_presence": (
                "energetic",
            ),
        },
    )

    changed_basics = _revision(
        "basics",
        changed_answers,
        basics,
    )

    revisions = {
        **prior_revisions,
        "basics": changed_basics,
    }

    plan = plan_confirmed_section(
        DEFAULT_CREATOR_QUESTIONNAIRE,
        changed_basics,
        revisions,
        state,
    )

    assert [
        task.output
        for task
        in plan.tasks
    ] == [
        SynthesisOutput.PERSONALITY,
    ]


def test_failed_generation_waits_for_explicit_retry():
    answers = _resolved_answers()

    basics = _revision(
        "basics",
        answers,
    )

    naming = _revision(
        "naming",
        answers,
    )

    revisions = {
        "basics": basics,
        "naming": naming,
    }

    plan = plan_confirmed_section(
        DEFAULT_CREATOR_QUESTIONNAIRE,
        basics,
        revisions,
        SectionSynthesisState.empty(),
    )

    task = plan.tasks[0]

    backend = RecordingBackend(
        fail=True
    )

    with pytest.raises(
        RuntimeError,
        match="model unavailable",
    ) as exc_info:
        execute_section_synthesis_task(
            backend,
            task,
        )

    state = fail_section_synthesis_task(
        DEFAULT_CREATOR_QUESTIONNAIRE,
        revisions,
        plan.state,
        task,
        exc_info.value,
    )

    failed = state.generation(
        SynthesisOutput.IDENTITY
    )

    assert (
        failed.status
        is SectionGenerationStatus.FAILED
    )

    assert (
        failed.error_message
        == "model unavailable"
    )

    automatic = plan_confirmed_section(
        DEFAULT_CREATOR_QUESTIONNAIRE,
        basics,
        revisions,
        state,
    )

    assert automatic.tasks == ()

    retry = retry_failed_output(
        DEFAULT_CREATOR_QUESTIONNAIRE,
        SynthesisOutput.IDENTITY,
        revisions,
        state,
    )

    assert len(
        retry.tasks
    ) == 1

    assert (
        retry.tasks[
            0
        ].attempt.attempt_number
        == failed.attempt_number + 1
    )

    backend.fail = False

    state = _execute_plan(
        retry,
        revisions,
        backend,
    )

    assert (
        state
        .generation(
            SynthesisOutput.IDENTITY
        )
        .status
        is SectionGenerationStatus.READY
    )


def test_empty_inner_life_is_rejected_before_model_task():
    paths = (
        "persona.inner_life.interest_themes",
        "persona.inner_life.motivations",
        "persona.inner_life.notes",
        "persona.inner_life.preferences",
        "persona.inner_life.quirks",
        "persona.inner_life.values",
    )

    questions = tuple(
        QuestionDefinition(
            id=f"inner_life_{index}",
            stage_id="own_life",
            prompt=f"Inner life {index}",
            kind=QuestionKind.LONG_TEXT,
            binding=AnswerBinding(
                path=path,
                mode=BindingMode.EXTEND,
            ),
            required=False,
        )
        for index, path
        in enumerate(
            paths,
            start=1,
        )
    )

    questionnaire = (
        QuestionnaireDefinition(
            questions=questions
        )
    )

    snapshot = SectionInputSnapshot.capture(
        "own_life",
        {},
        skipped_question_ids=tuple(
            question.id
            for question
            in questions
        ),
    )

    revision = confirm_section_revision(
        snapshot
    )

    revisions = {
        "own_life": revision,
    }

    state = SectionSynthesisState.empty()

    with pytest.raises(
        ValueError,
        match="requires authored inputs",
    ):
        plan_confirmed_section(
            questionnaire,
            revision,
            revisions,
            state,
        )

    assert (
        state
        .generation(
            SynthesisOutput.INNER_LIFE
        )
        .status
        is SectionGenerationStatus.ABSENT
    )


def test_starting_context_plans_no_synthesis():
    answers = _resolved_answers()

    revision = _revision(
        "starting_context",
        answers,
    )

    state = SectionSynthesisState.empty()

    plan = plan_confirmed_section(
        DEFAULT_CREATOR_QUESTIONNAIRE,
        revision,
        {
            "starting_context": revision,
        },
        state,
    )

    assert plan.tasks == ()
    assert plan.state == state


def test_late_result_cannot_replace_new_attempt():
    first_answers = _resolved_answers(
        overrides={
            "essential_identity_detail": (
                "State A"
            ),
        },
    )

    first_revision = _revision(
        "basics",
        first_answers,
    )

    naming = _revision(
        "naming",
        first_answers,
    )

    first_revisions = {
        "basics": first_revision,
        "naming": naming,
    }

    first_plan = plan_confirmed_section(
        DEFAULT_CREATOR_QUESTIONNAIRE,
        first_revision,
        first_revisions,
        SectionSynthesisState.empty(),
    )

    first_task = first_plan.tasks[0]

    second_answers = _resolved_answers(
        overrides={
            "essential_identity_detail": (
                "State B"
            ),
        },
    )

    second_revision = _revision(
        "basics",
        second_answers,
        first_revision,
    )

    second_revisions = {
        "basics": second_revision,
        "naming": naming,
    }

    second_plan = plan_confirmed_section(
        DEFAULT_CREATOR_QUESTIONNAIRE,
        second_revision,
        second_revisions,
        first_plan.state,
    )

    assert (
        second_plan.tasks[
            0
        ].attempt.attempt_number
        == 2
    )

    late_result = SectionSynthesisResult(
        output=SynthesisOutput.IDENTITY,
        text="Obsolete State A.",
    )

    with pytest.raises(
        ValueError,
        match="superseded attempt",
    ):
        complete_section_synthesis_task(
            DEFAULT_CREATOR_QUESTIONNAIRE,
            second_revisions,
            second_plan.state,
            first_task,
            late_result,
        )


def _ready_all_outputs():
    answers = _resolved_answers()

    revisions = {}
    state = SectionSynthesisState.empty()
    backend = RecordingBackend()

    for stage_id in (
        "basics",
        "personality",
        "conversation",
        "relationship",
        "own_life",
        "voice_presentation",
        "naming",
    ):
        revision = _revision(
            stage_id,
            answers,
        )

        revisions[
            stage_id
        ] = revision

        plan = plan_confirmed_section(
            DEFAULT_CREATOR_QUESTIONNAIRE,
            revision,
            revisions,
            state,
        )

        state = _execute_plan(
            plan,
            revisions,
            backend,
        )

    return (
        answers,
        revisions,
        state,
        backend,
    )


def _non_ready_identity(
    state,
    status,
):
    ready = state.generation(
        SynthesisOutput.IDENTITY
    )

    if (
        status
        is SectionGenerationStatus.ABSENT
    ):
        return SectionGeneration.absent(
            SynthesisOutput.IDENTITY
        )

    if (
        status
        is SectionGenerationStatus.STALE
    ):
        return mark_section_generation_stale(
            ready
        )

    started = begin_section_generation(
        ready,
        ready.provenance,
    )

    if (
        status
        is SectionGenerationStatus.SYNTHESIZING
    ):
        return started.generation

    if (
        status
        is SectionGenerationStatus.FAILED
    ):
        return fail_section_generation(
            started.generation,
            started.attempt,
            ready.provenance,
            "model unavailable",
        )

    raise AssertionError(
        f"Unhandled status: {status!r}"
    )


def test_assembler_builds_existing_persona_result_without_final_merge():
    (
        _answers,
        revisions,
        state,
        backend,
    ) = _ready_all_outputs()

    calls_before = tuple(
        backend.calls
    )

    result = (
        assemble_persona_synthesis_result(
            DEFAULT_CREATOR_QUESTIONNAIRE,
            revisions,
            state,
        )
    )

    assert isinstance(
        result,
        PersonaSynthesisResult,
    )

    assert result.to_mapping() == {
        "identity": "identity prose",
        "personality": "personality prose",
        "conversation": "conversation prose",
        "relationship": "relationship prose",
        "inner_life": "inner_life prose",
        "presentation": "presentation prose",
    }

    # Assembly itself performs no synthesis call.
    assert tuple(
        backend.calls
    ) == calls_before


@pytest.mark.parametrize(
    "status",
    (
        SectionGenerationStatus.ABSENT,
        SectionGenerationStatus.SYNTHESIZING,
        SectionGenerationStatus.FAILED,
        SectionGenerationStatus.STALE,
    ),
)
def test_assembler_rejects_every_non_ready_output(
    status,
):
    (
        _answers,
        revisions,
        state,
        _backend,
    ) = _ready_all_outputs()

    state = state.replace(
        _non_ready_identity(
            state,
            status,
        )
    )

    with pytest.raises(
        ValueError,
        match="is not ready",
    ):
        assemble_persona_synthesis_result(
            DEFAULT_CREATOR_QUESTIONNAIRE,
            revisions,
            state,
        )


def test_assembler_rejects_ready_output_whose_inputs_changed():
    (
        _answers,
        revisions,
        state,
        _backend,
    ) = _ready_all_outputs()

    changed_answers = _resolved_answers(
        overrides={
            "essential_identity_detail": (
                "A newly confirmed identity detail."
            ),
        },
    )

    changed_basics = _revision(
        "basics",
        changed_answers,
        revisions[
            "basics"
        ],
    )

    changed_revisions = dict(
        revisions
    )

    changed_revisions[
        "basics"
    ] = changed_basics

    # The generation state has deliberately not yet been replanned.
    assert (
        state
        .generation(
            SynthesisOutput.IDENTITY
        )
        .status
        is SectionGenerationStatus.READY
    )

    with pytest.raises(
        ValueError,
        match="identity.*not current",
    ):
        assemble_persona_synthesis_result(
            DEFAULT_CREATOR_QUESTIONNAIRE,
            changed_revisions,
            state,
        )


def test_assembler_fails_closed_when_source_revision_is_missing():
    (
        _answers,
        revisions,
        state,
        _backend,
    ) = _ready_all_outputs()

    incomplete = dict(
        revisions
    )

    del incomplete[
        "voice_presentation"
    ]

    with pytest.raises(
        ValueError,
        match="source revisions",
    ):
        assemble_persona_synthesis_result(
            DEFAULT_CREATOR_QUESTIONNAIRE,
            incomplete,
            state,
        )


def test_assembler_does_not_require_starting_context_revision():
    (
        _answers,
        revisions,
        state,
        _backend,
    ) = _ready_all_outputs()

    assert (
        "starting_context"
        not in revisions
    )

    result = (
        assemble_persona_synthesis_result(
            DEFAULT_CREATOR_QUESTIONNAIRE,
            revisions,
            state,
        )
    )

    assert isinstance(
        result,
        PersonaSynthesisResult,
    )
