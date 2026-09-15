import pytest

import app.conversation as conversation
import app.interaction as interaction


@pytest.fixture(autouse=True)
def reset_conversation_state():
    conversation.conversation_history = []
    conversation.conversation_state[
        "one_sentence_mode"
    ] = False
    interaction.USER_MEMORY_CLARIFICATIONS.clear()

    yield

    conversation.conversation_history = []
    interaction.USER_MEMORY_CLARIFICATIONS.clear()
    conversation.conversation_state[
        "one_sentence_mode"
    ] = False


def disable_commands(monkeypatch):
    monkeypatch.setattr(
        interaction,
        "process_memory_command",
        lambda user_text: False,
    )


def accept_memory_candidates(monkeypatch):
    monkeypatch.setattr(
        interaction,
        "validate_user_memory_candidate",
        lambda candidate, text: True,
    )


def disable_extraction(monkeypatch):
    monkeypatch.setattr(
        interaction,
        "analyze_user_memories",
        lambda user_text: (),
    )

    monkeypatch.setattr(
        interaction,
        "extract_memories",
        lambda user_text, response: None,
    )


def test_voice_and_text_share_conversation_history(
    monkeypatch,
):
    disable_commands(monkeypatch)
    disable_extraction(monkeypatch)

    monkeypatch.setattr(
        conversation,
        "build_system_prompt",
        lambda one_sentence_mode=False: "SYSTEM",
    )

    responses = iter(
        [
            ("First response", None),
            ("Second response", None),
        ]
    )

    seen_messages = []

    def fake_generate_response(messages):
        seen_messages.append(
            [
                dict(message)
                for message in messages
            ]
        )

        return next(responses)

    monkeypatch.setattr(
        conversation,
        "generate_response",
        fake_generate_response,
    )

    voice_turn = interaction.process_companion_turn(
        "This came from the microphone.",
        source="voice",
    )

    text_turn = interaction.process_companion_turn(
        "This was typed.",
        source="text",
    )

    assert voice_turn.source == "voice"
    assert text_turn.source == "text"

    assert voice_turn.response_text == (
        "First response"
    )
    assert text_turn.response_text == (
        "Second response"
    )

    assert len(seen_messages) == 2

    assert seen_messages[0] == [
        {
            "role": "system",
            "content": "SYSTEM",
        },
        {
            "role": "user",
            "content": (
                "This came from the microphone."
            ),
        },
    ]

    assert seen_messages[1] == [
        {
            "role": "system",
            "content": "SYSTEM",
        },
        {
            "role": "user",
            "content": (
                "This came from the microphone."
            ),
        },
        {
            "role": "assistant",
            "content": "First response",
        },
        {
            "role": "user",
            "content": "This was typed.",
        },
    ]

    assert conversation.conversation_history == [
        {
            "role": "user",
            "content": (
                "This came from the microphone."
            ),
        },
        {
            "role": "assistant",
            "content": "First response",
        },
        {
            "role": "user",
            "content": "This was typed.",
        },
        {
            "role": "assistant",
            "content": "Second response",
        },
    ]


def test_normal_turn_runs_memory_extraction(
    monkeypatch,
):
    disable_commands(monkeypatch)

    monkeypatch.setattr(
        interaction,
        "ask_companion",
        lambda user_text: "Companion reply",
    )

    extracted = []

    monkeypatch.setattr(
        interaction,
        "analyze_user_memories",
        lambda user_text: (
            extracted.append(
                ("user", user_text)
            )
            or ()
        ),
    )

    monkeypatch.setattr(
        interaction,
        "extract_memories",
        lambda user_text, response: extracted.append(
            (
                "companion",
                user_text,
                response,
            )
        ),
    )

    turn = interaction.process_companion_turn(
        "Rememberable conversation.",
        source="text",
    )

    assert turn.kind == "conversation"
    assert turn.response_text == "Companion reply"

    assert extracted == [
        (
            "user",
            "Rememberable conversation.",
        ),
        (
            "companion",
            "Rememberable conversation.",
            "Companion reply",
        ),
    ]


