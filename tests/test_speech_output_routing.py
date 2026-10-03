from types import SimpleNamespace

import pytest

import app.speech_output as speech_output
from app.speech_provider_selection import (
    SpeechProviderSelection,
)


class FakeSpeechProvider:
    provider_id = "test-speech"

    def __init__(
        self,
        generated,
        *,
        output="/tmp/generated.wav",
    ):
        self.generated = generated
        self.output = output

    def synthesize(
        self,
        request,
    ):
        self.generated.append(
            request
        )

        return self.output


def configure_test_voice(
    monkeypatch,
    generated,
):
    companion = SimpleNamespace(
        id="rowan",
        display_name="Rowan",
        voice_provider="test-speech",
        voice_name="rowan-canonical",
    )

    selection = SpeechProviderSelection(
        provider_id="test-speech",
        endpoint_url=(
            "http://speech.test"
        ),
        config={
            "runtime": {
                "model": "runtime-a",
            },
        },
    )

    resolved = []

    monkeypatch.setattr(
        speech_output,
        "ACTIVE_COMPANION",
        companion,
    )

    monkeypatch.setattr(
        speech_output,
        "COMPANION_DISPLAY_NAME",
        companion.display_name,
    )

    def resolve(
        provider_id,
        configured_selection,
    ):
        resolved.append(
            (
                provider_id,
                configured_selection,
            )
        )

        return FakeSpeechProvider(
            generated
        )

    monkeypatch.setattr(
        speech_output,
        "resolve_runtime_speech_provider",
        resolve,
    )

    return resolved, selection


def test_speech_output_uses_saved_output_device(
    monkeypatch,
):
    generated = []

    resolved, selection = (
        configure_test_voice(
            monkeypatch,
            generated,
        )
    )

    monkeypatch.setattr(
        speech_output,
        "APPLICATION_SETTINGS",
        SimpleNamespace(
            state=lambda: SimpleNamespace(
                output_device_id="sink.usb",
                speech_provider=selection,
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

    assert resolved == [
        (
            "test-speech",
            selection,
        )
    ]

    assert len(generated) == 1

    request = generated[0]

    assert request.text == "Hello"
    assert request.companion_id == "rowan"
    assert request.voice_id == "rowan-canonical"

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
    generated = []

    resolved, selection = (
        configure_test_voice(
            monkeypatch,
            generated,
        )
    )

    monkeypatch.setattr(
        speech_output,
        "APPLICATION_SETTINGS",
        SimpleNamespace(
            state=lambda: SimpleNamespace(
                output_device_id=None,
                speech_provider=selection,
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

    assert resolved == [
        (
            "test-speech",
            selection,
        )
    ]

    assert len(generated) == 1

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
            id="silent",
            voice_provider=None,
            voice_name=None,
        ),
    )

    def unexpected_provider(
        provider_id,
        selection,
    ):
        pytest.fail(
            "A no-voice companion must not "
            "resolve a speech provider"
        )

    monkeypatch.setattr(
        speech_output,
        "resolve_runtime_speech_provider",
        unexpected_provider,
    )

    class UnexpectedSettings:
        def state(
            self,
        ):
            pytest.fail(
                "A no-voice companion must not "
                "read speech provider settings"
            )

    monkeypatch.setattr(
        speech_output,
        "APPLICATION_SETTINGS",
        UnexpectedSettings(),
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
    assert played == []
