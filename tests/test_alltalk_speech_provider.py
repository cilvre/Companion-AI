import pytest

from app.alltalk_speech_provider import (
    AllTalkSpeechProvider,
)
from app.speech_provider import (
    SpeechSynthesisRequest,
)


def test_alltalk_runtime_provider_delegates_to_legacy_adapter():
    seen = []

    provider = AllTalkSpeechProvider(
        generate=lambda text: (
            seen.append(text)
            or "/tmp/alltalk.wav"
        ),
    )

    request = SpeechSynthesisRequest(
        text="Hello from Rowan.",
        companion_id="rowan",
        voice_id="Rowan.wav",
    )

    result = provider.synthesize(
        request
    )

    assert seen == [
        "Hello from Rowan."
    ]

    assert result == "/tmp/alltalk.wav"


def test_alltalk_runtime_provider_rejects_non_request():
    provider = AllTalkSpeechProvider(
        generate=lambda text: None,
    )

    with pytest.raises(
        TypeError,
        match="SpeechSynthesisRequest",
    ):
        provider.synthesize(
            "Hello."
        )


def test_alltalk_runtime_provider_rejects_invalid_generator():
    with pytest.raises(
        TypeError,
        match="generate must be callable",
    ):
        AllTalkSpeechProvider(
            generate="not-callable",
        )
