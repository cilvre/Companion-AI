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


def test_fast_speech_defaults_off_and_uses_large_bound(tmp_path):
    provider = QwenSpeechProvider(
        "http://127.0.0.1:9000/api/synthesize",
        config=qwen_config(),
        output_dir=tmp_path,
    )

    assert provider.fast_speech is False
    assert provider._chunk_word_bound() == 450


def test_fast_speech_on_uses_sentence_bound(tmp_path):
    provider = QwenSpeechProvider(
        "http://127.0.0.1:9000/api/synthesize",
        config=qwen_config(),
        output_dir=tmp_path,
        fast_speech=True,
    )

    assert provider._chunk_word_bound() == 60


def test_fast_speech_rejects_non_boolean(tmp_path):
    with pytest.raises(TypeError):
        QwenSpeechProvider(
            "http://127.0.0.1:9000/api/synthesize",
            config=qwen_config(),
            output_dir=tmp_path,
            fast_speech="yes",
        )


def test_fast_speech_streaming_posts_one_request_per_cluster(tmp_path):
    posts = []

    def fake_post(url, *, json, timeout):
        posts.append(json["text"])
        return FakeResponse()

    provider = QwenSpeechProvider(
        "http://127.0.0.1:9000/api/synthesize",
        config=qwen_config(),
        output_dir=tmp_path,
        post=fake_post,
        fast_speech=True,
    )

    text = " ".join(
        f"Sentence number {i} carries a handful of words on purpose."
        for i in range(12)
    )

    request = SpeechSynthesisRequest(
        text=text,
        companion_id="ava",
        voice_id="voice-1",
    )

    seen = []
    provider.synthesize_streaming(request, lambda path: seen.append(path) or True)

    # 12 sentences x ~9 words = ~108 words: several 60-word clusters,
    # one POST each, one delivered file per cluster.
    assert len(posts) >= 2
    assert len(seen) == len(posts)
    assert "".join(posts).replace(" ", "").startswith(text.replace(" ", "")[:40])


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

    assert captured["timeout"] == 300.0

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


def _pcm_wav(seconds=0.1, rate=24000):
    import io
    import wave

    buffer = io.BytesIO()
    writer = wave.open(buffer, "wb")
    writer.setnchannels(1)
    writer.setsampwidth(2)
    writer.setframerate(rate)
    writer.writeframes(b"\x00\x00" * int(rate * seconds))
    writer.close()
    return buffer.getvalue()


def test_split_speech_chunks_clusters_whole_sentences():
    from app.qwen_speech_provider import _split_speech_chunks

    text = (
        "One small sentence here. "
        "Another short one follows this. "
        "A third sentence keeps going with several more words in it. "
        "And a fourth to push past the cluster bound easily."
    )

    chunks = _split_speech_chunks(text, max_words=20)

    assert len(chunks) > 1
    assert chunks[0].startswith("One small sentence")
    assert all(len(chunk.split()) <= 20 for chunk in chunks)
    assert " ".join(chunks) == text


def test_split_speech_chunks_splits_boundary_free_run_at_words():
    from app.qwen_speech_provider import _split_speech_chunks

    long_sentence = " ".join(["word"] * 40)

    chunks = _split_speech_chunks(long_sentence, max_words=20)

    assert [len(chunk.split()) for chunk in chunks] == [20, 20]
    assert " ".join(chunks) == long_sentence


def test_concat_wav_chunks_stitches_pcm_with_gap():
    from app.qwen_speech_provider import _concat_wav_chunks

    first = _pcm_wav(seconds=0.2)
    second = _pcm_wav(seconds=0.3)

    merged = _concat_wav_chunks([first, second])

    import io
    import wave

    buffer = wave.open(io.BytesIO(merged), "rb")
    # 0.2s + 0.3s of audio plus one 0.3s breath at the seam.
    assert buffer.getnframes() == 24000 * 0.5 + 24000 * 0.3


def test_concat_wav_chunks_gap_can_be_disabled():
    from app.qwen_speech_provider import _concat_wav_chunks

    first = _pcm_wav(seconds=0.2)
    second = _pcm_wav(seconds=0.3)

    merged = _concat_wav_chunks([first, second], gap_seconds=0)

    import io
    import wave

    buffer = wave.open(io.BytesIO(merged), "rb")
    assert buffer.getnframes() == 24000 * 0.5


def test_concat_wav_chunks_single_chunk_gets_no_gap():
    from app.qwen_speech_provider import _concat_wav_chunks

    merged = _concat_wav_chunks([_pcm_wav(seconds=0.2)])

    import io
    import wave

    buffer = wave.open(io.BytesIO(merged), "rb")
    assert buffer.getnframes() == 24000 * 0.2


def test_qwen_runtime_provider_synthesizes_long_text_in_chunks(
    tmp_path,
    monkeypatch,
):
    captured = []

    def fake_post(url, *, json, timeout):
        captured.append(json)
        return FakeResponse(content=_pcm_wav())

    # The production bound lets a full reply fit one request; force a
    # small bound so this test exercises the multi-chunk stitch path.
    from app import qwen_speech_provider

    monkeypatch.setattr(qwen_speech_provider, "_MAX_CHUNK_WORDS", 20)

    provider = QwenSpeechProvider(
        endpoint_url="http://qwen.test/api/synthesize",
        config=qwen_config(),
        post=fake_post,
        output_dir=tmp_path,
    )

    sentence = (
        "One small sentence here that carries a fair number of "
        "words so the cluster bound is reached after only a few "
        "of them pile up together. "
    )
    text = sentence * 12

    path = provider.synthesize(
        SpeechSynthesisRequest(
            text=text,
            companion_id="companion",
            voice_id="voice",
        )
    )

    assert len(captured) > 1
    assert all(
        len(payload["text"].split()) <= 60
        for payload in captured
    )

    import io
    import wave

    with open(path, "rb") as handle:
        merged = handle.read()
    buffer = wave.open(io.BytesIO(merged), "rb")
    gap_frames = 24000 * 0.3
    assert buffer.getnframes() == (
        24000 * 0.1 * len(captured)
        + gap_frames * (len(captured) - 1)
    )


