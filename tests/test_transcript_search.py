"""Transcript history search: store scan, session snippets, jump-to-message.

The chat's history search scans durable messages (full transcript,
not the shared-facts index), returns snippet windows, and deep-links
into a centered window around any hit.
"""

from datetime import datetime, timedelta, timezone

import pytest

from app import session
from app.runtime_conversation import (
    RuntimeConversationError,
    RuntimeConversationStore,
)


BASE = datetime(2026, 10, 1, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def store(tmp_path):
    db = tmp_path / "runtime.db"
    store = RuntimeConversationStore(db)

    texts = [
        ("We should plant tomatoes in the spring garden",
         "Tomatoes are a lovely choice for spring."),
        ("Tell me about the lighthouse story",
         "The lighthouse keeper wrote every night."),
        ("I love tomato sauce on pasta",
         "Homemade sauce is the best."),
    ]

    for index, (ask, reply) in enumerate(texts):
        store.save_completed_exchange(
            ask,
            reply,
            completed_at=BASE + timedelta(days=index),
        )

    return store


def test_search_finds_matching_messages_newest_first(store):
    hits = store.search_messages("tomato")

    texts = [view.text for view in hits]
    assert "I love tomato sauce on pasta" in texts
    assert "Tomatoes are a lovely choice for spring." in texts
    assert "We should plant tomatoes in the spring garden" in texts
    assert "The lighthouse keeper wrote every night." not in texts

    # Newest first: the sauce message (day 2) precedes the garden pair.
    assert texts.index("I love tomato sauce on pasta") < texts.index(
        "Tomatoes are a lovely choice for spring."
    )


def test_search_is_case_insensitive_and_escapes_wildcards(store):
    assert store.search_messages("LIGHTHOUSE")
    # % and _ must be literal, not LIKE wildcards.
    assert store.search_messages("tomato%x") == ()
    assert store.search_messages("tom_to") == ()


def test_search_rejects_blank_and_bad_limits(store):
    with pytest.raises(Exception):
        store.search_messages("   ")

    with pytest.raises(ValueError):
        store.search_messages("tomato", limit=0)

    with pytest.raises(ValueError):
        store.search_messages("tomato", limit=101)


def test_message_view_roundtrip_and_missing(store):
    hits = store.search_messages("lighthouse")
    view = store.message_view(hits[0].message_id)
    assert view is not None
    assert "lighthouse" in view.text
    assert store.message_view("no-such-id") is None


def test_session_search_returns_snippets(tmp_path, store):
    companion_session = session.CompanionSession(
        runtime_db=store._runtime_db,
    )

    results = companion_session.search_messages("lighthouse")

    assert len(results) == 2
    hit = results[0]
    assert set(hit) == {"message_id", "role", "created_at", "snippet"}
    assert "lighthouse" in hit["snippet"].lower()

    assert companion_session.search_messages("   ") == ()


def test_session_jump_to_message_centers_window(tmp_path, store):
    companion_session = session.CompanionSession(
        runtime_db=store._runtime_db,
    )

    hits = companion_session.search_messages("lighthouse story")
    assert hits
    target = hits[0]["message_id"]

    entries, has_older, has_newer = (
        companion_session.jump_to_message(target, limit=4)
    )

    ids = [entry["message_id"] for entry in entries]
    assert target in ids
    # Centered: the hit is not pinned to either edge of a full window.
    position = ids.index(target)
    assert 0 < position < len(ids) - 1
    assert has_older is True
    assert has_newer is True


def test_session_jump_to_message_unknown_id(tmp_path, store):
    companion_session = session.CompanionSession(
        runtime_db=store._runtime_db,
    )

    with pytest.raises(RuntimeConversationError):
        companion_session.jump_to_message("no-such-message")


# ---- routes ----

import http.client as _http
import json as _json
from threading import Thread
from types import SimpleNamespace as _NS

import app.web_server as web_server
from tests.chat_support import make_chat_server


class _FakeSearchSession:
    def __init__(self):
        self.search_calls = []
        self.jump_calls = []

    def search_messages(self, query, *, limit=50):
        self.search_calls.append((query, limit))
        return (
            {
                "message_id": "m-1",
                "role": "user",
                "created_at": "2026-10-01T12:00:00+00:00",
                "snippet": "...tomato...",
            },
        )

    def jump_to_message(self, message_id, *, limit=100):
        self.jump_calls.append((message_id, limit))
        if message_id == "missing":
            raise RuntimeConversationError("That message no longer exists.")
        return (
            (
                {
                    "message_id": message_id,
                    "exchange_id": "e-1",
                    "role": "user",
                    "text": "hit",
                    "turn_source": "chat",
                    "kind": "chat",
                    "created_at": "2026-10-01T12:00:00+00:00",
                },
            ),
            True,
            False,
        )


@pytest.fixture
def route_server(monkeypatch, tmp_path):
    fake = _FakeSearchSession()
    monkeypatch.setattr(web_server, "ACTIVE_SESSION", fake)
    monkeypatch.setattr(
        web_server,
        "ACTIVE_COMPANION",
        _NS(id="rowan", display_name="Rowan", data_dir=tmp_path),
    )
    server = make_chat_server()
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server, fake
    server.shutdown()
    server.server_close()
    thread.join(timeout=2)


def _get(server, path):
    conn = _http.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
    conn.request("GET", path)
    response = conn.getresponse()
    body = response.read().decode("utf-8")
    conn.close()
    return response.status, _json.loads(body)


def test_search_route_returns_results(route_server):
    server, fake = route_server
    status, payload = _get(server, "/api/transcript/search?q=tomato")
    assert status == 200
    assert payload["results"][0]["message_id"] == "m-1"
    assert fake.search_calls == [("tomato", 50)]


def test_search_route_requires_query(route_server):
    server, _ = route_server
    status, payload = _get(server, "/api/transcript/search?q=++")
    assert status == 400
    assert "q is required" in payload["error"]


def test_jump_message_route_returns_window(route_server):
    server, fake = route_server
    status, payload = _get(
        server, "/api/transcript/jump-message?message_id=m-9"
    )
    assert status == 200
    assert payload["anchor_message_id"] == "m-9"
    assert payload["has_older"] is True
    assert payload["has_newer"] is False
    assert payload["entries"][0]["message_id"] == "m-9"
    assert fake.jump_calls == [("m-9", 100)]


def test_jump_message_route_errors(route_server):
    server, _ = route_server
    status, payload = _get(server, "/api/transcript/jump-message")
    assert status == 400
    status, payload = _get(
        server, "/api/transcript/jump-message?message_id=missing"
    )
    assert status == 400
    assert "no longer exists" in payload["error"]
