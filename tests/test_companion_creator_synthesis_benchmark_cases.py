import pytest

from app.creator.catalog import (
    DEFAULT_CREATOR_QUESTIONNAIRE,
)
from app.creator.synthesis_benchmark import (
    SynthesisBenchmarkCase,
)
from app.creator.synthesis_benchmark_cases import (
    DEFAULT_SYNTHESIS_BENCHMARK_CASES,
    select_synthesis_benchmark_cases,
    synthesis_benchmark_case_ids,
)


def test_default_benchmark_case_ids_are_unique():
    ids = synthesis_benchmark_case_ids()

    assert ids
    assert len(ids) == len(set(ids))


def test_default_cases_contain_real_questionnaire_input():
    known_question_ids = {
        question.id
        for question
        in DEFAULT_CREATOR_QUESTIONNAIRE
        .questions
    }

    for case in (
        DEFAULT_SYNTHESIS_BENCHMARK_CASES
    ):
        assert isinstance(
            case,
            SynthesisBenchmarkCase,
        )

        answers = case.answer_mapping()

        assert answers

        assert (
            set(
                answers
            )
            | set(
                case.skipped_question_ids
            )
        ) <= known_question_ids

        assert not (
            set(
                answers
            )
            & set(
                case.skipped_question_ids
            )
        )


def test_catalog_contains_distinct_personas():
    names = {
        case.answer_mapping()[
            "display_name"
        ]
        for case
        in DEFAULT_SYNTHESIS_BENCHMARK_CASES
    }

    assert len(names) == len(
        DEFAULT_SYNTHESIS_BENCHMARK_CASES
    )


def test_default_cases_author_required_inner_life():
    required_own_life_ids = {
        question.id
        for question
        in DEFAULT_CREATOR_QUESTIONNAIRE
        .questions_for_stage(
            "own_life"
        )
        if (
            question.required
            and question.condition is None
        )
    }

    assert required_own_life_ids

    for case in (
        DEFAULT_SYNTHESIS_BENCHMARK_CASES
    ):
        assert (
            required_own_life_ids
            <= set(
                case.answer_mapping()
            )
        )


def test_case_inputs_do_not_author_history_domains():
    history_paths = {
        "context.user_facts",
        "context.companion_facts",
        "context.shared_history",
        "context.shared_context",
    }

    history_question_ids = {
        question.id
        for question
        in DEFAULT_CREATOR_QUESTIONNAIRE
        .questions
        if (
            question.binding.path
            in history_paths
        )
    }

    for case in (
        DEFAULT_SYNTHESIS_BENCHMARK_CASES
    ):
        assert not (
            history_question_ids
            & set(
                case.answer_mapping()
            )
        )


def test_case_selection_preserves_requested_order():
    selected = (
        select_synthesis_benchmark_cases(
            (
                "formal_restrained",
                "warm_reserved",
            )
        )
    )

    assert tuple(
        case.id
        for case in selected
    ) == (
        "formal_restrained",
        "warm_reserved",
    )


def test_unknown_case_is_rejected():
    with pytest.raises(
        ValueError,
        match="Unknown synthesis benchmark case",
    ):
        select_synthesis_benchmark_cases(
            (
                "not-a-case",
            )
        )


def test_duplicate_case_selection_is_rejected():
    with pytest.raises(
        ValueError,
        match="must be unique",
    ):
        select_synthesis_benchmark_cases(
            (
                "warm_reserved",
                "warm_reserved",
            )
        )
