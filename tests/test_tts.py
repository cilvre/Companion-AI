import requests

import app.tts as tts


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
        self._payload = payload or {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(
                f"{self.status_code} Client Error"
            )

    def json(self):
        return self._payload


def test_generate_voice_sanitizes_companion_id_for_alltalk(
    monkeypatch,
):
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
                    "mira_halden_conversation_test.wav"
                )
            }
        )

    monkeypatch.setattr(
        tts,
        "COMPANION_ID",
        "mira-halden",
    )
    monkeypatch.setattr(
        tts,
        "VOICE",
        "female_01.wav",
    )
    monkeypatch.setattr(
        tts.requests,
        "post",
        fake_post,
    )
    monkeypatch.setattr(
        tts.os.path,
        "isfile",
        lambda path: True,
    )

    output = tts.generate_voice(
        "Hello from Mira."
    )

    assert (
        captured["data"][
            "output_file_name"
        ]
        == "mira_halden_conversation"
    )
    assert (
        captured["data"][
            "character_voice_gen"
        ]
        == "female_01.wav"
    )
    assert output.endswith(
        "mira_halden_conversation_test.wav"
    )


def test_generate_voice_includes_alltalk_error_body(
    monkeypatch,
):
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

    monkeypatch.setattr(
        tts.requests,
        "post",
        fake_post,
    )

    try:
        tts.generate_voice(
            "Hello."
        )
    except RuntimeError as exc:
        message = str(exc)
    else:
        raise AssertionError(
            "Expected RuntimeError"
        )

    assert (
        "provider diagnostic"
        in message
    )
