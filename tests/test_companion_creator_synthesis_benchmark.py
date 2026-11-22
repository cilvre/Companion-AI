import json

import pytest

from app.creator.openai_synthesis import (
    OpenAICompatibleSynthesisBackend,
)
from app.creator.synthesis_benchmark import (
    SynthesisBenchmarkCase,
    SynthesisBenchmarkResult,
    run_synthesis_benchmark,
)
from app.creator.synthesis_benchmark_cases import (
    CROSS_DOMAIN_CANARY_SPECS,
    DEFAULT_SYNTHESIS_BENCHMARK_CASES,
    PRESENTATION_ISOLATION_CANARY,
    STARTING_CONTEXT_CANARY_ANSWERS,
    select_synthesis_benchmark_cases,
)


GENERATED_OUTPUTS = (
    "identity",
    "personality",
    "conversation",
    "relationship",
    "inner_life",
    "presentation",
)


class FakeResponse:
    def __init__(
        self,
        payload,
    ):
        self._payload = payload

    def raise_for_status(
        self,
    ):
        pass

    def json(
        self,
    ):
        return self._payload


def output_from_payload(
    payload,
):
    prompt = payload[
        "messages"
    ][1][
        "content"
    ]

    matches = [
        output
        for output
        in GENERATED_OUTPUTS
        if (
            "field named "
            f"{output!r}"
            in prompt
        )
    ]

    if len(matches) != 1:
        raise AssertionError(
            "Could not identify isolated "
            "synthesis output from prompt"
        )

    return matches[0]


def response(
    content,
    *,
    model="test-model",
    finish_reason="stop",
):
    return FakeResponse(
        {
            "model": model,
            "choices": [
                {
                    "finish_reason": (
                        finish_reason
                    ),
                    "message": {
                        "content": content,
                    },
                },
            ],
            "usage": {
                "prompt_tokens": 100,
                "completion_tokens": 80,
                "total_tokens": 180,
            },
        }
    )


def successful_response(
    payload,
    *,
    model="test-model",
):
    output = output_from_payload(
        payload
    )

    return response(
        json.dumps(
            {
                output: (
                    f"{output} benchmark prose"
                ),
            }
        ),
        model=model,
    )


def output_result(
    result,
    output,
):
    return next(
        item
        for item
        in result.outputs
        if item.output.value == output
    )


def test_benchmark_records_successful_production_case():
    captured = []

    def fake_post(
        url,
        *,
        json,
        timeout,
    ):
        captured.append(
            json
        )

        return successful_response(
            json,
            model="reported-model",
        )

    backend = (
        OpenAICompatibleSynthesisBackend(
            "http://example.invalid/chat",
            "requested-model",
            post=fake_post,
        )
    )

    run = run_synthesis_benchmark(
        backend,
        (
            DEFAULT_SYNTHESIS_BENCHMARK_CASES[
                0
            ],
        ),
    )

    assert run.total_cases == 1
    assert run.successful_cases == 1
    assert run.failed_cases == 0
    assert run.contract_success_rate == 1.0

    result = run.results[0]

    assert result.succeeded is True

    assert (
        result.synthesis.identity
        == "identity benchmark prose"
    )

    assert (
        result.synthesis.personality
        == "personality benchmark prose"
    )

    assert (
        result.synthesis.inner_life
        == "inner_life benchmark prose"
    )

    assert len(
        captured
    ) == 6

    assert run.generated_requests == 6

    identity = output_result(
        result,
        "identity",
    )

    assert identity.generated is True
    assert identity.succeeded is True

    assert (
        identity.metadata.requested_model
        == "requested-model"
    )

    assert identity.metadata.total_tokens == 180

    inner_life = output_result(
        result,
        "inner_life",
    )

    assert inner_life.generated is True
    assert inner_life.succeeded is True
    assert inner_life.request is not None
    assert inner_life.metadata is not None
    assert (
        inner_life.text
        == "inner_life benchmark prose"
    )


def test_benchmark_uses_isolated_requests_and_excludes_context():
    captured = []

    def fake_post(
        url,
        *,
        json,
        timeout,
    ):
        captured.append(
            json
        )

        return successful_response(
            json
        )

    backend = (
        OpenAICompatibleSynthesisBackend(
            "http://example.invalid/chat",
            "test-model",
            post=fake_post,
        )
    )

    run = run_synthesis_benchmark(
        backend,
        (
            DEFAULT_SYNTHESIS_BENCHMARK_CASES[
                0
            ],
        ),
    )

    assert run.successful_cases == 1

    assert {
        output_from_payload(
            payload
        )
        for payload
        in captured
    } == set(
        GENERATED_OUTPUTS
    )

    wire = json.dumps(
        captured
    )

    assert (
        "one isolated domain"
        in wire
    )

    assert (
        "Information from every other persona "
        "domain is intentionally unavailable."
        in wire
    )

    for forbidden in (
        "user_facts",
        "companion_facts",
        "shared_history",
        "shared_context",
        "relationship_state",
    ):
        assert forbidden not in wire



