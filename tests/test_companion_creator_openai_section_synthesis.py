import json

import pytest

from app.creator.openai_synthesis import (
    OpenAICompatibleSynthesisBackend,
    SynthesisContractError,
    SynthesisGenerationMetadata,
)
from app.creator.output_provenance import (
    OutputProvenance,
    SemanticBinding,
    StageInputProjection,
)
from app.creator.section_ownership import (
    SynthesisOutput,
)
from app.creator.synthesis import (
    SectionSynthesisRequest,
    SectionSynthesisResult,
)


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


def identity_request():
    provenance = OutputProvenance(
        output=SynthesisOutput.IDENTITY,
        sources=(
            StageInputProjection(
                stage_id="basics",
                revision_number=1,
                bindings=(
                    SemanticBinding(
                        "persona.identity_summary",
                        (
                            "A thoughtful and "
                            "independent person."
                        ),
                    ),
                    SemanticBinding(
                        "persona.identity_notes",
                        (
                            "Protective of autonomy.",
                        ),
                    ),
                ),
            ),
            StageInputProjection(
                stage_id="naming",
                revision_number=1,
                bindings=(
                    SemanticBinding(
                        "identity.display_name",
                        "Rowan",
                    ),
                ),
            ),
        ),
    )

    return SectionSynthesisRequest(
        provenance
    )


def empty_inner_life_request():
    return SectionSynthesisRequest(
        OutputProvenance(
            output=(
                SynthesisOutput.INNER_LIFE
            ),
            sources=(
                StageInputProjection(
                    stage_id="own_life",
                    revision_number=1,
                    bindings=(
                        SemanticBinding(
                            (
                                "persona.inner_life."
                                "interest_themes"
                            ),
                            (),
                        ),
                        SemanticBinding(
                            (
                                "persona.inner_life."
                                "motivations"
                            ),
                            (),
                        ),
                        SemanticBinding(
                            "persona.inner_life.notes",
                            (),
                        ),
                        SemanticBinding(
                            (
                                "persona.inner_life."
                                "preferences"
                            ),
                            (),
                        ),
                        SemanticBinding(
                            (
                                "persona.inner_life."
                                "quirks"
                            ),
                            (),
                        ),
                        SemanticBinding(
                            "persona.inner_life.values",
                            (),
                        ),
                    ),
                ),
            ),
        )
    )


def response_payload(
    content,
    *,
    finish_reason="stop",
):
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
            "prompt_tokens": 100,
            "completion_tokens": 25,
            "total_tokens": 125,
        },
    }


def test_section_adapter_posts_isolated_request():
    captured = {}

    response = FakeResponse(
        response_payload(
            json.dumps(
                {
                    "identity": (
                        "Rowan is thoughtful "
                        "and independent."
                    ),
                }
            )
        )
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
            max_tokens=900,
            timeout_seconds=45,
            post=fake_post,
        )
    )

    result = backend.synthesize_section(
        identity_request()
    )

    assert isinstance(
        result,
        SectionSynthesisResult,
    )

    assert (
        result.output
        is SynthesisOutput.IDENTITY
    )

    assert (
        result.text
        == (
            "Rowan is thoughtful "
            "and independent."
        )
    )

    assert captured["url"] == (
        "http://127.0.0.1:1234"
        "/v1/chat/completions"
    )

    assert captured["timeout"] == 45.0

    payload = captured["json"]

    assert payload["model"] == "test-model"
    assert payload["temperature"] == 0.25
    assert payload["max_tokens"] == 900
    assert payload["stream"] is False

    prompt = (
        payload[
            "messages"
        ][1]["content"]
    )

    assert '"output": "identity"' in prompt
    assert "identity_summary" in prompt

    assert "presence_traits" not in prompt
    assert '"conversation"' not in prompt
    assert '"relationship"' not in prompt
    assert '"presentation"' not in prompt

    assert response.raise_calls == 1


