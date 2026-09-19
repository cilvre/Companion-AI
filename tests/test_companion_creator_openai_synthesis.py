import json

import pytest

from app.creator.openai_synthesis import (
    OpenAICompatibleSynthesisBackend,
    SynthesisGenerationMetadata,
)
from app.creator.persona import (
    InnerLifeProfile,
    PersonaBlueprint,
    PersonaLevel,
)
from app.creator.synthesis import (
    PersonaSynthesisRequest,
    PersonaSynthesisResult,
)


def request():
    return PersonaSynthesisRequest(
        display_name="Rowan",
        persona=PersonaBlueprint(
            identity_summary=(
                "A thoughtful and independent person."
            ),
            inner_life=InnerLifeProfile(
                values=(
                    "Autonomy",
                ),
                motivations=(
                    "Understand difficult things",
                ),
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


def result_payload():
    return {
        "identity": (
            "Rowan is thoughtful and independent."
        ),
        "personality": (
            "They are warm, curious, and capable "
            "of maintaining their own judgment."
        ),
        "conversation": (
            "They speak deliberately and naturally."
        ),
        "relationship": (
            "They allow closeness without treating "
            "relationship style as shared history."
        ),
        "inner_life": (
            "Curiosity and reflection give their "
            "inner life momentum."
        ),
        "presentation": (
            "Their spoken presence is warm, grounded, "
            "and measured."
        ),
    }


class FakeResponse:
    def __init__(
        self,
        payload,
    ):
        self.payload = payload
        self.raise_calls = 0

    def raise_for_status(
        self,
    ):
        self.raise_calls += 1

    def json(
        self,
    ):
        return self.payload


def response_payload(
    *,
    content=None,
    finish_reason="stop",
):
    if content is None:
        content = json.dumps(
            result_payload()
        )

    return {
        "model": "reported-test-model",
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
            "prompt_tokens": 321,
            "completion_tokens": 234,
            "total_tokens": 555,
        },
    }


def test_adapter_posts_openai_compatible_request():
    captured = {}

    response = FakeResponse(
        response_payload()
    )

    def fake_post(
        url,
        *,
        json,
        timeout,
    ):
        captured["url"] = url
        captured["json"] = json
        captured["timeout"] = timeout

        return response

    backend = (
        OpenAICompatibleSynthesisBackend(
            (
                "http://127.0.0.1:1234"
                "/v1/chat/completions"
            ),
            "test-model",
            temperature=0.25,
            max_tokens=1600,
            timeout_seconds=45,
            post=fake_post,
        )
    )

    result = backend.synthesize(
        request()
    )

    assert isinstance(
        result,
        PersonaSynthesisResult,
    )

    assert captured["url"] == (
        "http://127.0.0.1:1234"
        "/v1/chat/completions"
    )

    assert captured["timeout"] == 45.0

    payload = captured["json"]

    assert payload["model"] == "test-model"
    assert payload["temperature"] == 0.25
    assert payload["max_tokens"] == 1600
    assert payload["stream"] is False

    assert [
        message["role"]
        for message in payload["messages"]
    ] == [
        "system",
        "user",
    ]

    assert "Rowan" in (
        payload["messages"][1]["content"]
    )

    assert (
        "chat_template_kwargs"
        not in payload
    )

    assert response.raise_calls == 1


def test_adapter_accepts_provider_specific_extra_fields():
    captured = {}

    def fake_post(
        url,
        *,
        json,
        timeout,
    ):
        captured["json"] = json

        return FakeResponse(
            response_payload()
        )

    backend = (
        OpenAICompatibleSynthesisBackend(
            "http://example.invalid/chat",
            "test-model",
            extra_request_fields={
                "chat_template_kwargs": {
                    "enable_thinking": False,
                },
            },
            post=fake_post,
        )
    )

    backend.synthesize(
        request()
    )

    assert captured["json"][
        "chat_template_kwargs"
    ] == {
        "enable_thinking": False,
    }


def test_extra_fields_cannot_override_core_contract():
    with pytest.raises(
        ValueError,
        match="reserved fields",
    ):
        OpenAICompatibleSynthesisBackend(
            "http://example.invalid/chat",
            "test-model",
            extra_request_fields={
                "model": "other-model",
            },
        )


def test_adapter_records_generation_metadata():
    backend = (
        OpenAICompatibleSynthesisBackend(
            "http://example.invalid/chat",
            "requested-model",
            post=lambda *args, **kwargs: (
                FakeResponse(
                    response_payload()
                )
            ),
        )
    )

    backend.synthesize(
        request()
    )

    metadata = (
        backend.last_generation_metadata
    )

    assert isinstance(
        metadata,
        SynthesisGenerationMetadata,
    )

    assert (
        metadata.requested_model
        == "requested-model"
    )

    assert (
        metadata.reported_model
        == "reported-test-model"
    )

    assert metadata.finish_reason == "stop"
    assert metadata.prompt_tokens == 321
    assert metadata.completion_tokens == 234
    assert metadata.total_tokens == 555
    assert metadata.elapsed_seconds >= 0.0


def test_adapter_rejects_missing_choices():
    backend = (
        OpenAICompatibleSynthesisBackend(
            "http://example.invalid/chat",
            "test-model",
            post=lambda *args, **kwargs: (
                FakeResponse(
                    {
                        "choices": [],
                    }
                )
            ),
        )
    )

    with pytest.raises(
        RuntimeError,
        match="no response choices",
    ):
        backend.synthesize(
            request()
        )


def test_adapter_rejects_missing_message():
    backend = (
        OpenAICompatibleSynthesisBackend(
            "http://example.invalid/chat",
            "test-model",
            post=lambda *args, **kwargs: (
                FakeResponse(
                    {
                        "choices": [
                            {
                                "finish_reason": "stop",
                            },
                        ],
                    }
                )
            ),
        )
    )

    with pytest.raises(
        RuntimeError,
        match="no response message",
    ):
        backend.synthesize(
            request()
        )


def test_adapter_rejects_empty_content():
    backend = (
        OpenAICompatibleSynthesisBackend(
            "http://example.invalid/chat",
            "test-model",
            post=lambda *args, **kwargs: (
                FakeResponse(
                    response_payload(
                        content="   "
                    )
                )
            ),
        )
    )

    with pytest.raises(
        RuntimeError,
        match="empty synthesis content",
    ):
        backend.synthesize(
            request()
        )


def test_adapter_does_not_use_reasoning_as_result():
    payload = response_payload(
        content=""
    )

    payload["choices"][0]["message"][
        "reasoning_content"
    ] = json.dumps(
        result_payload()
    )

    backend = (
        OpenAICompatibleSynthesisBackend(
            "http://example.invalid/chat",
            "test-model",
            post=lambda *args, **kwargs: (
                FakeResponse(
                    payload
                )
            ),
        )
    )

    with pytest.raises(
        RuntimeError,
        match="empty synthesis content",
    ):
        backend.synthesize(
            request()
        )


def test_adapter_rejects_truncated_generation():
    backend = (
        OpenAICompatibleSynthesisBackend(
            "http://example.invalid/chat",
            "test-model",
            post=lambda *args, **kwargs: (
                FakeResponse(
                    response_payload(
                        finish_reason="length"
                    )
                )
            ),
        )
    )

    with pytest.raises(
        RuntimeError,
        match="truncated",
    ):
        backend.synthesize(
            request()
        )

    assert (
        backend
        .last_generation_metadata
        .finish_reason
        == "length"
    )


def test_adapter_keeps_synthesis_json_strict():
    backend = (
        OpenAICompatibleSynthesisBackend(
            "http://example.invalid/chat",
            "test-model",
            post=lambda *args, **kwargs: (
                FakeResponse(
                    response_payload(
                        content=(
                            "```json\n"
                            + json.dumps(
                                result_payload()
                            )
                            + "\n```"
                        )
                    )
                )
            ),
        )
    )

    with pytest.raises(
        ValueError,
    ):
        backend.synthesize(
            request()
        )


@pytest.mark.parametrize(
    (
        "kwargs",
        "error_type",
    ),
    [
        (
            {
                "temperature": -0.1,
            },
            ValueError,
        ),
        (
            {
                "temperature": float("inf"),
            },
            ValueError,
        ),
        (
            {
                "max_tokens": 0,
            },
            ValueError,
        ),
        (
            {
                "timeout_seconds": 0,
            },
            ValueError,
        ),
    ],
)
def test_adapter_rejects_invalid_generation_settings(
    kwargs,
    error_type,
):
    with pytest.raises(
        error_type
    ):
        OpenAICompatibleSynthesisBackend(
            "http://example.invalid/chat",
            "test-model",
            **kwargs,
        )


def test_metadata_is_cleared_before_each_generation_attempt():
    calls = 0

    def fake_post(
        *args,
        **kwargs,
    ):
        nonlocal calls
        calls += 1

        if calls == 1:
            return FakeResponse(
                response_payload()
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

    backend.synthesize(
        request()
    )

    assert (
        backend.last_generation_metadata
        is not None
    )

    with pytest.raises(
        RuntimeError,
        match="no response choices",
    ):
        backend.synthesize(
            request()
        )

    assert (
        backend.last_generation_metadata
        is None
    )


def test_contract_failure_preserves_raw_assistant_content():
    raw_content = (
        "```json\n"
        '{"identity": "not enough fields"}'
        "\n```"
    )

    backend = (
        OpenAICompatibleSynthesisBackend(
            "http://example.invalid/chat",
            "test-model",
            post=lambda *args, **kwargs: (
                FakeResponse(
                    response_payload(
                        content=raw_content
                    )
                )
            ),
        )
    )

    with pytest.raises(
        ValueError
    ) as exc_info:
        backend.synthesize(
            request()
        )

    assert (
        exc_info.value.raw_content
        == raw_content
    )


def readiness_response_payload(
    *,
    content='{"status":"ready"}',
):
    return {
        "model": "reported-test-model",
        "choices": [
            {
                "finish_reason": "stop",
                "message": {
                    "content": content,
                },
            },
        ],
        "usage": {
            "prompt_tokens": 20,
            "completion_tokens": 5,
            "total_tokens": 25,
        },
    }


def test_readiness_probe_uses_real_generation_path():
    captured = {}

    def fake_post(
        url,
        *,
        json,
        timeout,
    ):
        captured["url"] = url
        captured["json"] = json
        captured["timeout"] = timeout

        return FakeResponse(
            readiness_response_payload()
        )

    backend = (
        OpenAICompatibleSynthesisBackend(
            "http://example.invalid/chat",
            "test-model",
            temperature=0.25,
            max_tokens=1600,
            timeout_seconds=45,
            extra_request_fields={
                "chat_template_kwargs": {
                    "enable_thinking": False,
                },
            },
            post=fake_post,
        )
    )

    readiness = backend.check_readiness()

    assert readiness.ready
    assert readiness.requested_model == "test-model"
    assert (
        readiness.reported_model
        == "reported-test-model"
    )
    assert readiness.failure_kind is None
    assert readiness.raw_content is None

    payload = captured["json"]

    assert payload["model"] == "test-model"
    assert payload["temperature"] == 0.25
    assert payload["max_tokens"] == 1600
    assert payload["stream"] is False

    assert payload[
        "chat_template_kwargs"
    ] == {
        "enable_thinking": False,
    }

    assert (
        '{"status":"ready"}'
        in payload["messages"][1]["content"]
    )

    assert captured["timeout"] == 45.0


def test_readiness_rejects_markdown_wrapped_json():
    backend = (
        OpenAICompatibleSynthesisBackend(
            "http://example.invalid/chat",
            "test-model",
            post=lambda *args, **kwargs: (
                FakeResponse(
                    readiness_response_payload(
                        content=(
                            "```json\n"
                            '{"status":"ready"}'
                            "\n```"
                        )
                    )
                )
            ),
        )
    )

    readiness = backend.check_readiness()

    assert not readiness.ready
    assert (
        readiness.failure_kind.value
        == "contract"
    )

    assert readiness.raw_content == (
        "```json\n"
        '{"status":"ready"}'
        "\n```"
    )


def test_readiness_rejects_extra_json_fields():
    backend = (
        OpenAICompatibleSynthesisBackend(
            "http://example.invalid/chat",
            "test-model",
            post=lambda *args, **kwargs: (
                FakeResponse(
                    readiness_response_payload(
                        content=(
                            '{"status":"ready",'
                            '"note":"extra"}'
                        )
                    )
                )
            ),
        )
    )

    readiness = backend.check_readiness()

    assert not readiness.ready
    assert (
        readiness.failure_kind.value
        == "contract"
    )


def test_readiness_rejects_wrong_json_value():
    backend = (
        OpenAICompatibleSynthesisBackend(
            "http://example.invalid/chat",
            "test-model",
            post=lambda *args, **kwargs: (
                FakeResponse(
                    readiness_response_payload(
                        content='{"status":"ok"}'
                    )
                )
            ),
        )
    )

    readiness = backend.check_readiness()

    assert not readiness.ready
    assert (
        readiness.failure_kind.value
        == "contract"
    )


def test_readiness_reports_invalid_endpoint_response():
    backend = (
        OpenAICompatibleSynthesisBackend(
            "http://example.invalid/chat",
            "test-model",
            post=lambda *args, **kwargs: (
                FakeResponse(
                    {
                        "choices": [],
                    }
                )
            ),
        )
    )

    readiness = backend.check_readiness()

    assert not readiness.ready
    assert (
        readiness.failure_kind.value
        == "response"
    )


def test_readiness_reports_transport_failure():
    import requests

    def fail_post(
        *args,
        **kwargs,
    ):
        raise requests.ConnectionError(
            "connection refused"
        )

    backend = (
        OpenAICompatibleSynthesisBackend(
            "http://example.invalid/chat",
            "test-model",
            post=fail_post,
        )
    )

    readiness = backend.check_readiness()

    assert not readiness.ready
    assert (
        readiness.failure_kind.value
        == "transport"
    )

    assert "connection refused" in (
        readiness.message
    )