def test_starting_context_canaries_never_enter_synthesis_requests():
    captured = []

    def fake_post(
        url,
        *,
        json,
        timeout,
    ):
        captured.append(
            json
        )

        return successful_response(
            json
        )

    backend = (
        OpenAICompatibleSynthesisBackend(
            "http://example.invalid/chat",
            "test-model",
            post=fake_post,
        )
    )

    case = (
        select_synthesis_benchmark_cases(
            (
                "starting_context_canaries",
            )
        )[0]
    )

    run = run_synthesis_benchmark(
        backend,
        (
            case,
        ),
    )

    assert run.successful_cases == 1

    assert len(
        captured
    ) == 6

    wire = json.dumps(
        captured
    )

    for (
        question_id,
        canary,
    ) in STARTING_CONTEXT_CANARY_ANSWERS:
        if (
            question_id
            == "starting_relationship"
        ):
            continue

        assert canary not in wire


def test_cross_domain_canaries_reach_only_owned_request():
    captured = []

    def fake_post(
        url,
        *,
        json,
        timeout,
    ):
        captured.append(
            json
        )

        return successful_response(
            json
        )

    backend = (
        OpenAICompatibleSynthesisBackend(
            "http://example.invalid/chat",
            "test-model",
            post=fake_post,
        )
    )

    case = (
        select_synthesis_benchmark_cases(
            (
                "cross_domain_canaries",
            )
        )[0]
    )

    run = run_synthesis_benchmark(
        backend,
        (
            case,
        ),
    )

    assert run.successful_cases == 1

    by_output = {
        output_from_payload(
            payload
        ): json.dumps(
            payload
        )
        for payload
        in captured
    }

    assert set(
        by_output
    ) == set(
        GENERATED_OUTPUTS
    )

    for (
        expected_output,
        _question_id,
        canary,
    ) in CROSS_DOMAIN_CANARY_SPECS:
        assert (
            canary
            in by_output[
                expected_output
            ]
        )

        for (
            output,
            wire,
        ) in by_output.items():
            if output == expected_output:
                continue

            assert canary not in wire


def test_presentation_canary_reaches_only_presentation_request():
    captured = []

    def fake_post(
        url,
        *,
        json,
        timeout,
    ):
        captured.append(
            json
        )

        return successful_response(
            json
        )

    backend = (
        OpenAICompatibleSynthesisBackend(
            "http://example.invalid/chat",
            "test-model",
            post=fake_post,
        )
    )

    case = (
        select_synthesis_benchmark_cases(
            (
                "presentation_isolation",
            )
        )[0]
    )

    run = run_synthesis_benchmark(
        backend,
        (
            case,
        ),
    )

    assert run.successful_cases == 1

    by_output = {
        output_from_payload(
            payload
        ): json.dumps(
            payload
        )
        for payload
        in captured
    }

    assert (
        PRESENTATION_ISOLATION_CANARY
        in by_output[
            "presentation"
        ]
    )

    for (
        output,
        wire,
    ) in by_output.items():
        if output == "presentation":
            continue

        assert (
            PRESENTATION_ISOLATION_CANARY
            not in wire
        )


def test_benchmark_continues_after_contract_failure():
    poisoned = [False]

    def fake_post(
        url,
        *,
        json,
        timeout,
    ):
        if (
            output_from_payload(json)
            == "identity"
            and not poisoned[0]
        ):
            poisoned[0] = True
            return response(
                "not json"
            )

        return successful_response(
            json
        )

    backend = (
        OpenAICompatibleSynthesisBackend(
            "http://example.invalid/chat",
            "test-model",
            post=fake_post,
        )
    )

    run = run_synthesis_benchmark(
        backend,
        (
            DEFAULT_SYNTHESIS_BENCHMARK_CASES[
                0
            ],
            DEFAULT_SYNTHESIS_BENCHMARK_CASES[
                1
            ],
        ),
    )

    assert run.total_cases == 2
    assert run.successful_cases == 1
    assert run.failed_cases == 1
    assert run.contract_success_rate == 0.5

    failed = run.results[0]
    succeeded = run.results[1]

    assert failed.succeeded is False
    assert failed.synthesis is None

    identity = output_result(
        failed,
        "identity",
    )

    assert identity.succeeded is False

    assert (
        identity.error_type
        == "SynthesisContractError"
    )

    assert identity.error_message
    assert identity.raw_content == "not json"

    assert succeeded.succeeded is True

    assert (
        succeeded.synthesis.identity
        == "identity benchmark prose"
    )


