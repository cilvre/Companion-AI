import app.speech_output as speech_output


def test_speech_output_sends_clean_text_to_tts(
    monkeypatch,
):
    generated = []

    monkeypatch.setattr(
        speech_output,
        "generate_voice",
        lambda text: (
            generated.append(text)
            or "/tmp/test.wav"
        ),
    )

    monkeypatch.setattr(
        speech_output,
        "play_audio",
        lambda *args, **kwargs: object(),
    )

    speech_output.speak_companion(
        "*smiles warmly* Thank you, the operator."
    )

    assert generated == [
        "Thank you, the operator."
    ]


def test_action_only_response_does_not_call_tts(
    monkeypatch,
):
    generated = []

    monkeypatch.setattr(
        speech_output,
        "generate_voice",
        lambda text: generated.append(text),
    )

    speech_output.speak_companion(
        "*smiles and nods*"
    )

    assert generated == []
