"""Milestone 7 increment 1: speech generation token + cancel route.

The token lets a newer user turn discard queued or in-flight synthesis
from an obsolete turn before it links to the transcript (server-side
barge-in groundwork).
"""

import json
from http.client import HTTPConnection

import pytest

import app.web_server as web_server
from tests.chat_support import make_chat_server


@pytest.fixture
def server():
    instance = make_chat_server()
    try:
        yield instance
    finally:
        instance.shutdown()
        instance.server_close()


def post_json(server, path):
    connection = HTTPConnection(
        "127.0.0.1",
        server.server_address[1],
        timeout=5,
    )
    try:
        connection.request(
            "POST",
            path,
            body=b"{}",
            headers={"Content-Type": "application/json"},
        )
        response = connection.getresponse()
        body = response.read()
        return response.status, json.loads(body or b"{}")
    finally:
        connection.close()


class RecordingOutput:
    def __init__(self):
        self.calls = []

    def speak(self, text, *, presentation=None, emotion=None, on_chunk=None, on_artifact):
        self.calls.append(text)
        on_artifact("artifact-1")


def test_generation_token_monotonic():
    first = web_server.cancel_speech()
    second = web_server.cancel_speech()
    assert second > first
    assert web_server._current_speech_generation() == second


def test_stale_worker_skips_speak(monkeypatch):
    recorder = RecordingOutput()
    monkeypatch.setattr(web_server, "AUDIO_OUTPUT", recorder)

    stale = web_server._current_speech_generation()
    web_server.cancel_speech()  # newer turn arrives

    web_server._speak_background_worker(
        "obsolete reply",
        generation=stale,
    )
    assert recorder.calls == []


def test_current_worker_retains(monkeypatch):
    recorder = RecordingOutput()
    monkeypatch.setattr(web_server, "AUDIO_OUTPUT", recorder)
    attached = []
    monkeypatch.setattr(
        web_server,
        "_retain_speech_artifact",
lambda artifact_id, message_id=None: attached.append(
            (artifact_id, message_id),
        ),
    )

    generation = web_server._current_speech_generation()
    web_server._speak_background_worker(
        "current reply",
        generation=generation,
    )
    assert recorder.calls == ["current reply"]
    assert attached == [("artifact-1", None)]


def test_superseded_synthesis_links_artifact_but_signals_discard(monkeypatch):
    """A newer turn arriving mid-synthesis must NOT orphan the WAV.

    The reply text is already in the transcript, so the audio belongs
    to that message and stays playable from the transcript (live-test
    finding C5: the file existed but no message linked it). The
    speech_discarded event still fires so the voice call leaves the
    speaking state - auto-play is suppressed separately by the chunk
    publisher's generation check.
    """
    attached = []
    published = []
    monkeypatch.setattr(
        web_server,
        "_retain_speech_artifact",
lambda artifact_id, message_id=None: attached.append(
            (artifact_id, message_id),
        ),
    )
    monkeypatch.setattr(
        web_server.event_hub,
        "publish",
        lambda name, data=None: published.append(name),
    )

    class SlowOutput:
        def speak(self, text, *, presentation=None, emotion=None, on_chunk=None, on_artifact):
            # A newer turn arrives while synthesis is still running.
            web_server.cancel_speech()
            on_artifact("artifact-late")

    monkeypatch.setattr(web_server, "AUDIO_OUTPUT", SlowOutput())

    generation = web_server._current_speech_generation()
    web_server._speak_background_worker(
        "superseded reply",
        generation=generation,
    )
    assert attached == [("artifact-late", None)]
    assert "speech_discarded" in published


def test_cancel_route_bumps_generation(server):
    before = web_server._current_speech_generation()
    status, payload = post_json(server, "/api/speech/cancel")
    assert status == 200
    assert payload["ok"] is True
    assert payload["generation"] == before + 1


def test_browser_chunk_publisher_streams_current_generation(tmp_path):
    """Browser-playback refactor: a live turn's chunk is base64-published
    over SSE and the callback claims ownership (True) so the provider
    never falls back to stitched server-side playback."""
    import base64

    from app import events as event_hub

    wav = tmp_path / "chunk.wav"
    wav.write_bytes(b"RIFFfake-wav-bytes")

    published = []
    monkey = event_hub.publish
    event_hub.publish = lambda name, data=None: published.append((name, data))
    try:
        generation = web_server._current_speech_generation()
        publish_chunk = web_server.make_browser_chunk_publisher(generation)
        assert publish_chunk(str(wav)) is True
    finally:
        event_hub.publish = monkey

    assert len(published) == 1
    name, payload = published[0]
    assert name == "speech_chunk"
    body = json.loads(payload)
    assert body["seq"] == 1
    assert body["generation"] == generation
    assert base64.b64decode(body["audio_b64"]) == b"RIFFfake-wav-bytes"


def test_browser_chunk_publisher_drops_stale_generation(tmp_path):
    """A superseded turn claims its chunks (no fallback playback) but
    publishes nothing to the browser."""
    from app import events as event_hub

    wav = tmp_path / "chunk.wav"
    wav.write_bytes(b"RIFFstale")

    stale = web_server._current_speech_generation()
    web_server.cancel_speech()  # newer turn arrives

    published = []
    monkey = event_hub.publish
    event_hub.publish = lambda name, data=None: published.append((name, data))
    try:
        publish_chunk = web_server.make_browser_chunk_publisher(stale)
        assert publish_chunk(str(wav)) is True
    finally:
        event_hub.publish = monkey

    assert published == []




def test_worker_binds_artifact_to_its_own_message(monkeypatch):
    """Live-test finding: an interrupted reply's audio was dropped or
    attached to the *following* message — attach-at-end races a newer
    turn landing mid-synthesis, and re-attach replaces the link. The
    worker must bind the artifact to the message id captured at
    synthesis start, even when the generation went stale."""
    attached = []
    monkeypatch.setattr(
        web_server,
        "_retain_speech_artifact",
        lambda artifact_id, message_id=None: attached.append(
            (artifact_id, message_id),
        ),
    )

    class SlowOutput:
        def speak(self, text, *, presentation=None, emotion=None, on_chunk=None, on_artifact):
            web_server.cancel_speech()  # newer turn arrives mid-synthesis
            on_artifact("artifact-mine")

    monkeypatch.setattr(web_server, "AUDIO_OUTPUT", SlowOutput())

    generation = web_server._current_speech_generation()
    web_server._speak_background_worker(
        "interrupted reply",
        generation=generation,
        message_id="msg-46",
    )
    assert attached == [("artifact-mine", "msg-46")]
