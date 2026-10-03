import requests
import pytest

from app.qwen_speech_provider import (
    QwenSpeechProvider,
)
from app.speech_provider import (
    SpeechSynthesisRequest,
)


VALID_WAV = (
    b"RIFF"
    b"\x04\x00\x00\x00"
    b"WAVE"
)


class FakeResponse:
    def __init__(
        self,
        *,
        status_code=200,
        text="",
        content=VALID_WAV,
    ):
        self.status_code = status_code
        self.text = text
        self.content = content

    def raise_for_status(
        self,
    ):
        if self.status_code >= 400:
            raise requests.HTTPError(
                f"{self.status_code} Client Error"
            )


def qwen_config():
    return {
        "runtime": {
            "model": (
                "qwen3-tts-0.6b-base"
            ),
            "attention": "sdpa",
            "language": "English",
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
            "seed": 4404,
        },
    }


def test_qwen_runtime_provider_posts_only_runtime_synthesis_state(
    tmp_path,
):
    captured = {}

    def fake_post(
        url,
        *,
        json,
        timeout,
    ):
        captured["url"] = url
        captured["json"] = json
        captured["timeout"] = timeout

        return FakeResponse()

    provider = QwenSpeechProvider(
        endpoint_url=(
            "http://qwen.test/api/synthesize"
        ),
        config=qwen_config(),
        post=fake_post,
        output_dir=tmp_path,
    )

    result = provider.synthesize(
        SpeechSynthesisRequest(
            text="Hello from Mira.",
            companion_id="mira-halden",
            voice_id="mira-canonical",
        )
    )

    assert captured["url"] == (
        "http://qwen.test/api/synthesize"
    )

    assert captured["json"] == {
        "text": "Hello from Mira.",
        "companion_id": "mira-halden",
        "voice_id": "mira-canonical",
        "runtime": {
            "model": (
                "qwen3-tts-0.6b-base"
            ),
            "attention": "sdpa",
            "language": "English",
        },
    }

    assert (
        "voice_design"
        not in captured["json"]
    )

    assert (
        "provisioning"
        not in captured["json"]
    )

    assert captured["timeout"] == 180.0

    assert result.startswith(
        str(
            tmp_path
            / "mira_halden_conversation_"
        )
    )

    assert result.endswith(
        ".wav"
    )

    assert (
        tmp_path
        .joinpath(
            result.split("/")[-1]
        )
        .read_bytes()
        == VALID_WAV
    )


def test_qwen_runtime_provider_copies_runtime_config(
    tmp_path,
):
    config = qwen_config()

    provider = QwenSpeechProvider(
        endpoint_url=(
            "http://qwen.test/api/synthesize"
        ),
        config=config,
        post=lambda *args, **kwargs: (
            FakeResponse()
        ),
        output_dir=tmp_path,
    )

    config["runtime"][
        "model"
    ] = "mutated"

    assert (
        provider.runtime_config[
            "model"
        ]
        == "qwen3-tts-0.6b-base"
    )


def test_qwen_runtime_provider_requires_runtime_section():
    with pytest.raises(
        ValueError,
        match="config.runtime",
    ):
        QwenSpeechProvider(
            endpoint_url=(
                "http://qwen.test/api/synthesize"
            ),
            config={
                "voice_design": {
                    "model": "design-only",
                },
            },
        )


def test_qwen_runtime_provider_requires_runtime_model():
    with pytest.raises(
        ValueError,
        match="runtime.model",
    ):
        QwenSpeechProvider(
            endpoint_url=(
                "http://qwen.test/api/synthesize"
            ),
            config={
                "runtime": {},
            },
        )


def test_qwen_runtime_provider_rejects_invalid_audio(
    tmp_path,
):
    provider = QwenSpeechProvider(
        endpoint_url=(
            "http://qwen.test/api/synthesize"
        ),
        config=qwen_config(),
        post=lambda *args, **kwargs: (
            FakeResponse(
                content=b'{"status":"ok"}'
            )
        ),
        output_dir=tmp_path,
    )

    with pytest.raises(
        RuntimeError,
        match="WAV audio",
    ):
        provider.synthesize(
            SpeechSynthesisRequest(
                text="Hello.",
                companion_id="mira",
                voice_id="mira-canonical",
            )
        )


def test_qwen_runtime_provider_includes_error_body():
    provider = QwenSpeechProvider(
        endpoint_url=(
            "http://qwen.test/api/synthesize"
        ),
        config=qwen_config(),
        post=lambda *args, **kwargs: (
            FakeResponse(
                status_code=503,
                text=(
                    "runtime model unavailable"
                ),
            )
        ),
    )

    with pytest.raises(
        RuntimeError,
        match="runtime model unavailable",
    ):
        provider.synthesize(
            SpeechSynthesisRequest(
                text="Hello.",
                companion_id="mira",
                voice_id="mira-canonical",
            )
        )


def test_qwen_runtime_provider_rejects_non_request():
    provider = QwenSpeechProvider(
        endpoint_url=(
            "http://qwen.test/api/synthesize"
        ),
        config=qwen_config(),
    )

    with pytest.raises(
        TypeError,
        match="SpeechSynthesisRequest",
    ):
        provider.synthesize(
            "Hello."
        )


def test_qwen_runtime_provider_rejects_invalid_post():
    with pytest.raises(
        TypeError,
        match="post must be callable",
    ):
        QwenSpeechProvider(
            endpoint_url=(
                "http://qwen.test/api/synthesize"
            ),
            config=qwen_config(),
            post="not-callable",
        )


def test_qwen_non_runtime_configuration_is_not_validated_by_runtime_adapter(
    tmp_path,
):
    provider = QwenSpeechProvider(
        endpoint_url=(
            "http://qwen.test/api/synthesize"
        ),
        config={
            "runtime": {
                "model": "runtime-model",
            },
            "voice_design": "owned elsewhere",
            "provisioning": [
                "owned",
                "elsewhere",
            ],
        },
        post=lambda *args, **kwargs: (
            FakeResponse()
        ),
        output_dir=tmp_path,
    )

    assert provider.runtime_config == {
        "model": "runtime-model",
    }
