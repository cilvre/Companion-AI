import json

import pytest

from app.creator.draft import (
    StartingContextBlueprint,
)
from app.creator.openai_ready_greeting import (
    OpenAICompatibleReadyGreetingGenerator,
    ReadyGreetingContractError,
)
from app.creator.ready_greeting import (
    ReadyGreetingRequest,
    ReadyGreetingResult,
)
from app.creator.synthesis import (
    PersonaSynthesisResult,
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


def request():
    return ReadyGreetingRequest(
        display_name="Rowan",
        synthesis=PersonaSynthesisResult(
            identity="Thoughtful and independent.",
            personality="Warm and observant.",
            conversation="Direct, with dry humor.",
            relationship="Affectionate but autonomous.",
            inner_life="Curious and reflective.",
            presentation="Calm and grounded.",
        ),
        starting_context=(
            StartingContextBlueprint(
                relationship_state=(
                    "They know each other fairly well."
                ),
                user_facts=(
                    "The user works nights.",
                ),
                companion_facts=(
                    "Rowan restores old cameras.",
                ),
                shared_history=(
                    "They met discussing old novels.",
                ),
                shared_context=(
                    "They are reading the same book.",
                ),
            )
        ),
    )


def response_payload(
    content,
    *,
    finish_reason="stop",
):
    return {
        "model": "reported-model",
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
    }


def test_openai_ready_greeting_posts_strict_request():
    captured = {}

    response = FakeResponse(
        response_payload(
            json.dumps(
                {
                    "greeting": (
                        "There you are. How was the night?"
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

    generator = (
        OpenAICompatibleReadyGreetingGenerator(
            "http://127.0.0.1:1234/v1/chat/completions",
            "creator-model",
            temperature=0.35,
            max_tokens=320,
            timeout_seconds=45,
            extra_request_fields={
                "chat_template_kwargs": {
                    "enable_thinking": False,
                },
            },
            post=fake_post,
        )
    )

    result = (
        generator.generate_ready_greeting(
            request()
        )
    )

    assert isinstance(
        result,
        ReadyGreetingResult,
    )

    assert (
        result.greeting
        == "There you are. How was the night?"
    )

    assert captured["url"] == (
        "http://127.0.0.1:1234/v1/chat/completions"
    )

    assert captured["timeout"] == 45.0

    payload = captured["json"]

    assert payload["model"] == "creator-model"
    assert payload["temperature"] == 0.35
    assert payload["max_tokens"] == 320
    assert payload["stream"] is False

    assert payload[
        "chat_template_kwargs"
    ] == {
        "enable_thinking": False,
    }

    prompt = payload[
        "messages"
    ][1]["content"]

    assert '"reviewed_persona"' in prompt
    assert '"starting_context"' in prompt
    assert '"greeting"' in prompt

    assert response.raise_calls == 1


def test_openai_ready_greeting_preserves_strict_contract_failure():
    raw_content = (
        "```json\n"
        '{"greeting":"Hello."}'
        "\n```"
    )

    generator = (
        OpenAICompatibleReadyGreetingGenerator(
            "http://example.invalid/chat",
            "creator-model",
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
        ReadyGreetingContractError
    ) as exc_info:
        generator.generate_ready_greeting(
            request()
        )

    assert (
        exc_info.value.raw_content
        == raw_content
    )


def test_openai_ready_greeting_does_not_use_reasoning_content():
    payload = response_payload(
        ""
    )

    payload[
        "choices"
    ][0]["message"][
        "reasoning_content"
    ] = (
        '{"greeting":"Wrong source."}'
    )

    generator = (
        OpenAICompatibleReadyGreetingGenerator(
            "http://example.invalid/chat",
            "creator-model",
            post=lambda *args, **kwargs: (
                FakeResponse(
                    payload
                )
            ),
        )
    )

    with pytest.raises(
        RuntimeError,
        match="empty greeting content",
    ):
        generator.generate_ready_greeting(
            request()
        )


def test_openai_ready_greeting_rejects_truncated_result():
    generator = (
        OpenAICompatibleReadyGreetingGenerator(
            "http://example.invalid/chat",
            "creator-model",
            post=lambda *args, **kwargs: (
                FakeResponse(
                    response_payload(
                        '{"greeting":"Partial"}',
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
        generator.generate_ready_greeting(
            request()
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
def test_openai_ready_greeting_extensions_cannot_override_contract(
    field,
):
    with pytest.raises(
        ValueError,
        match="reserved fields",
    ):
        OpenAICompatibleReadyGreetingGenerator(
            "http://example.invalid/chat",
            "creator-model",
            extra_request_fields={
                field: "override",
            },
        )


def test_openai_ready_greeting_rejects_wrong_request_type():
    generator = (
        OpenAICompatibleReadyGreetingGenerator(
            "http://example.invalid/chat",
            "creator-model",
            post=lambda *args, **kwargs: None,
        )
    )

    with pytest.raises(
        TypeError,
        match="ReadyGreetingRequest",
    ):
        generator.generate_ready_greeting(
            object()
        )