def test_section_adapter_reuses_provider_extensions():
    captured = {}

    def fake_post(
        url,
        *,
        json,
        timeout,
    ):
        captured["json"] = json

        return FakeResponse(
            response_payload(
                '{"identity":"Identity prose."}'
            )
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

    backend.synthesize_section(
        identity_request()
    )

    assert captured["json"][
        "chat_template_kwargs"
    ] == {
        "enable_thinking": False,
    }


def test_section_adapter_records_shared_metadata():
    backend = (
        OpenAICompatibleSynthesisBackend(
            "http://example.invalid/chat",
            "requested-model",
            post=lambda *args, **kwargs: (
                FakeResponse(
                    response_payload(
                        (
                            '{"identity":'
                            '"Identity prose."}'
                        )
                    )
                )
            ),
        )
    )

    backend.synthesize_section(
        identity_request()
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
    assert metadata.prompt_tokens == 100
    assert metadata.completion_tokens == 25
    assert metadata.total_tokens == 125


def test_section_adapter_keeps_json_strict_and_preserves_raw_content():
    raw_content = (
        "```json\n"
        '{"identity":"Identity prose."}'
        "\n```"
    )

    backend = (
        OpenAICompatibleSynthesisBackend(
            "http://example.invalid/chat",
            "test-model",
            post=lambda *args, **kwargs: (
                FakeResponse(
                    response_payload(
                        raw_content
                    )
                )
            ),
        )
    )

    with pytest.raises(
        SynthesisContractError
    ) as exc_info:
        backend.synthesize_section(
            identity_request()
        )

    assert (
        exc_info.value.raw_content
        == raw_content
    )


def test_section_adapter_does_not_use_reasoning_content():
    payload = response_payload(
        ""
    )

    payload[
        "choices"
    ][0]["message"][
        "reasoning_content"
    ] = (
        '{"identity":"Wrong source."}'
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
        backend.synthesize_section(
            identity_request()
        )


def test_section_adapter_rejects_truncated_result():
    backend = (
        OpenAICompatibleSynthesisBackend(
            "http://example.invalid/chat",
            "test-model",
            post=lambda *args, **kwargs: (
                FakeResponse(
                    response_payload(
                        '{"identity":"partial"}',
                        finish_reason="length",
                    )
                )
            ),
        )
    )

    with pytest.raises(
        RuntimeError,
        match="truncated",
    ):
        backend.synthesize_section(
            identity_request()
        )

    assert (
        backend
        .last_generation_metadata
        .finish_reason
        == "length"
    )


def test_section_adapter_rejects_empty_inner_life_request():
    backend = (
        OpenAICompatibleSynthesisBackend(
            "http://example.invalid/chat",
            "test-model",
            post=lambda *args, **kwargs: (
                FakeResponse(
                    response_payload(
                        '{"inner_life":"invented"}'
                    )
                )
            ),
        )
    )

    with pytest.raises(
        ValueError,
        match="requires authored inputs",
    ):
        backend.synthesize_section(
            empty_inner_life_request()
        )


def test_section_adapter_rejects_wrong_request_type():
    backend = (
        OpenAICompatibleSynthesisBackend(
            "http://example.invalid/chat",
            "test-model",
            post=lambda *args, **kwargs: None,
        )
    )

    with pytest.raises(
        TypeError,
        match="SectionSynthesisRequest",
    ):
        backend.synthesize_section(
            object()
        )


@pytest.mark.parametrize(
    "field",
    (
        "model",
        "messages",
        "temperature",
        "max_tokens",
        "stream",
    ),
)
def test_section_adapter_extra_fields_cannot_override_core_contract(
    field,
):
    with pytest.raises(
        ValueError,
        match="reserved fields",
    ):
        OpenAICompatibleSynthesisBackend(
            "http://example.invalid/chat",
            "test-model",
            extra_request_fields={
                field: "override",
            },
        )


@pytest.mark.parametrize(
    (
        "kwargs",
        "error_type",
    ),
    (
        (
            {
                "temperature": "warm",
            },
            TypeError,
        ),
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
    ),
)
def test_section_adapter_rejects_invalid_generation_settings(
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


def test_section_adapter_rejects_missing_choices():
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
        backend.synthesize_section(
            identity_request()
        )


def test_section_adapter_rejects_missing_message():
    backend = (
        OpenAICompatibleSynthesisBackend(
            "http://example.invalid/chat",
            "test-model",
            post=lambda *args, **kwargs: (
                FakeResponse(
                    {
                        "model": "reported-test-model",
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
        backend.synthesize_section(
            identity_request()
        )


def test_section_adapter_rejects_empty_content():
    backend = (
        OpenAICompatibleSynthesisBackend(
            "http://example.invalid/chat",
            "test-model",
            post=lambda *args, **kwargs: (
                FakeResponse(
                    response_payload(
                        "   "
                    )
                )
            ),
        )
    )

    with pytest.raises(
        RuntimeError,
        match="empty synthesis content",
    ):
        backend.synthesize_section(
            identity_request()
        )


def test_section_metadata_is_cleared_before_each_generation_attempt():
    calls = 0

    def fake_post(
        *args,
        **kwargs,
    ):
        nonlocal calls

        calls += 1

        if calls == 1:
            return FakeResponse(
                response_payload(
                    '{"identity":"Identity prose."}'
                )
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

    backend.synthesize_section(
        identity_request()
    )

    assert (
        backend.last_generation_metadata
        is not None
    )

    with pytest.raises(
        RuntimeError,
        match="no response choices",
    ):
        backend.synthesize_section(
            identity_request()
        )

    assert (
        backend.last_generation_metadata
        is None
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

    readiness = (
        backend.check_readiness()
    )

    assert readiness.ready
    assert (
        readiness.requested_model
        == "test-model"
    )

    assert (
        readiness.reported_model
        == "reported-test-model"
    )

    assert readiness.failure_kind is None
    assert readiness.raw_content is None

    payload = captured[
        "json"
    ]

    assert payload[
        "model"
    ] == "test-model"

    assert payload[
        "temperature"
    ] == 0.25

    assert payload[
        "max_tokens"
    ] == 1600

    assert payload[
        "stream"
    ] is False

    assert payload[
        "chat_template_kwargs"
    ] == {
        "enable_thinking": False,
    }

    assert (
        '{"status":"ready"}'
        in payload[
            "messages"
        ][1]["content"]
    )

    assert (
        captured[
            "timeout"
        ]
        == 45.0
    )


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

    readiness = (
        backend.check_readiness()
    )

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

    readiness = (
        backend.check_readiness()
    )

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
                        content=(
                            '{"status":"ok"}'
                        )
                    )
                )
            ),
        )
    )

    readiness = (
        backend.check_readiness()
    )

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

    readiness = (
        backend.check_readiness()
    )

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

    readiness = (
        backend.check_readiness()
    )

    assert not readiness.ready

    assert (
        readiness.failure_kind.value
        == "transport"
    )

    assert (
        "connection refused"
        in readiness.message
    )