def test_memory_command_bypasses_llm_and_extraction(
    monkeypatch,
):
    monkeypatch.setattr(
        interaction,
        "process_memory_command",
        lambda user_text: True,
    )

    def unexpected(*args, **kwargs):
        pytest.fail(
            "downstream conversation work "
            "must not run"
        )

    monkeypatch.setattr(
        interaction,
        "ask_companion",
        unexpected,
    )

    monkeypatch.setattr(
        interaction,
        "analyze_user_memories",
        unexpected,
    )

    monkeypatch.setattr(
        interaction,
        "extract_memories",
        unexpected,
    )

    turn = interaction.process_companion_turn(
        "Forget my favorite color.",
        source="text",
    )

    assert turn.kind == "memory_command"
    assert turn.response_text == (
        "Okay. I'll forget that."
    )


def test_conversation_mode_command_bypasses_llm(
    monkeypatch,
):
    disable_commands(monkeypatch)

    def unexpected(*args, **kwargs):
        pytest.fail(
            "LLM must not run for a mode command"
        )

    monkeypatch.setattr(
        interaction,
        "ask_companion",
        unexpected,
    )

    turn = interaction.process_companion_turn(
        "one sentence mode",
        source="voice",
    )

    assert turn.kind == "conversation_command"
    assert turn.response_text == (
        "One sentence mode enabled."
    )

    assert conversation.is_conversation_mode_enabled(
        "one_sentence_mode"
    )


def test_no_response_does_not_extract_memories(
    monkeypatch,
):
    disable_commands(monkeypatch)

    monkeypatch.setattr(
        interaction,
        "ask_companion",
        lambda user_text: None,
    )

    analyzed = []

    monkeypatch.setattr(
        interaction,
        "analyze_user_memories",
        lambda user_text: (
            analyzed.append(user_text)
            or ()
        ),
    )

    def unexpected(*args, **kwargs):
        pytest.fail(
            "companion/shared memory extraction "
            "must not run without a response"
        )

    monkeypatch.setattr(
        interaction,
        "extract_memories",
        unexpected,
    )

    turn = interaction.process_companion_turn(
        "Hello?",
        source="text",
    )

    assert turn.kind == "no_response"
    assert turn.response_text is None

    assert analyzed == [
        "Hello?",
    ]


def test_empty_turn_does_nothing(
    monkeypatch,
):
    def unexpected(*args, **kwargs):
        pytest.fail(
            "empty input must not enter processing"
        )

    monkeypatch.setattr(
        interaction,
        "process_memory_command",
        unexpected,
    )

    monkeypatch.setattr(
        interaction,
        "ask_companion",
        unexpected,
    )

    turn = interaction.process_companion_turn(
        "   ",
        source="text",
    )

    assert turn.user_text == ""
    assert turn.kind == "empty"
    assert turn.response_text is None


def test_explicit_user_memory_is_saved_before_response(
    monkeypatch,
):
    disable_commands(monkeypatch)
    accept_memory_candidates(monkeypatch)

    from app.user_memory_analysis import (
        UserMemoryCandidate,
    )

    saved = []
    order = []

    monkeypatch.setattr(
        interaction,
        "analyze_user_memories",
        lambda text: (
            UserMemoryCandidate(
                action="save",
                category="preference",
                key="favorite_color",
                value="green",
                evidence=(
                    "My favorite color is green."
                ),
                clarification_goal=None,
            ),
        ),
    )

    monkeypatch.setattr(
        interaction,
        "save_user_memory",
        lambda category, key, value: (
            saved.append(
                (category, key, value)
            ),
            order.append("save"),
        ),
    )

    def fake_ask(text):
        order.append("ask")
        return "Green suits you."

    monkeypatch.setattr(
        interaction,
        "ask_companion",
        fake_ask,
    )

    monkeypatch.setattr(
        interaction,
        "extract_memories",
        lambda text, answer: None,
    )

    turn = interaction.process_companion_turn(
        "My favorite color is green."
    )

    assert turn.response_text == "Green suits you."

    assert saved == [
        (
            "preference",
            "favorite_color",
            "green",
        )
    ]

    assert order == [
        "save",
        "ask",
    ]


