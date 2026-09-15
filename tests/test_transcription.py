from types import SimpleNamespace

import app.transcription as transcription


class FakeWhisper:
    def __init__(self):
        self.calls = []

    def transcribe(
        self,
        audio_file,
        *,
        language,
    ):
        self.calls.append(
            (
                audio_file,
                language,
            )
        )

        return (
            [
                SimpleNamespace(
                    text=" Hello "
                ),
                SimpleNamespace(
                    text=""
                ),
                SimpleNamespace(
                    text="there. "
                ),
            ],
            object(),
        )


def test_transcribe_audio_joins_nonempty_segments(
    monkeypatch,
):
    fake = FakeWhisper()

    monkeypatch.setattr(
        transcription,
        "_whisper",
        fake,
    )

    text = transcription.transcribe_audio(
        "/tmp/example.wav"
    )

    assert text == "Hello there."

    assert fake.calls == [
        (
            "/tmp/example.wav",
            "en",
        )
    ]


def test_whisper_is_loaded_lazily_once(
    monkeypatch,
):
    created = []

    class FakeWhisperModel(FakeWhisper):
        def __init__(
            self,
            model_name,
            *,
            device,
            compute_type,
        ):
            super().__init__()

            created.append(
                (
                    model_name,
                    device,
                    compute_type,
                )
            )

    monkeypatch.setattr(
        transcription,
        "_whisper",
        None,
    )

    monkeypatch.setattr(
        transcription,
        "WhisperModel",
        FakeWhisperModel,
    )

    first = transcription._get_whisper()
    second = transcription._get_whisper()

    assert first is second

    assert created == [
        (
            transcription.WHISPER_MODEL,
            "cpu",
            "int8",
        )
    ]


def test_transcribe_audio_returns_empty_for_silent_result(
    monkeypatch,
):
    class SilentWhisper:
        def transcribe(
            self,
            audio_file,
            *,
            language,
        ):
            return (
                [
                    SimpleNamespace(
                        text="  "
                    ),
                    SimpleNamespace(
                        text=""
                    ),
                ],
                object(),
            )

    monkeypatch.setattr(
        transcription,
        "_whisper",
        SilentWhisper(),
    )

    assert (
        transcription.transcribe_audio(
            "/tmp/silence.wav"
        )
        == ""
    )
