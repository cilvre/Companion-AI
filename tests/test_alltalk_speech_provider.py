import requests
import pytest

from app.alltalk_speech_provider import (
    AllTalkSpeechProvider,
)
from app.speech_provider import (
    SpeechSynthesisRequest,
)


class FakeResponse:
    def __init__(
        self,
        *,
        status_code=200,
        text="",
        payload=None,
    ):
        self.status_code = status_code
        self.text = text
        self._payload = (
            {}
            if payload is None
            else payload
        )

    def raise_for_status(
        self,
    ):
        if self.status_code >= 400:
            raise requests.HTTPError(
                f"{self.status_code} Client Error"
            )

    def json(
        self,
    ):
        return self._payload


def test_alltalk_runtime_provider_uses_request_identity_and_saved_transport():
    captured = {}

    def fake_post(
        url,
        *,
        data,
        timeout,
    ):
        captured["url"] = url
        captured["data"] = data
        captured["timeout"] = timeout

        return FakeResponse(
            payload={
                "output_file_path": (
                    "/home/alltalk/outputs/"
                    "rowan_conversation_test.wav"
                )
            }
        )

    provider = AllTalkSpeechProvider(
        endpoint_url=(
            "http://speech.test/api/tts-generate"
        ),
        config={
            "host_output_dir": (
                "/srv/alltalk/outputs"
            ),
            "language": "en",
            "timeout_seconds": 42,
        },
        post=fake_post,
        isfile=lambda path: True,
    )

    request = SpeechSynthesisRequest(
        text="Hello from Rowan.",
        companion_id="rowan",
        voice_id="Rowan.wav",
    )

    result = provider.synthesize(
        request
    )

    assert captured["url"] == (
        "http://speech.test/api/tts-generate"
    )

    assert captured["data"] == {
        "text_input": "Hello from Rowan.",
        "text_filtering": "standard",
        "character_voice_gen": "Rowan.wav",
        "language": "en",
        "output_file_name": (
            "rowan_conversation"
        ),
    }

    assert captured["timeout"] == 42.0

    assert result == (
        "/srv/alltalk/outputs/"
        "rowan_conversation_test.wav"
    )


def test_alltalk_runtime_provider_sanitizes_companion_id():
    captured = {}

    def fake_post(
        url,
        *,
        data,
        timeout,
    ):
        captured.update(
            data
        )

        return FakeResponse(
            payload={
                "output_file_path": (
                    "/container/"
                    "mira_halden_conversation.wav"
                )
            }
        )

    provider = AllTalkSpeechProvider(
        endpoint_url=(
            "http://speech.test/api/tts-generate"
        ),
        config={
            "host_output_dir": "/tmp",
        },
        post=fake_post,
        isfile=lambda path: True,
    )

    provider.synthesize(
        SpeechSynthesisRequest(
            text="Hello.",
            companion_id="mira-halden",
            voice_id="Mira.wav",
        )
    )

    assert (
        captured["output_file_name"]
        == "mira_halden_conversation"
    )


def test_alltalk_runtime_provider_includes_error_body():
    def fake_post(
        url,
        *,
        data,
        timeout,
    ):
        return FakeResponse(
            status_code=400,
            text=(
                '{"error":"provider diagnostic"}'
            ),
        )

    provider = AllTalkSpeechProvider(
        endpoint_url=(
            "http://speech.test/api/tts-generate"
        ),
        config={
            "host_output_dir": "/tmp",
        },
        post=fake_post,
    )

    with pytest.raises(
        RuntimeError,
        match="provider diagnostic",
    ):
        provider.synthesize(
            SpeechSynthesisRequest(
                text="Hello.",
                companion_id="rowan",
                voice_id="Rowan.wav",
            )
        )


def test_alltalk_runtime_provider_rejects_missing_host_output_dir():
    with pytest.raises(
        ValueError,
        match="host_output_dir",
    ):
        AllTalkSpeechProvider(
            endpoint_url=(
                "http://speech.test/api/tts-generate"
            ),
            config={},
        )


def test_alltalk_runtime_provider_rejects_unknown_config():
    with pytest.raises(
        ValueError,
        match="Unsupported AllTalk config field",
    ):
        AllTalkSpeechProvider(
            endpoint_url=(
                "http://speech.test/api/tts-generate"
            ),
            config={
                "host_output_dir": "/tmp",
                "mystery": True,
            },
        )


def test_alltalk_runtime_provider_rejects_non_request():
    provider = AllTalkSpeechProvider(
        endpoint_url=(
            "http://speech.test/api/tts-generate"
        ),
        config={
            "host_output_dir": "/tmp",
        },
    )

    with pytest.raises(
        TypeError,
        match="SpeechSynthesisRequest",
    ):
        provider.synthesize(
            "Hello."
        )


def test_alltalk_runtime_provider_rejects_invalid_post():
    with pytest.raises(
        TypeError,
        match="post must be callable",
    ):
        AllTalkSpeechProvider(
            endpoint_url=(
                "http://speech.test/api/tts-generate"
            ),
            config={
                "host_output_dir": "/tmp",
            },
            post="not-callable",
        )
