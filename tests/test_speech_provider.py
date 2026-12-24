import pytest

from app.qwen_speech_provider import (
    QwenSpeechProvider,
)
from app.speech_provider import (
    RuntimeSpeechProviderUnavailable,
    SpeechSynthesisRequest,
    resolve_runtime_speech_provider,
)
from app.speech_provider_selection import (
    SpeechProviderSelection,
)


def qwen_selection(
    *,
    endpoint_url=(
        "http://qwen.test/api/synthesize"
    ),
):
    return SpeechProviderSelection(
        provider_id="qwen",
        endpoint_url=endpoint_url,
        config={
            "runtime": {
                "model": (
                    "qwen3-tts-0.6b-base"
                ),
                "attention": "sdpa",
            },
            "voice_design": {
                "model": (
                    "qwen3-tts-1.7b-voice-design"
                ),
            },
            "provisioning": {
                "model": (
                    "qwen3-tts-1.7b-base"
                ),
            },
        },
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


def test_qwen_provider_resolves_from_saved_selection():
    selection = qwen_selection()

    provider = (
        resolve_runtime_speech_provider(
            "qwen",
            selection,
        )
    )

    assert isinstance(
        provider,
        QwenSpeechProvider,
    )

    assert provider.provider_id == "qwen"

    assert provider.endpoint_url == (
        "http://qwen.test/api/synthesize"
    )

    assert provider.runtime_config == {
        "model": "qwen3-tts-0.6b-base",
        "attention": "sdpa",
    }


def test_qwen_factory_defaults_token_streaming_on():
    # Streaming is the preferred path and the provider negotiates it
    # automatically (fallback to word chunks on 404/405/501), so a
    # stored config without the key must NOT mean "off".
    provider = (
        resolve_runtime_speech_provider(
            "qwen",
            qwen_selection(),
        )
    )

    assert provider.token_streaming is True


def test_qwen_factory_token_streaming_false_is_respected():
    selection = qwen_selection()
    selection.config["token_streaming"] = False

    provider = (
        resolve_runtime_speech_provider(
            "qwen",
            selection,
        )
    )

    # Explicit False stays an operator override, e.g. pinning an
    # old sidecar to the chunking contract.
    assert provider.token_streaming is False


def test_qwen_factory_token_streaming_true_is_respected():
    selection = qwen_selection()
    selection.config["token_streaming"] = True

    provider = (
        resolve_runtime_speech_provider(
            "qwen",
            selection,
        )
    )

    assert provider.token_streaming is True


def test_qwen_factory_does_not_mutate_stored_config():
    selection = qwen_selection()

    resolve_runtime_speech_provider(
        "qwen",
        selection,
    )

    assert "token_streaming" not in selection.config


def test_qwen_requires_saved_endpoint():
    selection = SpeechProviderSelection(
        provider_id="qwen",
        config={
            "runtime": {
                "model": "runtime-model",
            },
        },
    )

    with pytest.raises(
        RuntimeSpeechProviderUnavailable,
        match="endpoint_url",
    ):
        resolve_runtime_speech_provider(
            "qwen",
            selection,
        )


def test_qwen_requires_runtime_configuration():
    selection = SpeechProviderSelection(
        provider_id="qwen",
        endpoint_url=(
            "http://qwen.test/api/synthesize"
        ),
        config={
            "voice_design": {
                "model": "design-model",
            },
        },
    )

    with pytest.raises(
        RuntimeSpeechProviderUnavailable,
        match="config.runtime",
    ):
        resolve_runtime_speech_provider(
            "qwen",
            selection,
        )


def test_qwen_requires_runtime_model():
    selection = SpeechProviderSelection(
        provider_id="qwen",
        endpoint_url=(
            "http://qwen.test/api/synthesize"
        ),
        config={
            "runtime": {},
        },
    )

    with pytest.raises(
        RuntimeSpeechProviderUnavailable,
        match="runtime.model",
    ):
        resolve_runtime_speech_provider(
            "qwen",
            selection,
        )


@pytest.mark.parametrize(
    "provider_id",
    [
        None,
        "",
        "   ",
    ],
)
def test_missing_companion_voice_provider_fails_closed(
    provider_id,
):
    with pytest.raises(
        RuntimeSpeechProviderUnavailable,
        match="no voice provider",
    ):
        resolve_runtime_speech_provider(
            provider_id,
            qwen_selection(),
        )


def test_missing_application_speech_provider_fails_closed():
    with pytest.raises(
        RuntimeSpeechProviderUnavailable,
        match="No application speech provider",
    ):
        resolve_runtime_speech_provider(
            "qwen",
            None,
        )


def test_companion_and_application_provider_must_match():
    selection = SpeechProviderSelection(
        provider_id="qwen",
        endpoint_url=(
            "http://speech.test"
        ),
    )

    with pytest.raises(
        RuntimeSpeechProviderUnavailable,
        match="does not match",
    ):
        resolve_runtime_speech_provider(
            "future-provider",
            selection,
        )


def test_unknown_runtime_provider_fails_closed():
    selection = SpeechProviderSelection(
        provider_id="future-provider",
        endpoint_url=(
            "http://speech.test"
        ),
    )

    with pytest.raises(
        RuntimeSpeechProviderUnavailable,
        match="Unsupported runtime speech provider",
    ):
        resolve_runtime_speech_provider(
            "future-provider",
            selection,
        )


def test_retired_alltalk_provider_fails_closed():
    """AllTalk was retired 2026-12-12; a companion or settings file
    still naming it must fail loudly, never silently fall back."""

    selection = SpeechProviderSelection(
        provider_id="alltalk",
        endpoint_url=(
            "http://speech.test/api/tts-generate"
        ),
    )

    with pytest.raises(
        RuntimeSpeechProviderUnavailable,
        match="Unsupported runtime speech provider",
    ):
        resolve_runtime_speech_provider(
            "alltalk",
            selection,
        )


def test_invalid_selection_object_fails_closed():
    with pytest.raises(
        RuntimeSpeechProviderUnavailable,
        match="configuration is invalid",
    ):
        resolve_runtime_speech_provider(
            "qwen",
            {
                "provider_id": "qwen",
            },
        )
