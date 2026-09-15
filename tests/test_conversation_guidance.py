import app.conversation as conversation


def test_turn_guidance_is_temporary(
    monkeypatch,
):
    conversation.conversation_history = []

    monkeypatch.setattr(
        conversation,
        "build_system_prompt",
        lambda one_sentence_mode=False: (
            "BASE SYSTEM"
        ),
    )

    captured = []

    def fake_generate_response(messages):
        captured.append(
            [
                dict(message)
                for message in messages
            ]
        )

        return (
            "Is green your favorite color?",
            None,
        )

    monkeypatch.setattr(
        conversation,
        "generate_response",
        fake_generate_response,
    )

    answer = conversation.ask_companion(
        "I like green.",
        turn_guidance=(
            "Clarify whether green is "
            "the user's favorite color."
        ),
    )

    assert answer == (
        "Is green your favorite color?"
    )

    system = captured[0][0]["content"]

    assert "BASE SYSTEM" in system
    assert "TURN-SPECIFIC GUIDANCE" in system
    assert "favorite color" in system

    assert conversation.conversation_history == [
        {
            "role": "user",
            "content": "I like green.",
        },
        {
            "role": "assistant",
            "content": (
                "Is green your favorite color?"
            ),
        },
    ]

    assert all(
        "TURN-SPECIFIC GUIDANCE"
        not in message["content"]
        for message
        in conversation.conversation_history
    )
