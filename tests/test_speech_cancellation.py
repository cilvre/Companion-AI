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

    def speak(self, text, *, presentation=None, emotion=None, on_artifact):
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
        attached.append,
    )

    generation = web_server._current_speech_generation()
    web_server._speak_background_worker(
        "current reply",
        generation=generation,
    )
    assert recorder.calls == ["current reply"]
    assert attached == ["artifact-1"]


def test_artifact_dropped_when_turn_supersedes_midflight(monkeypatch):
    attached = []
    monkeypatch.setattr(
        web_server,
        "_retain_speech_artifact",
        attached.append,
    )

    class SlowOutput:
        def speak(self, text, *, presentation=None, emotion=None, on_artifact):
            # A newer turn arrives while synthesis is still running.
            web_server.cancel_speech()
            on_artifact("artifact-late")

    monkeypatch.setattr(web_server, "AUDIO_OUTPUT", SlowOutput())

    generation = web_server._current_speech_generation()
    web_server._speak_background_worker(
        "superseded reply",
        generation=generation,
    )
    assert attached == []


def test_cancel_route_bumps_generation(server):
    before = web_server._current_speech_generation()
    status, payload = post_json(server, "/api/speech/cancel")
    assert status == 200
    assert payload["ok"] is True
    assert payload["generation"] == before + 1