def test_clarification_candidate_guides_response_and_becomes_pending(
    monkeypatch,
):
    disable_commands(monkeypatch)
    accept_memory_candidates(monkeypatch)

    from app.user_memory_analysis import (
        UserMemoryCandidate,
    )

    candidate = UserMemoryCandidate(
        action="clarify",
        category="preference",
        key="favorite_color",
        value="green",
        evidence=(
            "I do like green quite a bit"
        ),
        clarification_goal=(
            "determine whether green is "
            "the user's favorite color"
        ),
    )

    monkeypatch.setattr(
        interaction,
        "analyze_user_memories",
        lambda text: (candidate,),
    )

    seen = {}

    def fake_ask(
        text,
        *,
        turn_guidance=None,
    ):
        seen["guidance"] = turn_guidance
        return (
            "Green clearly has some appeal for you. "
            "Is it actually your favorite color?"
        )

    monkeypatch.setattr(
        interaction,
        "ask_companion",
        fake_ask,
    )

    monkeypatch.setattr(
        interaction,
        "extract_memories",
        lambda text, answer: None,
    )

    monkeypatch.setattr(
        interaction,
        "response_asks_memory_clarification",
        lambda candidate, answer: True,
    )

    interaction.process_companion_turn(
        "Oh, I do like green quite a bit."
    )

    assert (
        "favorite color"
        in seen["guidance"]
    )

    pending = (
        interaction.USER_MEMORY_CLARIFICATIONS.peek()
    )

    assert pending is not None
    assert pending.key == "favorite_color"
    assert pending.value == "green"


def test_clarification_is_not_pending_if_companion_does_not_ask(
    monkeypatch,
):
    disable_commands(monkeypatch)
    accept_memory_candidates(monkeypatch)

    from app.user_memory_analysis import (
        UserMemoryCandidate,
    )

    candidate = UserMemoryCandidate(
        action="clarify",
        category="preference",
        key="favorite_color",
        value="green",
        evidence="I like green",
        clarification_goal=(
            "determine whether green is "
            "the user's favorite color"
        ),
    )

    monkeypatch.setattr(
        interaction,
        "analyze_user_memories",
        lambda text: (candidate,),
    )

    monkeypatch.setattr(
        interaction,
        "ask_companion",
        lambda text, turn_guidance=None: (
            "Green can be a great color."
        ),
    )

    monkeypatch.setattr(
        interaction,
        "extract_memories",
        lambda text, answer: None,
    )

    monkeypatch.setattr(
        interaction,
        "response_asks_memory_clarification",
        lambda candidate, answer: False,
    )

    interaction.process_companion_turn(
        "I like green."
    )

    assert (
        interaction.USER_MEMORY_CLARIFICATIONS.peek()
        is None
    )


def test_confirmed_pending_memory_is_saved(
    monkeypatch,
):
    disable_commands(monkeypatch)

    from app.user_memory_analysis import (
        UserMemoryCandidate,
    )

    interaction.USER_MEMORY_CLARIFICATIONS.set_candidate(
        UserMemoryCandidate(
            action="clarify",
            category="preference",
            key="favorite_color",
            value="green",
            evidence="I like green",
            clarification_goal=(
                "determine whether green is "
                "the user's favorite color"
            ),
        )
    )

    monkeypatch.setattr(
        interaction,
        "resolve_user_memory_clarification",
        lambda pending, text: "confirm",
    )

    saved = []

    monkeypatch.setattr(
        interaction,
        "save_user_memory",
        lambda category, key, value: saved.append(
            (category, key, value)
        ),
    )

    monkeypatch.setattr(
        interaction,
        "analyze_user_memories",
        lambda text: (),
    )

    monkeypatch.setattr(
        interaction,
        "ask_companion",
        lambda text: "Got it.",
    )

    monkeypatch.setattr(
        interaction,
        "extract_memories",
        lambda text, answer: None,
    )

    interaction.process_companion_turn(
        "Yes."
    )

    assert saved == [
        (
            "preference",
            "favorite_color",
            "green",
        )
    ]

    assert (
        interaction.USER_MEMORY_CLARIFICATIONS.peek()
        is None
    )


