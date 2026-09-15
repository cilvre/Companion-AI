import json

import pytest

import app.user_memory_clarification as clarification
from app.user_memory_analysis import (
    UserMemoryCandidate,
)


class FakeResponse:
    def __init__(self, content):
        self._content = content

    def raise_for_status(self):
        pass

    def json(self):
        return {
            "choices": [
                {
                    "message": {
                        "content": self._content,
                    }
                }
            ]
        }


def candidate():
    return UserMemoryCandidate(
        action="clarify",
        category="preference",
        key="favorite_color",
        value="green",
        evidence="I like green quite a bit",
        clarification_goal=(
            "determine whether green is "
            "the user's favorite color"
        ),
    )


def pending():
    return clarification.PendingUserMemoryClarification(
        category="preference",
        key="favorite_color",
        value="green",
        evidence="I like green quite a bit",
        clarification_goal=(
            "determine whether green is "
            "the user's favorite color"
        ),
    )


def resolve(result):
    return clarification.resolve_user_memory_clarification(
        pending(),
        "Yes.",
        "http://example.invalid",
        "test-model",
        lambda *args, **kwargs: FakeResponse(
            json.dumps(
                {
                    "resolution": result,
                }
            )
        ),
    )


def test_state_stores_clarification_candidate():
    state = (
        clarification.UserMemoryClarificationState()
    )

    result = state.set_candidate(
        candidate()
    )

    assert result.key == "favorite_color"
    assert result.value == "green"
    assert state.peek() == result


def test_state_consumes_pending_once():
    state = (
        clarification.UserMemoryClarificationState()
    )

    expected = state.set_candidate(
        candidate()
    )

    assert state.consume() == expected
    assert state.consume() is None
    assert state.peek() is None


def test_state_can_be_cleared():
    state = (
        clarification.UserMemoryClarificationState()
    )

    state.set_candidate(
        candidate()
    )

    state.clear()

    assert state.peek() is None


def test_non_clarification_candidate_is_rejected():
    state = (
        clarification.UserMemoryClarificationState()
    )

    invalid = UserMemoryCandidate(
        action="save",
        category="preference",
        key="favorite_color",
        value="green",
        evidence="My favorite color is green.",
        clarification_goal=None,
    )

    with pytest.raises(
        ValueError,
        match="must require clarification",
    ):
        state.set_candidate(invalid)


@pytest.mark.parametrize(
    (
        "model_result",
        "expected",
    ),
    [
        ("confirm", "confirm"),
        ("reject", "reject"),
        ("unresolved", "unresolved"),
    ],
)
def test_valid_resolution_is_returned(
    model_result,
    expected,
):
    assert resolve(model_result) == expected


def test_invalid_resolution_fails_closed():
    assert resolve("probably") == "unresolved"


def test_invalid_json_fails_closed():
    result = (
        clarification.resolve_user_memory_clarification(
            pending(),
            "Yes.",
            "http://example.invalid",
            "test-model",
            lambda *args, **kwargs: FakeResponse(
                "not-json"
            ),
        )
    )

    assert result == "unresolved"


def test_prompt_describes_confirmation_contract():
    captured = {}

    def fake_post(
        url,
        *,
        json,
        timeout,
    ):
        captured["payload"] = json

        return FakeResponse(
            '{"resolution":"confirm"}'
        )

    result = (
        clarification.resolve_user_memory_clarification(
            pending(),
            "Yeah, definitely.",
            "http://example.invalid",
            "test-model",
            fake_post,
        )
    )

    assert result == "confirm"

    prompt = " ".join(
        captured["payload"]["messages"][1]["content"]
        .lower()
        .split()
    )

    assert "favorite_color" in prompt
    assert "green" in prompt
    assert "immediately following" not in prompt
    assert "supplies a different value" in prompt
    assert "analyzed separately" in prompt
