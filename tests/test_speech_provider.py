import pytest

from app.alltalk_speech_provider import (
    AllTalkSpeechProvider,
)
from app.speech_provider import (
    RuntimeSpeechProviderUnavailable,
    SpeechSynthesisRequest,
    resolve_runtime_speech_provider,
)


def test_synthesis_request_keeps_runtime_identity():
    request = SpeechSynthesisRequest(
        text="Hello.",
        companion_id="rowan",
        voice_id="rowan-canonical",
    )

    assert request.text == "Hello."
    assert request.companion_id == "rowan"
    assert request.voice_id == "rowan-canonical"


@pytest.mark.parametrize(
    "field_name,value",
    [
        (
            "text",
            "",
        ),
        (
            "companion_id",
            "   ",
        ),
        (
            "voice_id",
            "",
        ),
    ],
)
def test_synthesis_request_rejects_blank_required_fields(
    field_name,
    value,
):
    values = {
        "text": "Hello.",
        "companion_id": "rowan",
        "voice_id": "rowan-canonical",
    }

    values[field_name] = value

    with pytest.raises(
        ValueError,
        match=field_name,
    ):
        SpeechSynthesisRequest(
            **values
        )


def test_alltalk_provider_resolves_through_runtime_boundary():
    provider = (
        resolve_runtime_speech_provider(
            "alltalk"
        )
    )

    assert isinstance(
        provider,
        AllTalkSpeechProvider,
    )

    assert provider.provider_id == "alltalk"


@pytest.mark.parametrize(
    "provider_id",
    [
        None,
        "",
        "   ",
    ],
)
def test_missing_runtime_provider_fails_closed(
    provider_id,
):
    with pytest.raises(
        RuntimeSpeechProviderUnavailable,
        match="no runtime speech provider",
    ):
        resolve_runtime_speech_provider(
            provider_id
        )


def test_unknown_runtime_provider_fails_closed():
    with pytest.raises(
        RuntimeSpeechProviderUnavailable,
        match="Unsupported runtime speech provider",
    ):
        resolve_runtime_speech_provider(
            "future-provider"
        )
