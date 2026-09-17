import json

import pytest

from app.creator.openai_synthesis import (
    OpenAICompatibleSynthesisBackend,
)
from app.creator.persona import (
    PersonaBlueprint,
    PersonaLevel,
)
from app.creator.synthesis import (
    PersonaSynthesisRequest,
)
from app.creator.synthesis_benchmark import (
    SynthesisBenchmarkCase,
    SynthesisBenchmarkResult,
    run_synthesis_benchmark,
)


def request(
    name="Rowan",
):
    return PersonaSynthesisRequest(
        display_name=name,
        persona=PersonaBlueprint(
            identity_summary=(
                "A thoughtful and independent person."
            ),
        ),
        vocal_presentation="feminine",
        voice_qualities=(
            "warm",
            "grounded",
        ),
        vocal_energy=(
            PersonaLevel.BALANCED
        ),
        speaking_pace="measured",
    )


def result_json(
    name="Rowan",
):
    return json.dumps(
        {
            "identity": (
                f"{name} is thoughtful "
                "and independent."
            ),
            "personality": (
                "They are warm without losing "
                "their own judgment."
            ),
            "conversation": (
                "They speak deliberately and "
                "naturally."
            ),
            "relationship": (
                "They allow closeness while "
                "preserving autonomy."
            ),
            "inner_life": (
                "Curiosity and reflection give "
                "their inner life momentum."
            ),
            "presentation": (
                "Their spoken presence is warm "
                "and grounded."
            ),
        }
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


def test_benchmark_records_successful_case():
    backend = (
        OpenAICompatibleSynthesisBackend(
            "http://example.invalid/chat",
            "requested-model",
            post=lambda *args, **kwargs: (
                response(
                    result_json()
                )
            ),
        )
    )

    run = run_synthesis_benchmark(
        backend,
        (
            SynthesisBenchmarkCase(
                id="balanced",
                request=request(),
            ),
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
        == "Rowan is thoughtful and independent."
    )

    assert (
        result.metadata.requested_model
        == "requested-model"
    )

    assert result.metadata.total_tokens == 180


def test_benchmark_continues_after_contract_failure():
    calls = 0

    def fake_post(
        *args,
        **kwargs,
    ):
        nonlocal calls
        calls += 1

        if calls == 1:
            return response(
                "not json"
            )

        return response(
            result_json(
                "Ember"
            )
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
            SynthesisBenchmarkCase(
                id="bad-output",
                request=request(),
            ),
            SynthesisBenchmarkCase(
                id="good-output",
                request=request(
                    "Ember"
                ),
            ),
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
    assert (
        failed.error_type
        == "SynthesisContractError"
    )
    assert failed.error_message

    assert succeeded.succeeded is True

    assert (
        succeeded.synthesis.identity
        == "Ember is thoughtful and independent."
    )


def test_truncation_metadata_is_preserved_on_failure():
    backend = (
        OpenAICompatibleSynthesisBackend(
            "http://example.invalid/chat",
            "test-model",
            post=lambda *args, **kwargs: (
                response(
                    result_json(),
                    finish_reason="length",
                )
            ),
        )
    )

    run = run_synthesis_benchmark(
        backend,
        (
            SynthesisBenchmarkCase(
                id="truncated",
                request=request(),
            ),
        ),
    )

    result = run.results[0]

    assert result.succeeded is False
    assert result.error_type == "RuntimeError"

    assert (
        result.metadata.finish_reason
        == "length"
    )

    assert result.metadata.total_tokens == 180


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


def test_benchmark_case_requires_structured_request():
    with pytest.raises(
        TypeError,
        match="PersonaSynthesisRequest",
    ):
        SynthesisBenchmarkCase(
            id="bad",
            request={},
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
            metadata=None,
            error_type="RuntimeError",
            error_message="failed",
        )


def test_failed_case_does_not_inherit_previous_metadata():
    calls = 0

    def fake_post(
        *args,
        **kwargs,
    ):
        nonlocal calls
        calls += 1

        if calls == 1:
            return response(
                result_json()
            )

        return FakeResponse(
            {
                "choices": [],
            }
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
            SynthesisBenchmarkCase(
                id="success-first",
                request=request(),
            ),
            SynthesisBenchmarkCase(
                id="failure-second",
                request=request(
                    "Ember"
                ),
            ),
        ),
    )

    first, second = run.results

    assert first.succeeded is True
    assert first.metadata is not None

    assert second.succeeded is False
    assert second.metadata is None


def test_benchmark_preserves_raw_contract_failure_content():
    raw_content = "not valid synthesis json"

    backend = (
        OpenAICompatibleSynthesisBackend(
            "http://example.invalid/chat",
            "test-model",
            post=lambda *args, **kwargs: (
                response(
                    raw_content
                )
            ),
        )
    )

    run = run_synthesis_benchmark(
        backend,
        (
            SynthesisBenchmarkCase(
                id="raw-failure",
                request=request(),
            ),
        ),
    )

    result = run.results[0]

    assert result.succeeded is False
    assert result.raw_content == raw_content
    assert result.synthesis is None
