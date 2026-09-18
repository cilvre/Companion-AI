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
                        "identity.display_name",
                        "Rowan",
                    ),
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


def test_section_adapter_accepts_empty_inner_life_null():
    backend = (
        OpenAICompatibleSynthesisBackend(
            "http://example.invalid/chat",
            "test-model",
            post=lambda *args, **kwargs: (
                FakeResponse(
                    response_payload(
                        '{"inner_life":null}'
                    )
                )
            ),
        )
    )

    result = backend.synthesize_section(
        empty_inner_life_request()
    )

    assert (
        result.output
        is SynthesisOutput.INNER_LIFE
    )

    assert result.text is None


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
