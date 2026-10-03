import pytest

from app.alltalk_speech_provider import (
    AllTalkSpeechProvider,
)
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


def alltalk_selection(
    *,
    endpoint_url=(
        "http://speech.test/api/tts-generate"
    ),
):
    return SpeechProviderSelection(
        provider_id="alltalk",
        endpoint_url=endpoint_url,
        config={
            "host_output_dir": (
                "/srv/alltalk/outputs"
            ),
        },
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


def test_alltalk_provider_resolves_from_saved_selection():
    selection = alltalk_selection()

    provider = (
        resolve_runtime_speech_provider(
            "alltalk",
            selection,
        )
    )

    assert isinstance(
        provider,
        AllTalkSpeechProvider,
    )

    assert provider.provider_id == "alltalk"

    assert provider.endpoint_url == (
        "http://speech.test/api/tts-generate"
    )

    assert provider.host_output_dir == (
        "/srv/alltalk/outputs"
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
            alltalk_selection(),
        )


def test_missing_application_speech_provider_fails_closed():
    with pytest.raises(
        RuntimeSpeechProviderUnavailable,
        match="No application speech provider",
    ):
        resolve_runtime_speech_provider(
            "alltalk",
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
            "alltalk",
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


def test_alltalk_requires_saved_endpoint():
    selection = SpeechProviderSelection(
        provider_id="alltalk",
        config={
            "host_output_dir": (
                "/srv/alltalk/outputs"
            ),
        },
    )

    with pytest.raises(
        RuntimeSpeechProviderUnavailable,
        match="endpoint_url",
    ):
        resolve_runtime_speech_provider(
            "alltalk",
            selection,
        )


def test_alltalk_requires_saved_host_output_directory():
    selection = SpeechProviderSelection(
        provider_id="alltalk",
        endpoint_url=(
            "http://speech.test/api/tts-generate"
        ),
    )

    with pytest.raises(
        RuntimeSpeechProviderUnavailable,
        match="host_output_dir",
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
            "alltalk",
            {
                "provider_id": "alltalk",
            },
        )
