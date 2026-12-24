"""Token-level streaming on the provider side (item 12 increment 2b).

The provider consumes the sidecar's NDJSON stream endpoint (one
generation for the whole reply, base64 PCM-16 fragments) and wraps
accumulated fragments into playable WAVs for the existing on_chunk
contract. Falls back to the word-chunk path when the sidecar has no
stream endpoint.
"""

import base64
import io
import json
import wave

import pytest
import requests

from app.qwen_speech_provider import QwenSpeechProvider
from app.speech_provider import SpeechSynthesisRequest


ENDPOINT = "http://tts.test:9000/api/synthesize"
STREAM_ENDPOINT = "http://tts.test:9000/api/synthesize/stream"

SAMPLE_RATE = 24000


def qwen_config(**extra):
    config = {
        "runtime": {
            "model": "qwen3-tts-1.7b-base",
            "attention": "sdpa",
        },
    }
    config.update(extra)
    return config


def request(text="Hello from Rowan."):
    return SpeechSynthesisRequest(
        text=text,
        companion_id="rowan",
        voice_id="rowan-canonical",
    )


def pcm(seconds, value=1000):
    return (
        int(SAMPLE_RATE * seconds)
        * value
    ).to_bytes(
        max(2, int(SAMPLE_RATE * seconds) * 2),
        "little",
        signed=True,
    )[: int(SAMPLE_RATE * seconds) * 2]


def ndjson_response(events, status_code=200):
    class FakeStreamResponse:
        def __init__(self):
            self.status_code = status_code
            self.text = ""
            self.closed = False

        def raise_for_status(self):
            if self.status_code >= 400:
                raise requests.HTTPError(
                    f"{self.status_code} Client Error"
                )

        def iter_lines(self):
            for event in events:
                yield json.dumps(event).encode()

        def close(self):
            self.closed = True

    return FakeStreamResponse()


def wav_frames(path):
    with wave.open(str(path), "rb") as handle:
        assert handle.getframerate() == SAMPLE_RATE
        assert handle.getnchannels() == 1
        assert handle.getsampwidth() == 2
        return handle.getnframes()


def make_provider(tmp_path, *, post, **config_extra):
    return QwenSpeechProvider(
        endpoint_url=ENDPOINT,
        config=qwen_config(**config_extra),
        post=post,
        output_dir=tmp_path,
    )


def test_token_streaming_disabled_by_default(tmp_path):
    calls = []

    def post(url, *, json, timeout, stream=False):
        calls.append(url)
        return FakeBlockingResponse()

    class FakeBlockingResponse:
        status_code = 200
        text = ""
        content = (
            b"RIFF\x04\x00\x00\x00WAVE"
        )

        def raise_for_status(self):
            pass

    provider = make_provider(tmp_path, post=post)

    assert provider.token_streaming is False

    path = provider.synthesize_streaming(
        request(),
        lambda p: True,
    )

    assert path is None
    assert calls == [ENDPOINT]


def test_stream_endpoint_derived_from_endpoint_url(tmp_path):
    provider = make_provider(
        tmp_path,
        post=lambda *a, **k: None,
        token_streaming=True,
    )

    assert provider.token_streaming is True
    assert provider.stream_endpoint_url == STREAM_ENDPOINT


def test_token_stream_delivers_fragments(tmp_path):
    events = [
        {"type": "meta", "sample_rate": SAMPLE_RATE,
         "format": "pcm_s16le"},
        {"type": "audio",
         "data_b64": base64.b64encode(pcm(0.6)).decode()},
        {"type": "audio",
         "data_b64": base64.b64encode(pcm(0.6)).decode()},
        {"type": "audio",
         "data_b64": base64.b64encode(pcm(0.6)).decode()},
        {"type": "done"},
    ]

    posts = []

    def post(url, *, json, timeout, stream=False):
        posts.append((url, json, stream))
        return ndjson_response(events)

    provider = make_provider(
        tmp_path,
        post=post,
        token_streaming=True,
    )

    delivered = []

    result = provider.synthesize_streaming(
        request("One long reply that is not chunked at all."),
        lambda path: delivered.append(path) or True,
    )

    assert result is None
    assert provider.last_stream_continuous is True

    # One request, whole text, stream=True, no word chunking.
    assert len(posts) == 1
    url, payload, streamed = posts[0]
    assert url == STREAM_ENDPOINT
    assert streamed is True
    assert payload["text"] == (
        "One long reply that is not chunked at all."
    )

    # First flush at 0.5s -> 0.6s fragment flushes immediately;
    # remaining 1.2s accumulates under the 1.5s cadence and flushes
    # at stream end -> two files total.
    assert len(delivered) == 2
    assert wav_frames(delivered[0]) == int(SAMPLE_RATE * 0.6)
    assert wav_frames(delivered[1]) == int(SAMPLE_RATE * 1.2)


def test_token_stream_falls_back_on_501(tmp_path):
    calls = []

    def post(url, *, json, timeout, stream=False):
        calls.append(url)
        if url == STREAM_ENDPOINT:
            return ndjson_response([], status_code=501)
        return FakeBlockingResponse()

    class FakeBlockingResponse:
        status_code = 200
        text = ""
        content = b"RIFF\x04\x00\x00\x00WAVE"

        def raise_for_status(self):
            pass

    provider = make_provider(
        tmp_path,
        post=post,
        token_streaming=True,
    )

    result = provider.synthesize_streaming(
        request(),
        lambda p: True,
    )

    assert result is None
    assert calls == [STREAM_ENDPOINT, ENDPOINT]


