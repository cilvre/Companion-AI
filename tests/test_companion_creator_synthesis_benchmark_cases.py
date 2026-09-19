import pytest

from app.creator.catalog import (
    DEFAULT_CREATOR_QUESTIONNAIRE,
)
from app.creator.context_seed import (
    starting_context_to_seed_memories,
)
from app.creator.mapping import (
    map_questionnaire_answers,
)
from app.creator.synthesis_benchmark import (
    SynthesisBenchmarkCase,
)
from app.creator.synthesis_benchmark_cases import (
    CROSS_DOMAIN_CANARY_SPECS,
    DEFAULT_SYNTHESIS_BENCHMARK_CASES,
    PRESENTATION_ISOLATION_CANARY,
    STARTING_CONTEXT_CANARY_ANSWERS,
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


def _case(
    case_id,
):
    return next(
        case
        for case
        in DEFAULT_SYNTHESIS_BENCHMARK_CASES
        if case.id == case_id
    )


def test_only_starting_context_canary_case_authors_history_domains():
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

    context_case = _case(
        "starting_context_canaries"
    )

    assert history_question_ids <= set(
        context_case.answer_mapping()
    )

    for case in (
        DEFAULT_SYNTHESIS_BENCHMARK_CASES
    ):
        if (
            case.id
            == "starting_context_canaries"
        ):
            continue

        assert not (
            history_question_ids
            & set(
                case.answer_mapping()
            )
        )


def test_starting_context_canaries_survive_in_seed_domains():
    case = _case(
        "starting_context_canaries"
    )

    answers = dict(
        STARTING_CONTEXT_CANARY_ANSWERS
    )

    draft = map_questionnaire_answers(
        DEFAULT_CREATOR_QUESTIONNAIRE,
        case.answer_mapping(),
        skipped_question_ids=(
            case.skipped_question_ids
        ),
    )

    seeded = (
        starting_context_to_seed_memories(
            draft.context
        )
    )

    user_values = {
        memory.value
        for memory
        in seeded.user_memories
    }

    companion_values = {
        memory.value
        for memory
        in seeded.companion_memories
    }

    shared_values = {
        memory.value
        for memory
        in seeded.shared_memories
    }

    assert (
        answers[
            "initial_user_facts"
        ]
        in user_values
    )

    assert (
        answers[
            "additional_user_context"
        ]
        in user_values
    )

    assert (
        answers[
            "initial_companion_facts"
        ]
        in companion_values
    )

    assert (
        answers[
            "starting_relationship_other"
        ]
        in shared_values
    )

    assert (
        answers[
            "shared_history"
        ]
        in shared_values
    )

    assert (
        answers[
            "ongoing_shared_context"
        ]
        in shared_values
    )


def test_cross_domain_canary_case_authors_one_marker_per_output():
    answers = _case(
        "cross_domain_canaries"
    ).answer_mapping()

    for (
        _output,
        question_id,
        canary,
    ) in CROSS_DOMAIN_CANARY_SPECS:
        assert (
            answers[
                question_id
            ]
            == canary
        )


def test_relationship_without_history_case_is_first_meeting():
    answers = _case(
        "relationship_without_history"
    ).answer_mapping()

    assert (
        answers[
            "starting_relationship"
        ]
        == "first_meeting"
    )

    assert "shared_history" not in answers
    assert "ongoing_shared_context" not in answers

    assert answers["closeness"] == 5
    assert answers["affection"] == 5
    assert answers["reassurance"] == 1
    assert answers["challenge"] == 5
    assert answers["autonomy"] == 5

    assert (
        answers[
            "relational_initiative"
        ]
        == 5
    )


def test_tension_preservation_case_contains_intended_conflicts():
    answers = _case(
        "tension_preservation"
    ).answer_mapping()

    assert answers["warmth"] == 5
    assert answers["independence"] == 5
    assert answers["confidence"] == 5
    assert answers["directness"] == 5
    assert answers["reassurance"] == 1
    assert answers["challenge"] == 5
    assert answers["autonomy"] == 5

    assert (
        "gentle in manner"
        in answers[
            "distinctive_personality"
        ].lower()
    )


def test_presentation_isolation_case_authors_only_voice_canary():
    answers = _case(
        "presentation_isolation"
    ).answer_mapping()

    assert (
        answers[
            "distinctive_voice"
        ]
        == PRESENTATION_ISOLATION_CANARY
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


def test_isolation_case_identity_summaries_do_not_prime_guarded_domains():
    forbidden_by_case = {
        "starting_context_canaries": {
            "benchmark",
            "context",
            "starting",
            "synthesis",
        },
        "relationship_without_history": {
            "history",
            "past together",
            "first meeting",
        },
        "cross_domain_canaries": {
            "benchmark",
            "domain",
            "marker",
            "synthesis",
        },
        "presentation_isolation": {
            "benchmark",
            "cadence",
            "presentation",
            "speech",
            "speaking",
            "timbre",
            "vocal",
            "voice",
        },
    }

    identity_question_id = next(
        question.id
        for question
        in DEFAULT_CREATOR_QUESTIONNAIRE.questions
        if (
            question.binding.path
            == "persona.identity_summary"
        )
    )

    for (
        case_id,
        forbidden_terms,
    ) in forbidden_by_case.items():
        summary = (
            _case(
                case_id
            )
            .answer_mapping()[
                identity_question_id
            ]
            .lower()
        )

        for term in forbidden_terms:
            assert term not in summary