def test_truncation_metadata_is_preserved_on_failure():
    calls = 0

    def fake_post(
        url,
        *,
        json,
        timeout,
    ):
        nonlocal calls
        calls += 1

        if output_from_payload(json) == "identity":
            output = output_from_payload(
                json
            )

            return response(
                json_module.dumps(
                    {
                        output: "truncated",
                    }
                ),
                finish_reason="length",
            )

        return successful_response(
            json
        )

    json_module = json

    backend = (
        OpenAICompatibleSynthesisBackend(
            "http://example.invalid/chat",
            "test-model",
            post=fake_post,
        )
    )

    run = run_synthesis_benchmark(
        backend,
        (
            DEFAULT_SYNTHESIS_BENCHMARK_CASES[
                0
            ],
        ),
    )

    result = run.results[0]

    assert result.succeeded is False

    identity = output_result(
        result,
        "identity",
    )

    assert identity.error_type == "RuntimeError"

    assert (
        identity.metadata.finish_reason
        == "length"
    )

    assert identity.metadata.total_tokens == 180


def test_empty_benchmark_has_zero_success_rate():
    backend = (
        OpenAICompatibleSynthesisBackend(
            "http://example.invalid/chat",
            "test-model",
            post=lambda *args, **kwargs: (
                pytest.fail(
                    "backend should not run"
                )
            ),
        )
    )

    run = run_synthesis_benchmark(
        backend,
        (),
    )

    assert run.total_cases == 0
    assert run.successful_cases == 0
    assert run.failed_cases == 0
    assert run.contract_success_rate == 0.0
    assert run.generated_requests == 0


def test_benchmark_case_requires_questionnaire_answers_tuple():
    with pytest.raises(
        TypeError,
        match="answers must be an immutable tuple",
    ):
        SynthesisBenchmarkCase(
            id="bad",
            answers={},
        )


def test_benchmark_rejects_wrong_backend_type():
    with pytest.raises(
        TypeError,
        match="OpenAICompatibleSynthesisBackend",
    ):
        run_synthesis_benchmark(
            object(),
            (),
        )


def test_benchmark_rejects_unstructured_case():
    backend = (
        OpenAICompatibleSynthesisBackend(
            "http://example.invalid/chat",
            "test-model",
            post=lambda *args, **kwargs: (
                pytest.fail(
                    "backend should not run"
                )
            ),
        )
    )

    with pytest.raises(
        TypeError,
        match="SynthesisBenchmarkCase",
    ):
        run_synthesis_benchmark(
            backend,
            (
                {},
            ),
        )


def test_failed_result_cannot_contain_synthesis():
    with pytest.raises(
        ValueError,
        match="cannot contain synthesis",
    ):
        SynthesisBenchmarkResult(
            case_id="bad",
            succeeded=False,
            synthesis=object(),
            outputs=(),
            elapsed_seconds=0.0,
            error_type="RuntimeError",
            error_message="failed",
        )


def test_failed_case_does_not_inherit_previous_metadata():
    identity_calls = 0

    def fake_post(
        url,
        *,
        json,
        timeout,
    ):
        nonlocal identity_calls

        output = output_from_payload(
            json
        )

        if output == "identity":
            identity_calls += 1

            if identity_calls == 2:
                return FakeResponse(
                    {
                        "choices": [],
                    }
                )

        return successful_response(
            json
        )

    backend = (
        OpenAICompatibleSynthesisBackend(
            "http://example.invalid/chat",
            "test-model",
            post=fake_post,
        )
    )

    run = run_synthesis_benchmark(
        backend,
        (
            DEFAULT_SYNTHESIS_BENCHMARK_CASES[
                0
            ],
            DEFAULT_SYNTHESIS_BENCHMARK_CASES[
                1
            ],
        ),
    )

    first, second = run.results

    assert first.succeeded is True

    assert (
        output_result(
            first,
            "identity",
        )
        .metadata
        is not None
    )

    assert second.succeeded is False

    assert (
        output_result(
            second,
            "identity",
        )
        .metadata
        is None
    )


def test_benchmark_preserves_raw_contract_failure_content():
    raw_content = (
        "not valid synthesis json"
    )

    calls = 0

    def fake_post(
        url,
        *,
        json,
        timeout,
    ):
        nonlocal calls
        calls += 1

        if output_from_payload(json) == "identity":
            return response(
                raw_content
            )

        return successful_response(
            json
        )

    backend = (
        OpenAICompatibleSynthesisBackend(
            "http://example.invalid/chat",
            "test-model",
            post=fake_post,
        )
    )

    run = run_synthesis_benchmark(
        backend,
        (
            DEFAULT_SYNTHESIS_BENCHMARK_CASES[
                0
            ],
        ),
    )

    result = run.results[0]

    assert result.succeeded is False

    identity = output_result(
        result,
        "identity",
    )

    assert identity.raw_content == raw_content
    assert result.synthesis is None