def test_token_stream_falls_back_on_connection_error(tmp_path):
    calls = []

    def post(url, *, json, timeout, stream=False):
        calls.append(url)
        if url == STREAM_ENDPOINT:
            raise requests.ConnectionError("refused")
        return FakeBlockingResponse()

    class FakeBlockingResponse:
        status_code = 200
        text = ""
        content = b"RIFF\x04\x00\x00\x00WAVE"

        def raise_for_status(self):
            pass

    provider = make_provider(
        tmp_path,
        post=post,
        token_streaming=True,
    )

    result = provider.synthesize_streaming(
        request(),
        lambda p: True,
    )

    assert result is None
    assert calls == [STREAM_ENDPOINT, ENDPOINT]


def test_declined_first_fragment_returns_stitched_gapless(tmp_path):
    events = [
        {"type": "meta", "sample_rate": SAMPLE_RATE,
         "format": "pcm_s16le"},
        {"type": "audio",
         "data_b64": base64.b64encode(pcm(0.6)).decode()},
        {"type": "audio",
         "data_b64": base64.b64encode(pcm(0.6)).decode()},
        {"type": "audio",
         "data_b64": base64.b64encode(pcm(0.6)).decode()},
        {"type": "done"},
    ]

    def post(url, *, json, timeout, stream=False):
        return ndjson_response(events)

    provider = make_provider(
        tmp_path,
        post=post,
        token_streaming=True,
    )

    result = provider.synthesize_streaming(
        request(),
        lambda path: False,
    )

    assert result is not None
    assert provider.last_stream_continuous is False

    # Gapless stitch: 3 x 0.6s at 24 kHz, no 0.3s breath inserted.
    assert wav_frames(result) == int(SAMPLE_RATE * 1.8)


def test_error_event_after_delivery_is_partial(tmp_path):
    events = [
        {"type": "meta", "sample_rate": SAMPLE_RATE,
         "format": "pcm_s16le"},
        {"type": "audio",
         "data_b64": base64.b64encode(pcm(0.6)).decode()},
        {"type": "error", "detail": "gpu exploded"},
    ]

    def post(url, *, json, timeout, stream=False):
        return ndjson_response(events)

    provider = make_provider(
        tmp_path,
        post=post,
        token_streaming=True,
    )

    delivered = []

    result = provider.synthesize_streaming(
        request(),
        lambda path: delivered.append(path) or True,
    )

    # What played, played: partial delivery keeps the turn alive.
    assert result is None
    assert len(delivered) == 1


def test_error_event_before_delivery_falls_back(tmp_path):
    # Nothing playable arrived, so the word-chunk contract can still
    # serve the turn; a pre-delivery stream failure is not fatal.
    events = [
        {"type": "meta", "sample_rate": SAMPLE_RATE,
         "format": "pcm_s16le"},
        {"type": "error", "detail": "gpu exploded"},
    ]

    calls = []

    def post(url, *, json, timeout, stream=False):
        calls.append(url)
        if url == STREAM_ENDPOINT:
            return ndjson_response(events)
        return FakeBlockingResponse()

    class FakeBlockingResponse:
        status_code = 200
        text = ""
        content = b"RIFF\x04\x00\x00\x00WAVE"

        def raise_for_status(self):
            pass

    provider = make_provider(
        tmp_path,
        post=post,
        token_streaming=True,
    )

    result = provider.synthesize_streaming(
        request(),
        lambda path: True,
    )

    assert result is None
    assert calls == [STREAM_ENDPOINT, ENDPOINT]


def test_audio_before_meta_falls_back(tmp_path):
    events = [
        {"type": "audio",
         "data_b64": base64.b64encode(pcm(0.6)).decode()},
        {"type": "done"},
    ]

    calls = []

    def post(url, *, json, timeout, stream=False):
        calls.append(url)
        if url == STREAM_ENDPOINT:
            return ndjson_response(events)
        return FakeBlockingResponse()

    class FakeBlockingResponse:
        status_code = 200
        text = ""
        content = b"RIFF\x04\x00\x00\x00WAVE"

        def raise_for_status(self):
            pass

    provider = make_provider(
        tmp_path,
        post=post,
        token_streaming=True,
    )

    result = provider.synthesize_streaming(
        request(),
        lambda p: True,
    )

    assert result is None
    assert calls == [STREAM_ENDPOINT, ENDPOINT]


def test_seed_and_emotion_cross_the_stream_boundary(tmp_path):
    captured = {}

    def post(url, *, json, timeout, stream=False):
        captured.update(json)
        return ndjson_response([{"type": "done"}])

    provider = make_provider(
        tmp_path,
        post=post,
        token_streaming=True,
    )

    req = SpeechSynthesisRequest(
        text="Hello.",
        companion_id="rowan",
        voice_id="rowan-canonical",
        emotion="warm",
        speech_seed=4404,
    )

    # Stream produced nothing playable -> falls back; the fallback
    # needs a blocking response, so serve one.
    def post2(url, *, json, timeout, stream=False):
        if url == STREAM_ENDPOINT:
            captured.update(json)
            return ndjson_response([{"type": "done"}])
        return FakeBlockingResponse()

    class FakeBlockingResponse:
        status_code = 200
        text = ""
        content = b"RIFF\x04\x00\x00\x00WAVE"

        def raise_for_status(self):
            pass

    provider = make_provider(
        tmp_path,
        post=post2,
        token_streaming=True,
    )

    provider.synthesize_streaming(req, lambda p: True)

    assert captured["emotion"] == "warm"
    assert captured["runtime"]["generation"]["seed"] == 4404
