import json

import app.user_memory_analysis as analysis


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


def analyze(
    user_text,
    result,
):
    return analysis.analyze_user_memories(
        user_text,
        "Test Companion",
        "http://example.invalid",
        "test-model",
        lambda *args, **kwargs: FakeResponse(
            json.dumps(result)
        ),
    )


def test_explicit_memory_candidate_is_accepted():
    text = "My favorite color is green."

    candidates = analyze(
        text,
        [
            {
                "action": "save",
                "category": "preference",
                "key": "favorite_color",
                "value": "green",
                "evidence": text,
                "clarification_goal": None,
            }
        ],
    )

    assert candidates == (
        analysis.UserMemoryCandidate(
            action="save",
            category="preference",
            key="favorite_color",
            value="green",
            evidence=text,
            clarification_goal=None,
        ),
    )


def test_clarification_candidate_is_accepted():
    text = "Oh, I do like green quite a bit."

    candidates = analyze(
        text,
        [
            {
                "action": "clarify",
                "category": "preference",
                "key": "favorite_color",
                "value": "green",
                "evidence": (
                    "I do like green quite a bit"
                ),
                "clarification_goal": (
                    "determine whether green is "
                    "the user's favorite color"
                ),
            }
        ],
    )

    assert len(candidates) == 1
    assert candidates[0].action == "clarify"
    assert candidates[0].value == "green"


def test_invented_evidence_is_rejected():
    candidates = analyze(
        "Do you like smiling?",
        [
            {
                "action": "save",
                "category": "preference",
                "key": "smiling_preference",
                "value": "likes smiling",
                "evidence": "I like smiling",
                "clarification_goal": None,
            }
        ],
    )

    assert candidates == ()


def test_out_of_contract_category_is_rejected():
    text = "Please remember this request."

    candidates = analyze(
        text,
        [
            {
                "action": "save",
                "category": "request",
                "key": "request",
                "value": "remember request",
                "evidence": text,
                "clarification_goal": None,
            }
        ],
    )

    assert candidates == ()


def test_out_of_contract_action_is_rejected():
    text = "My favorite color is green."

    candidates = analyze(
        text,
        [
            {
                "action": "guess",
                "category": "preference",
                "key": "favorite_color",
                "value": "green",
                "evidence": text,
                "clarification_goal": None,
            }
        ],
    )

    assert candidates == ()


def test_clarification_requires_goal():
    text = "I really like green."

    candidates = analyze(
        text,
        [
            {
                "action": "clarify",
                "category": "preference",
                "key": "favorite_color",
                "value": "green",
                "evidence": text,
                "clarification_goal": None,
            }
        ],
    )

    assert candidates == ()


def test_only_one_clarification_survives():
    text = "I like green and hiking."

    candidates = analyze(
        text,
        [
            {
                "action": "clarify",
                "category": "preference",
                "key": "favorite_color",
                "value": "green",
                "evidence": "I like green",
                "clarification_goal": (
                    "determine whether green is "
                    "the user's favorite color"
                ),
            },
            {
                "action": "clarify",
                "category": "interest",
                "key": "favorite_activity",
                "value": "hiking",
                "evidence": "hiking",
                "clarification_goal": (
                    "determine whether hiking is "
                    "the user's favorite activity"
                ),
            },
        ],
    )

    assert len(candidates) == 1
    assert candidates[0].key == "favorite_color"


def test_prompt_rejects_known_regressions():
    captured = {}

    def fake_post(
        url,
        *,
        json,
        timeout,
    ):
        captured["payload"] = json
        return FakeResponse("[]")

    analysis.analyze_user_memories(
        "Do you like smiling?",
        "Test Companion",
        "http://example.invalid",
        "test-model",
        fake_post,
    )

    prompt = " ".join(
        captured["payload"]["messages"][1]["content"]
        .lower()
        .split()
    )

    assert "do you like smiling?" in prompt
    assert "my microphone test number is 42." in prompt
    assert "return at most one clarification" in prompt
    assert "evidence must be copied exactly" in prompt
