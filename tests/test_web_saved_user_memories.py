"""Saved-facts browse surface for user memories (cleanup queue UI).

The queue half (PENDING user rows in /api/memory/pending) shipped with
the auto-save model; these cover the browse half: listing the full
active set with ids and deleting one row by id.
"""

import json
from http.client import HTTPConnection

import pytest

import app.web_server as web_server
from app.memory import (
    save_user_memory,
    list_user_memories,
    delete_user_memory_by_id,
    get_user_memories,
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


def test_list_user_memories_returns_ids_and_status():
    save_user_memory("preference", "favorite_food", "pizza")
    save_user_memory("fact", "home_city", "Portland")

    rows = list_user_memories()

    assert len(rows) == 2
    by_key = {row["key"]: row for row in rows}
    assert by_key["favorite_food"]["category"] == "preference"
    assert by_key["favorite_food"]["value"] == "pizza"
    # Auto-saved rows enter the queue as PENDING.
    assert by_key["favorite_food"]["status"] == "PENDING"
    assert by_key["favorite_food"]["memory_id"] > 0
    assert by_key["favorite_food"]["created_at"]


def test_list_user_memories_includes_approved_and_pending():
    save_user_memory("preference", "a", "1")
    save_user_memory("preference", "b", "2")

    rows = list_user_memories()
    pending_row = next(r for r in rows if r["key"] == "a")
    from app.memory import approve_memory

    approve_memory(
        "preference",
        "a",
        "1",
        source="user",
        memory_id=pending_row["memory_id"],
    )

    rows = list_user_memories()
    statuses = {row["key"]: row["status"] for row in rows}
    assert statuses == {"a": "APPROVED", "b": "PENDING"}


def test_delete_user_memory_by_id_removes_only_that_row():
    save_user_memory("preference", "keep", "yes")
    save_user_memory("preference", "drop", "gone")

    rows = list_user_memories()
    drop = next(r for r in rows if r["key"] == "drop")

    assert delete_user_memory_by_id(drop["memory_id"]) is True
    assert delete_user_memory_by_id(drop["memory_id"]) is False

    remaining = list_user_memories()
    assert [row["key"] for row in remaining] == ["keep"]
    assert ("preference", "keep", "yes") in get_user_memories()


def test_delete_user_memory_by_id_unknown_is_false():
    assert delete_user_memory_by_id(999999) is False


# ---- routes ----


def test_get_user_memories_route(server, monkeypatch):
    record = {
        "memory_id": 5,
        "category": "preference",
        "key": "favorite_food",
        "value": "pizza",
        "status": "APPROVED",
        "created_at": "2026-12-11 10:00:00",
    }

    monkeypatch.setattr(
        web_server,
        "list_user_memories",
        lambda: [record],
    )

    status, payload = request_json(server, "GET", "/api/memory/user")

    assert status == 200
    assert payload == {"memories": [record], "count": 1}


def test_delete_user_memory_route(server, monkeypatch):
    calls = []

    monkeypatch.setattr(
        web_server,
        "delete_user_memory_by_id",
        lambda memory_id: calls.append(memory_id) or True,
    )
    monkeypatch.setattr(
        web_server,
        "list_user_memories",
        lambda: [],
    )

    status, payload = request_json(
        server,
        "POST",
        "/api/memory/user/delete",
        {"memory_id": 7},
    )

    assert status == 200
    assert payload == {"ok": True, "count": 0}
    assert calls == [7]


def test_delete_user_memory_route_validation(server):
    bad_bodies = [
        {},
        {"memory_id": 0},
        {"memory_id": -3},
        {"memory_id": "7"},
        {"memory_id": True},
        {"memory_id": 7, "extra": 1},
    ]

    for body in bad_bodies:
        status, payload = request_json(
            server,
            "POST",
            "/api/memory/user/delete",
            body,
        )
        assert status == 400, body


def test_delete_user_memory_route_missing(server, monkeypatch):
    monkeypatch.setattr(
        web_server,
        "delete_user_memory_by_id",
        lambda memory_id: False,
    )

    status, payload = request_json(
        server,
        "POST",
        "/api/memory/user/delete",
        {"memory_id": 12345},
    )

    assert status == 404
