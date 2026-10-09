import pytest

from app.creator.draft import (
    StartingContextBlueprint,
)
from app.creator.ready_greeting import (
    ReadyGreetingGenerator,
    ReadyGreetingRequest,
    ReadyGreetingResult,
)
from app.creator.synthesis import (
    PersonaSynthesisResult,
)


def sample_synthesis():
    return PersonaSynthesisResult(
        identity=(
            "Rowan is thoughtful and "
            "self-directed."
        ),
        personality=(
            "Warm, observant, and quietly "
            "stubborn."
        ),
        conversation=(
            "Conversational and direct, with "
            "dry humor."
        ),
        relationship=(
            "Affectionate while respecting "
            "independence."
        ),
        inner_life=(
            "Values curiosity, craftsmanship, "
            "and private reflection."
        ),
        presentation=(
            "A calm, grounded speaking presence."
        ),
    )


def sample_context():
    return StartingContextBlueprint(
        relationship_state=(
            "They already know each other "
            "fairly well."
        ),
        user_facts=(
            "The user works nights.",
        ),
        companion_facts=(
            "Rowan restores old cameras.",
        ),
        shared_history=(
            "They first met while discussing "
            "old science-fiction novels.",
        ),
        shared_context=(
            "They are halfway through reading "
            "the same book.",
        ),
    )


def test_ready_greeting_request_exposes_only_reviewed_persona_and_context():
    request = ReadyGreetingRequest(
        display_name=" Rowan Vale ",
        synthesis=sample_synthesis(),
        starting_context=sample_context(),
    )

    assert (
        request.display_name
        == "Rowan Vale"
    )

    payload = (
        request.to_payload()
    )

    assert set(
        payload
    ) == {
        "schema_version",
        "display_name",
        "reviewed_persona",
        "starting_context",
    }

    assert (
        payload[
            "schema_version"
        ]
        == 1
    )

    assert (
        payload[
            "display_name"
        ]
        == "Rowan Vale"
    )

    assert (
        payload[
            "reviewed_persona"
        ]
        == sample_synthesis().to_mapping()
    )

    assert (
        payload[
            "starting_context"
        ]
        == {
            "relationship_state": (
                "They already know each other "
                "fairly well."
            ),
            "user_facts": [
                "The user works nights.",
            ],
            "companion_facts": [
                "Rowan restores old cameras.",
            ],
            "shared_history": [
                (
                    "They first met while discussing "
                    "old science-fiction novels."
                ),
            ],
            "shared_context": [
                (
                    "They are halfway through reading "
                    "the same book."
                ),
            ],
        }
    )

    forbidden = {
        "draft_id",
        "companion_id",
        "voice_id",
        "voice_provider",
        "provider_id",
        "operation_id",
        "prompt_template",
        "synthesis_edited",
        "provenance",
    }

    assert (
        forbidden
        .isdisjoint(
            payload
        )
    )


@pytest.mark.parametrize(
    "value",
    (
        "",
        "   ",
        123,
    ),
)
def test_ready_greeting_request_requires_display_name(
    value,
):
    error_type = (
        TypeError
        if not isinstance(
            value,
            str,
        )
        else ValueError
    )

    with pytest.raises(
        error_type
    ):
        ReadyGreetingRequest(
            display_name=value,
            synthesis=sample_synthesis(),
            starting_context=sample_context(),
        )


def test_ready_greeting_result_round_trips_strict_json():
    result = (
        ReadyGreetingResult
        .from_json(
            (
                '{"greeting": '
                '"  Hey — I’m Rowan. '
                'I’m glad you’re here.  "}'
            )
        )
    )

    assert (
        result.greeting
        == (
            "Hey — I’m Rowan. "
            "I’m glad you’re here."
        )
    )

    assert (
        result.to_mapping()
        == {
            "greeting": (
                "Hey — I’m Rowan. "
                "I’m glad you’re here."
            ),
        }
    )


@pytest.mark.parametrize(
    (
        "value",
        "error_type",
    ),
    (
        (
            "{}",
            ValueError,
        ),
        (
            (
                '{"greeting":"Hello",'
                '"extra":true}'
            ),
            ValueError,
        ),
        (
            '{"greeting":"   "}',
            ValueError,
        ),
        (
            '{"greeting":123}',
            TypeError,
        ),
        (
            "not json",
            ValueError,
        ),
    ),
)
def test_ready_greeting_result_fails_closed(
    value,
    error_type,
):
    with pytest.raises(
        error_type
    ):
        ReadyGreetingResult.from_json(
            value
        )


def test_ready_greeting_generator_protocol_is_provider_neutral():
    class FakeGreetingGenerator:
        def generate_ready_greeting(
            self,
            request,
        ):
            assert isinstance(
                request,
                ReadyGreetingRequest,
            )

            return ReadyGreetingResult(
                greeting=(
                    "Good to see you."
                ),
            )

    generator = (
        FakeGreetingGenerator()
    )

    assert isinstance(
        generator,
        ReadyGreetingGenerator,
    )

    result = (
        generator
        .generate_ready_greeting(
            ReadyGreetingRequest(
                display_name="Rowan Vale",
                synthesis=sample_synthesis(),
                starting_context=(
                    sample_context()
                ),
            )
        )
    )

    assert (
        result.greeting
        == "Good to see you."
    )


def test_ready_greeting_prompt_uses_only_authorized_payload():
    from app.creator.ready_greeting import (
        build_ready_greeting_prompt,
    )

    request = ReadyGreetingRequest(
        display_name="Rowan Vale",
        synthesis=sample_synthesis(),
        starting_context=sample_context(),
    )

    prompt = build_ready_greeting_prompt(
        request
    )

    assert '"display_name": "Rowan Vale"' in prompt
    assert '"reviewed_persona"' in prompt
    assert '"starting_context"' in prompt

    assert "The user works nights." in prompt
    assert "Rowan restores old cameras." in prompt

    assert "voice_id" not in prompt
    assert "provider_id" not in prompt
    assert "operation_id" not in prompt
    assert "prompt_template" not in prompt

    assert (
        'exactly one field named "greeting"'
        in prompt
    )


def test_ready_greeting_prompt_rejects_wrong_request_type():
    from app.creator.ready_greeting import (
        build_ready_greeting_prompt,
    )

    with pytest.raises(
        TypeError,
        match="ReadyGreetingRequest",
    ):
        build_ready_greeting_prompt(
            object()
        )
