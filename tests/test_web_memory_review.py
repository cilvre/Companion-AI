import json
from http.client import HTTPConnection
from threading import Thread

import pytest

import app.web_server as web_server
from tests.chat_support import make_chat_server


@pytest.fixture
def server():
    # FastAPI chat adapter; the stdlib server was deleted. Handlers read
    # app.web_server attributes at request time, so monkeypatching that
    # module still steers every response.
    instance = make_chat_server()

    try:
        yield instance
    finally:
        instance.shutdown()
        instance.server_close()


def request_json(
    server,
    method,
    path,
    payload=None,
):
    connection = HTTPConnection(
        "127.0.0.1",
        server.server_address[1],
        timeout=5,
    )

    body = None
    headers = {}

    if payload is not None:
        body = json.dumps(
            payload
        ).encode("utf-8")

        headers["Content-Type"] = (
            "application/json"
        )

    try:
        connection.request(
            method,
            path,
            body=body,
            headers=headers,
        )

        response = connection.getresponse()
        raw = response.read()

        data = (
            json.loads(
                raw.decode("utf-8")
            )
            if raw
            else None
        )

        return response.status, data

    finally:
        connection.close()


def pending_record():
    return {
        "source": "companion",
        "memory_id": 17,
        "category": "preference",
        "key": "quiet_evenings",
        "value": "Enjoys quiet evenings.",
        "created_at": (
            "2026-09-15 20:00:00"
        ),
    }


def test_get_pending_memories(
    server,
    monkeypatch,
):
    record = pending_record()

    monkeypatch.setattr(
        web_server,
        "get_pending_memory_review_records",
        lambda: [record],
    )

    status, payload = request_json(
        server,
        "GET",
        "/api/memory/pending",
    )

    assert status == 200

    assert payload == {
        "pending": [record],
        "count": 1,
    }


def test_approve_uses_server_record(
    server,
    monkeypatch,
):
    record = pending_record()
    calls = []

    responses = iter(
        [
            [record],
            [],
        ]
    )

    monkeypatch.setattr(
        web_server,
        "get_pending_memory_review_records",
        lambda: next(responses),
    )

    def approve(
        category,
        key,
        value,
        *,
        source,
        memory_id,
    ):
        calls.append(
            (
                category,
                key,
                value,
                source,
                memory_id,
            )
        )
        return True

    monkeypatch.setattr(
        web_server,
        "approve_memory",
        approve,
    )

    status, payload = request_json(
        server,
        "POST",
        "/api/memory/pending/approve",
        {
            "source": "companion",
            "memory_id": 17,
        },
    )

    assert status == 200

    assert calls == [
        (
            "preference",
            "quiet_evenings",
            "Enjoys quiet evenings.",
            "companion",
            17,
        )
    ]

    assert payload["ok"] is True
    assert payload["action"] == "approve"
    assert payload["pending_count"] == 0


def test_reject_uses_server_record(
    server,
    monkeypatch,
):
    record = pending_record()
    calls = []

    responses = iter(
        [
            [record],
            [],
        ]
    )

    monkeypatch.setattr(
        web_server,
        "get_pending_memory_review_records",
        lambda: next(responses),
    )

    def reject(
        category,
        key,
        value,
        *,
        source,
        memory_id,
    ):
        calls.append(
            (
                category,
                key,
                value,
                source,
                memory_id,
            )
        )
        return True

    monkeypatch.setattr(
        web_server,
        "reject_memory",
        reject,
    )

    status, payload = request_json(
        server,
        "POST",
        "/api/memory/pending/reject",
        {
            "source": "companion",
            "memory_id": 17,
        },
    )

    assert status == 200

    assert calls == [
        (
            "preference",
            "quiet_evenings",
            "Enjoys quiet evenings.",
            "companion",
            17,
        )
    ]

    assert payload["ok"] is True
    assert payload["action"] == "reject"
    assert payload["pending_count"] == 0


@pytest.mark.parametrize(
    "payload",
    [
        {
            "source": "invalid",
            "memory_id": 17,
        },
        {
            "source": "companion",
            "memory_id": 0,
        },
        {
            "source": "companion",
            "memory_id": True,
        },
        {
            "source": "companion",
            "memory_id": "17",
        },
    ],
)
def test_invalid_identity_is_rejected(
    server,
    payload,
):
    status, _ = request_json(
        server,
        "POST",
        "/api/memory/pending/approve",
        payload,
    )

    assert status == 400


def test_missing_pending_memory_is_404(
    server,
    monkeypatch,
):
    monkeypatch.setattr(
        web_server,
        "get_pending_memory_review_records",
        lambda: [],
    )

    status, payload = request_json(
        server,
        "POST",
        "/api/memory/pending/approve",
        {
            "source": "shared",
            "memory_id": 999,
        },
    )

    assert status == 404

    assert (
        payload["error"]
        == "Pending memory not found"
    )


def test_client_cannot_replace_memory_text(
    server,
):
    status, _ = request_json(
        server,
        "POST",
        "/api/memory/pending/approve",
        {
            "source": "companion",
            "memory_id": 17,
            "value": "Replace the memory",
        },
    )

    assert status == 400