def test_rejected_pending_value_can_be_replaced_by_explicit_fact(
    monkeypatch,
):
    disable_commands(monkeypatch)
    accept_memory_candidates(monkeypatch)

    from app.user_memory_analysis import (
        UserMemoryCandidate,
    )

    interaction.USER_MEMORY_CLARIFICATIONS.set_candidate(
        UserMemoryCandidate(
            action="clarify",
            category="preference",
            key="favorite_color",
            value="green",
            evidence="I like green",
            clarification_goal=(
                "determine whether green is "
                "the user's favorite color"
            ),
        )
    )

    monkeypatch.setattr(
        interaction,
        "resolve_user_memory_clarification",
        lambda pending, text: "reject",
    )

    monkeypatch.setattr(
        interaction,
        "analyze_user_memories",
        lambda text: (
            UserMemoryCandidate(
                action="save",
                category="preference",
                key="favorite_color",
                value="blue",
                evidence=(
                    "blue is actually my favorite"
                ),
                clarification_goal=None,
            ),
        ),
    )

    saved = []

    monkeypatch.setattr(
        interaction,
        "save_user_memory",
        lambda category, key, value: saved.append(
            (category, key, value)
        ),
    )

    monkeypatch.setattr(
        interaction,
        "ask_companion",
        lambda text: "Blue, then.",
    )

    monkeypatch.setattr(
        interaction,
        "extract_memories",
        lambda text, answer: None,
    )

    interaction.process_companion_turn(
        "No, blue is actually my favorite."
    )

    assert saved == [
        (
            "preference",
            "favorite_color",
            "blue",
        )
    ]


def test_failed_response_does_not_leave_clarification_pending(
    monkeypatch,
):
    disable_commands(monkeypatch)
    accept_memory_candidates(monkeypatch)

    from app.user_memory_analysis import (
        UserMemoryCandidate,
    )

    monkeypatch.setattr(
        interaction,
        "analyze_user_memories",
        lambda text: (
            UserMemoryCandidate(
                action="clarify",
                category="preference",
                key="favorite_color",
                value="green",
                evidence="I like green",
                clarification_goal=(
                    "determine whether green is "
                    "the user's favorite color"
                ),
            ),
        ),
    )

    monkeypatch.setattr(
        interaction,
        "ask_companion",
        lambda text, turn_guidance=None: None,
    )

    monkeypatch.setattr(
        interaction,
        "extract_memories",
        lambda text, answer: None,
    )

    turn = interaction.process_companion_turn(
        "I like green."
    )

    assert turn.kind == "no_response"

    assert (
        interaction.USER_MEMORY_CLARIFICATIONS.peek()
        is None
    )


def test_rejected_memory_candidate_never_saves_or_clarifies(
    monkeypatch,
):
    disable_commands(monkeypatch)

    from app.user_memory_analysis import (
        UserMemoryCandidate,
    )

    candidate = UserMemoryCandidate(
        action="save",
        category="preference",
        key="favorite_green_shade",
        value="jade green",
        evidence=(
            "I think I like jade green "
            "as a shade of green"
        ),
        clarification_goal=None,
    )

    monkeypatch.setattr(
        interaction,
        "analyze_user_memories",
        lambda text: (candidate,),
    )

    monkeypatch.setattr(
        interaction,
        "validate_user_memory_candidate",
        lambda candidate, text: False,
    )

    saved = []

    monkeypatch.setattr(
        interaction,
        "save_user_memory",
        lambda *args: saved.append(args),
    )

    seen = {}

    def fake_ask(
        text,
        *,
        turn_guidance=None,
    ):
        seen["guidance"] = turn_guidance
        return "Jade green is a lovely shade."

    monkeypatch.setattr(
        interaction,
        "ask_companion",
        fake_ask,
    )

    monkeypatch.setattr(
        interaction,
        "extract_memories",
        lambda text, answer: None,
    )

    interaction.process_companion_turn(
        "I think I like jade green as a shade of green"
    )

    assert saved == []
    assert seen["guidance"] is None

    assert (
        interaction.USER_MEMORY_CLARIFICATIONS.peek()
        is None
    )