def test_split_speech_chunks_falls_back_to_clauses():
    from app.qwen_speech_provider import _split_speech_chunks

    long_sentence = (
        "There is a specific weight to it that tells you it was "
        "built by someone who actually cared about the joinery, "
        "not just the finish, and the drawers still slide like they "
        "were oiled last week."
    )

    chunks = _split_speech_chunks(long_sentence, max_words=20)

    assert len(chunks) > 1
    assert all(len(chunk.split()) <= 20 for chunk in chunks)


def _streaming_provider(tmp_path, captured, monkeypatch, bound=20):
    """Provider with a small chunk bound so streaming uses >1 chunk."""
    from app import qwen_speech_provider

    monkeypatch.setattr(
        qwen_speech_provider, "_MAX_CHUNK_WORDS", bound
    )

    def fake_post(url, *, json, timeout):
        captured.append(json)
        return FakeResponse(content=_pcm_wav())

    return QwenSpeechProvider(
        endpoint_url="http://qwen.test/api/synthesize",
        config=qwen_config(),
        post=fake_post,
        output_dir=tmp_path,
    )


_STREAM_TEXT = (
    "One small sentence here that carries a fair number of "
    "words so the cluster bound is reached after only a few "
    "of them pile up together. "
) * 4


def test_synthesize_streaming_hands_each_chunk_to_callback_early(
    tmp_path,
    monkeypatch,
):
    captured = []
    provider = _streaming_provider(tmp_path, captured, monkeypatch)

    seen = []

    def on_chunk(path):
        # Each chunk file must exist on disk when offered.
        import os

        assert os.path.exists(path)
        seen.append(path)
        return True

    result = provider.synthesize_streaming(
        SpeechSynthesisRequest(
            text=_STREAM_TEXT,
            companion_id="companion",
            voice_id="voice",
        ),
        on_chunk,
    )

    # Everything streamed: nothing left for the caller to play.
    assert result is None
    assert len(captured) > 1
    assert len(seen) == len(captured)
    assert len(set(seen)) == len(seen)


def test_synthesize_streaming_falls_back_when_callback_declines(
    tmp_path,
    monkeypatch,
):
    captured = []
    provider = _streaming_provider(tmp_path, captured, monkeypatch)

    result = provider.synthesize_streaming(
        SpeechSynthesisRequest(
            text=_STREAM_TEXT,
            companion_id="companion",
            voice_id="voice",
        ),
        lambda path: False,
    )

    # Callback never took ownership: blocking contract returns one
    # stitched WAV covering the whole reply.
    assert result is not None

    import io
    import wave

    with open(result, "rb") as handle:
        merged = handle.read()
    buffer = wave.open(io.BytesIO(merged), "rb")
    gap_frames = 24000 * 0.3
    assert buffer.getnframes() == (
        24000 * 0.1 * len(captured)
        + gap_frames * (len(captured) - 1)
    )


def test_synthesize_streaming_partial_failure_keeps_played_audio(
    tmp_path,
    monkeypatch,
):
    captured = []
    provider = _streaming_provider(tmp_path, captured, monkeypatch)

    calls = {"n": 0}

    def failing_post(url, *, json, timeout):
        calls["n"] += 1
        if calls["n"] == 3:
            return FakeResponse(status_code=500, text="boom")
        return FakeResponse(content=_pcm_wav())

    provider._post = failing_post

    seen = []

    result = provider.synthesize_streaming(
        SpeechSynthesisRequest(
            text=_STREAM_TEXT,
            companion_id="companion",
            voice_id="voice",
        ),
        lambda path: seen.append(path) or True,
    )

    # Chunk 3 failed after chunks 1-2 were accepted: partial
    # delivery is kept, no exception, nothing further to play.
    assert result is None
    assert len(seen) == 2


def test_synthesize_streaming_error_before_any_chunk_propagates(
    tmp_path,
    monkeypatch,
):
    captured = []
    provider = _streaming_provider(tmp_path, captured, monkeypatch)

    def failing_post(url, *, json, timeout):
        return FakeResponse(status_code=500, text="boom")

    provider._post = failing_post

    with pytest.raises(RuntimeError):
        provider.synthesize_streaming(
            SpeechSynthesisRequest(
                text=_STREAM_TEXT,
                companion_id="companion",
                voice_id="voice",
            ),
            lambda path: True,
        )


def test_synthesize_streaming_rejects_non_callable(
    tmp_path,
    monkeypatch,
):
    captured = []
    provider = _streaming_provider(tmp_path, captured, monkeypatch)

    with pytest.raises(TypeError):
        provider.synthesize_streaming(
            SpeechSynthesisRequest(
                text=_STREAM_TEXT,
                companion_id="companion",
                voice_id="voice",
            ),
            "not-callable",
        )
