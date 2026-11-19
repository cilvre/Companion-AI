"""Milestone 7 increment 2: SSE event stream endpoint.

Events are signals only; these tests prove the stream opens, frames
correctly, and delivers a published event to a connected subscriber.
"""

import json
import threading
from http.client import HTTPConnection

import pytest

import app.web_server as web_server
from app import events as event_hub
from tests.chat_support import make_chat_server


@pytest.fixture
def server():
    instance = make_chat_server()
    try:
        yield instance
    finally:
        instance.shutdown()
        instance.server_close()


def read_until(stream, marker, limit=4096):
    """Read raw bytes from a stream response until a marker appears."""
    buf = b""
    while marker not in buf and len(buf) < limit:
        chunk = stream.read(1)
        if not chunk:
            break
        buf += chunk
    return buf.decode("utf-8", "replace")


def test_sse_stream_opens_and_delivers_event(server):
    connection = HTTPConnection(
        "127.0.0.1",
        server.server_address[1],
        timeout=10,
    )
    connection.request("GET", "/api/events", headers={"Accept": "text/event-stream"})
    response = connection.getresponse()
    try:
        assert response.status == 200
        assert response.headers["content-type"].startswith("text/event-stream")

        body = read_until(response, b"event: hello")
        assert "event: hello" in body

        # Publish from a worker thread, exactly like the TTS/photo paths.
        publisher = threading.Thread(
            target=lambda: event_hub.publish("media_attached"),
            daemon=True,
        )
        # Small delay so the subscriber loop is registered and waiting.
        import time
        time.sleep(0.2)
        publisher.start()

        body = read_until(response, b"event: media_attached")
        assert "event: media_attached" in body
    finally:
        connection.close()


def test_hub_publish_without_subscribers_is_noop():
    # Must never raise when nothing is listening (background threads
    # publish unconditionally).
    event_hub.publish("media_attached")
    event_hub.publish("turn_complete")
