import pytest

import app.conversation as conversation
import app.interaction as interaction


@pytest.fixture(autouse=True)
def reset_conversation_state():
    conversation.conversation_history = []
    conversation.conversation_state[
        "one_sentence_mode"
    ] = False

    yield

    conversation.conversation_history = []
    conversation.conversation_state[
        "one_sentence_mode"
    ] = False


def disable_commands(monkeypatch):
    monkeypatch.setattr(
        interaction,
        "process_memory_command",
        lambda user_text: False,
    )


def disable_extraction(monkeypatch):
    monkeypatch.setattr(
        interaction,
        "extract_user_memories",
        lambda user_text: None,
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
        "extract_user_memories",
        lambda user_text: extracted.append(
            ("user", user_text)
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
    assert turn.should_speak is True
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
        "extract_user_memories",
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
    assert turn.should_speak is False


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
    assert turn.should_speak is False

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

    def unexpected(*args, **kwargs):
        pytest.fail(
            "memory extraction must not run "
            "without a response"
        )

    monkeypatch.setattr(
        interaction,
        "extract_user_memories",
        unexpected,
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
    assert turn.should_speak is False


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
    assert turn.should_speak is False
