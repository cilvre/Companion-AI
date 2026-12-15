"""Browse-all saved memories across the three stores (settings dialog).

The dialog originally read user_memories only, so every approved
companion/shared record was invisible there. These cover the UNION
list layer and the source-scoped delete, plus the two routes.
"""

import json
from http.client import HTTPConnection

import pytest

import app.web_server as web_server
from app.memory import (
    save_user_memory,
    save_companion_memory,
    save_shared_memory,
    list_all_memories,
    delete_memory_by_id,
)
from tests.chat_support import make_chat_server


@pytest.fixture
def server():
    instance = make_chat_server()

    try:
        yield instance
    finally:
        instance.shutdown()
        instance.server_close()


def request_json(server, method, path, payload=None):
    connection = HTTPConnection(
        "127.0.0.1",
        server.server_address[1],
        timeout=5,
    )

    body = None
    headers = {}

    if payload is not None:
        body = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"

    try:
        connection.request(method, path, body=body, headers=headers)
        response = connection.getresponse()
        raw = response.read()
        data = json.loads(raw.decode("utf-8")) if raw else None
        return response.status, data
    finally:
        connection.close()


# ---- model layer ----


def test_list_all_memories_spans_three_stores():
    save_user_memory("preference", "favorite_food", "pizza")
    save_companion_memory("trait", "likes_rain", "yes")
    save_shared_memory("event", "reunion", "warm reunion")

    rows = list_all_memories()

    by_key = {row["key"]: row for row in rows}
    assert set(by_key) >= {"favorite_food", "likes_rain", "reunion"}
    assert by_key["favorite_food"]["source"] == "user"
    assert by_key["likes_rain"]["source"] == "companion"
    assert by_key["reunion"]["source"] == "shared"

    for row in rows:
        assert row["memory_id"] > 0
        assert row["created_at"]
        assert row["status"] in ("APPROVED", "PENDING")


def test_delete_memory_by_id_is_source_scoped():
    save_user_memory("preference", "collide", "user row")
    save_companion_memory("trait", "collide", "companion row")

    rows = list_all_memories()
    user_row = next(
        r for r in rows
        if r["key"] == "collide" and r["source"] == "user"
    )

    assert delete_memory_by_id("user", user_row["memory_id"]) is True
    # same id in a different store must survive
    assert delete_memory_by_id("user", user_row["memory_id"]) is False

    remaining = list_all_memories()
    survivors = [r for r in remaining if r["key"] == "collide"]
    assert [r["source"] for r in survivors] == ["companion"]


def test_delete_memory_by_id_rejects_unknown_source():
    save_user_memory("preference", "keep", "yes")
    row = list_all_memories()[0]

    assert delete_memory_by_id("bogus", row["memory_id"]) is False
    assert delete_memory_by_id("user", 999999) is False


# ---- routes ----


def test_get_all_memories_route(server, monkeypatch):
    record = {
        "source": "companion",
        "memory_id": 7,
        "category": "trait",
        "key": "likes_rain",
        "value": "yes",
        "status": "APPROVED",
        "created_at": "2026-12-15 10:00:00",
    }

    monkeypatch.setattr(
        web_server,
        "list_all_memories",
        lambda: [record],
    )

    status, payload = request_json(server, "GET", "/api/memory/all")

    assert status == 200
    assert payload == {"memories": [record], "count": 1}


def test_delete_route_validates_source(server, monkeypatch):
    status, payload = request_json(
        server,
        "POST",
        "/api/memory/delete",
        {"source": "bogus", "memory_id": 1},
    )
    assert status == 400 or (payload and "source" in payload.get("error", ""))

    status, payload = request_json(
        server,
        "POST",
        "/api/memory/delete",
        {"source": "user", "memory_id": -3},
    )
    assert payload and "memory_id" in payload.get("error", "")


def test_delete_route_deletes_and_counts(server, monkeypatch):
    calls = []

    monkeypatch.setattr(
        web_server,
        "delete_memory_by_id",
        lambda source, memory_id: calls.append((source, memory_id)) or True,
    )
    monkeypatch.setattr(
        web_server,
        "list_all_memories",
        lambda: [],
    )

    status, payload = request_json(
        server,
        "POST",
        "/api/memory/delete",
        {"source": "shared", "memory_id": 42},
    )

    assert status == 200
    assert payload == {"ok": True, "count": 0}
    assert calls == [("shared", 42)]


def test_delete_route_missing_is_404(server, monkeypatch):
    monkeypatch.setattr(
        web_server,
        "delete_memory_by_id",
        lambda source, memory_id: False,
    )

    status, payload = request_json(
        server,
        "POST",
        "/api/memory/delete",
        {"source": "companion", "memory_id": 99},
    )

    assert status == 404
