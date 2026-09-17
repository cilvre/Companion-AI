import pytest

from app.creator.synthesis import (
    PersonaSynthesisRequest,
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


def test_default_cases_have_structured_requests():
    for case in (
        DEFAULT_SYNTHESIS_BENCHMARK_CASES
    ):
        assert isinstance(
            case.request,
            PersonaSynthesisRequest,
        )


def test_catalog_contains_distinct_personas():
    names = {
        case.request.display_name
        for case in (
            DEFAULT_SYNTHESIS_BENCHMARK_CASES
        )
    }

    assert len(names) == len(
        DEFAULT_SYNTHESIS_BENCHMARK_CASES
    )


def test_case_payloads_do_not_contain_history_domains():
    forbidden = {
        "user_facts",
        "companion_facts",
        "shared_history",
        "shared_context",
        "relationship_state",
    }

    for case in (
        DEFAULT_SYNTHESIS_BENCHMARK_CASES
    ):
        payload = (
            case.request.to_payload()
        )

        assert not (
            forbidden
            & set(payload)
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
