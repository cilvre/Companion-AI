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
    ):
        self.generated = generated

    def synthesize(
        self,
        request,
    ):
        self.generated.append(
            request
        )

        return "/tmp/test.wav"


def configure_test_voice(
    monkeypatch,
    generated,
):
    selection = SpeechProviderSelection(
        provider_id="test-speech",
        endpoint_url=(
            "http://speech.test"
        ),
    )

    monkeypatch.setattr(
        speech_output,
        "ACTIVE_COMPANION",
        SimpleNamespace(
            id="rowan",
            voice_provider="test-speech",
            voice_name="rowan-canonical",
        ),
    )

    monkeypatch.setattr(
        speech_output,
        "APPLICATION_SETTINGS",
        SimpleNamespace(
            state=lambda: SimpleNamespace(
                output_device_id=None,
                speech_provider=selection,
                fast_speech=False,
            )
        ),
    )

    monkeypatch.setattr(
        speech_output,
        "resolve_runtime_speech_provider",
        lambda provider_id, configured, **kwargs: (
            FakeSpeechProvider(
                generated
            )
        ),
    )


def test_speech_output_sends_clean_text_to_provider(
    monkeypatch,
):
    generated = []

    configure_test_voice(
        monkeypatch,
        generated,
    )

    monkeypatch.setattr(
        speech_output,
        "play_audio",
        lambda *args, **kwargs: None,
    )

    speech_output.speak_companion(
        "*smiles warmly* Thank you, Alex."
    )

    assert len(generated) == 1

    assert (
        generated[0].text
        == "Thank you, Alex."
    )


def test_action_only_response_does_not_resolve_provider(
    monkeypatch,
):
    monkeypatch.setattr(
        speech_output,
        "ACTIVE_COMPANION",
        SimpleNamespace(
            id="rowan",
            voice_provider="test-speech",
            voice_name="rowan-canonical",
        ),
    )

    def unexpected_provider(
        provider_id,
        selection,
    ):
        pytest.fail(
            "Action-only text must not reach "
            "runtime speech provider resolution"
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
                "Action-only text must not read "
                "speech provider settings"
            )

    monkeypatch.setattr(
        speech_output,
        "APPLICATION_SETTINGS",
        UnexpectedSettings(),
    )

    speech_output.speak_companion(
        "*smiles and nods*"
    )
