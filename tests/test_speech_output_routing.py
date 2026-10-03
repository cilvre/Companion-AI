from types import SimpleNamespace

import app.speech_output as speech_output


def test_speech_output_uses_saved_output_device(
    monkeypatch,
):
    monkeypatch.setattr(
        speech_output,
        "generate_voice",
        lambda text: "/tmp/generated.wav",
    )

    monkeypatch.setattr(
        speech_output,
        "APPLICATION_SETTINGS",
        SimpleNamespace(
            state=lambda: SimpleNamespace(
                output_device_id="sink.usb"
            )
        ),
    )

    seen = []

    monkeypatch.setattr(
        speech_output,
        "play_audio",
        lambda audio_file, **kwargs: (
            seen.append(
                (
                    audio_file,
                    kwargs,
                )
            )
        ),
    )

    speech_output.speak_companion(
        "Hello",
        volume=0.42,
    )

    assert seen == [
        (
            "/tmp/generated.wav",
            {
                "volume": 0.42,
                "output_device_id": (
                    "sink.usb"
                ),
            },
        )
    ]


def test_speech_output_uses_system_default_when_unset(
    monkeypatch,
):
    monkeypatch.setattr(
        speech_output,
        "generate_voice",
        lambda text: "/tmp/generated.wav",
    )

    monkeypatch.setattr(
        speech_output,
        "APPLICATION_SETTINGS",
        SimpleNamespace(
            state=lambda: SimpleNamespace(
                output_device_id=None
            )
        ),
    )

    seen = []

    monkeypatch.setattr(
        speech_output,
        "play_audio",
        lambda audio_file, **kwargs: (
            seen.append(kwargs)
        ),
    )

    speech_output.speak_companion(
        "Hello",
        volume=0.5,
    )

    assert seen == [
        {
            "volume": 0.5,
            "output_device_id": None,
        }
    ]


def test_speech_output_skips_tts_when_active_companion_has_no_voice(
    monkeypatch,
):
    monkeypatch.setattr(
        speech_output,
        "ACTIVE_COMPANION",
        SimpleNamespace(
            voice_name=None
        ),
    )

    generated = []

    monkeypatch.setattr(
        speech_output,
        "generate_voice",
        lambda text: generated.append(
            text
        ),
    )

    played = []

    monkeypatch.setattr(
        speech_output,
        "play_audio",
        lambda *args, **kwargs: (
            played.append(
                (
                    args,
                    kwargs,
                )
            )
        ),
    )

    result = (
        speech_output.speak_companion(
            "Hello without a voice."
        )
    )

    assert result is None
    assert generated == []
    assert played == []
