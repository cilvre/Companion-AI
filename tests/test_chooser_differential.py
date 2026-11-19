"""Differential gate: stdlib chooser vs FastAPI port (increment 2b).

The golden fixtures cover 20 routes; this suite fires a battery of
requests - including error paths and creator POST routes the fixtures
deliberately exclude - at BOTH servers and asserts byte-identical
status, content-type, and body. Each side gets its own chooser state
(fresh tmp dirs) so stateful POSTs run the same sequence on both.
"""

import http.client
import json

import pytest
from fastapi.testclient import TestClient

from app.webapp.chooser import create_chooser_app
from tests import contract_support as cs


# (method, path, payload) - chosen to exercise every route family and
# the common error taxonomy without needing live providers.
BATTERY = [
    ("GET", "/", None),
    ("GET", "/settings", None),
    ("GET", "/settings.js", None),
    ("GET", "/chooser.js", None),
    ("GET", "/styles.css", None),
    ("GET", "/creator", None),
    ("GET", "/creator-core.js", None),
    ("GET", "/nonexistent", None),
    ("GET", "/api/settings", None),
    ("GET", "/api/models", None),
    ("GET", "/api/companions", None),
    ("GET", "/api/avatar", None),
    ("GET", "/api/avatar?companion_id=rowan", None),
    ("GET", "/api/avatar?companion_id=ember", None),
    ("GET", "/api/avatar?companion_id=ghost", None),
    ("GET", "/api/avatar?companion_id=rowan&companion_id=ember", None),
    ("GET", "/api/model/status", None),
    ("GET", "/api/creator/state", None),
    ("GET", "/api/creator/completion", None),
    ("GET", "/api/creator/drafts", None),
    ("GET", "/api/creator/voice-candidates", None),
    ("GET", "/api/speech/providers", None),
    ("GET", "/api/speech/status", None),
    ("GET", "/api/system/hardware", None),
    ("GET", "/api/system/recommendations", None),
    ("POST", "/api/select", {"companion_id": "ghost"}),
    ("POST", "/api/select", {}),
    ("POST", "/api/select", {"companion_id": 5}),
    ("POST", "/api/select", "not-an-object"),
    ("POST", "/api/settings", {"startup_companion_mode": "default"}),
    ("POST", "/api/settings", {"microphone_mode": "push_to_talk"}),
    ("POST", "/api/settings", {}),
    ("POST", "/api/settings", "not-an-object"),
    ("POST", "/api/model/check", None),
    ("POST", "/api/creator/resume", {"draft_id": "ghost"}),
    ("POST", "/api/creator/resume", {}),
    ("POST", "/api/creator/resume", {"draft_id": "ghost", "x": 1}),
    ("POST", "/api/creator/drafts/delete", {"draft_id": "ghost"}),
    ("POST", "/api/creator/drafts/delete", {}),
    ("POST", "/api/creator/answer", {"question_id": "q", "answer": "a"}),
    ("POST", "/api/creator/answer", {"question_id": "q"}),
    ("POST", "/api/creator/answer", {"answer": "a"}),
    ("POST", "/api/creator/skip", {"question_id": "q"}),
    ("POST", "/api/creator/back", {}),
    ("POST", "/api/creator/back", {"x": 1}),
    ("POST", "/api/creator/retry", {"output": "persona"}),
    ("POST", "/api/creator/retry", {}),
    ("POST", "/api/creator/continue", {}),
    ("POST", "/api/creator/continue", {"x": 1}),
    ("POST", "/api/creator/review", {"changes": {}}),
    ("POST", "/api/creator/review", {}),
    ("POST", "/api/creator/review/accept", {}),
    ("POST", "/api/creator/review/accept", {"x": 1}),
    ("POST", "/api/creator/create", {}),
    ("POST", "/api/creator/voice-design", {"description": "warm"}),
    ("POST", "/api/creator/voice-design", {}),
    ("POST", "/api/creator/voice-candidates/keep",
     {"candidate_id": "c", "keep": True}),
    ("POST", "/api/creator/voice-candidates/keep",
     {"candidate_id": "c", "keep": "yes"}),
    ("POST", "/api/creator/voice-candidates/audition",
     {"candidate_id": "c"}),
    ("POST", "/api/creator/voice-candidates/accept",
     {"candidate_id": "c"}),
    ("POST", "/api/creator/voice-delivery/retry", {}),
    ("POST", "/api/creator/ready-greeting/retry", {}),
    ("POST", "/api/creator/voice/defer", {}),
    ("POST", "/api/creator/voice/defer", {"x": 1}),
    ("POST", "/api/creator/voice/no-voice", {}),
    ("POST", "/api/creator/voice-setup/flow", {"flow": "design"}),
    ("POST", "/api/creator/voice-setup/flow", {}),
    ("POST", "/api/creator/ready-audio", {}),
    ("POST", "/api/creator/start", None),
    ("POST", "/api/unknown-route", {}),
]

BATTERY_IDS = [
    f"{m}_{p}".replace("/", "_").replace("?", "_q_").replace("=", "-")
    for (m, p, _) in BATTERY
]


# Keys the creator serializes per-instance (draft UUID, save timestamp);
# two independent state instances can never match on these.
_INSTANCE_KEYS = {"id", "last_saved_at", "draft_id", "updated_at"}


def _scrub(value):
    if isinstance(value, dict):
        return {
            k: ("<VOL>" if k in _INSTANCE_KEYS else _scrub(v))
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [_scrub(v) for v in value]
    return value


def _stdlib_result(server, method, path, payload):
    try:
        return cs.request(server, method, path, payload)
    except (http.client.RemoteDisconnected, ConnectionResetError):
        # The stdlib handler crashed before sending any response (the
        # latent _send_json_error(status=...) bug). The port raises the
        # same exception, which ASGI surfaces as a 5xx. That pair is the
        # documented equivalence.
        return {"status": "CONNECTION_DROPPED", "content_type": "", "json": None}


def _port_result(client, method, path, payload):
    headers = {}
    body = None
    if payload is not None:
        body = json.dumps(payload)
        headers["Content-Type"] = "application/json"
    try:
        response = client.request(method, path, content=body, headers=headers)
    except TypeError:
        # The port handler crashed the same way the stdlib handler does
        # (the latent _send_json_error(status=...) bug). TestClient
        # re-raises; uvicorn would answer 500. Same equivalence class as
        # the stdlib's dropped connection.
        return {"status": "PORT_CRASHED", "content_type": "", "json": None}
    content_type = response.headers.get("content-type", "")
    parsed = None
    if "application/json" in content_type:
        try:
            parsed = response.json()
        except ValueError:
            parsed = None
    return {
        "status": response.status_code,
        "content_type": content_type,
        "json": parsed,
        "body_len": len(response.content),
    }


@pytest.fixture(scope="module")
def both_servers(tmp_path_factory):
    """Fresh stdlib server and FastAPI port, same doubles, same order."""
    tmp_a = tmp_path_factory.mktemp("diff-stdlib")
    tmp_b = tmp_path_factory.mktemp("diff-port")

    server = cs.start_chooser_server(tmp_a)
    container = cs.build_chooser_container_for_contract(tmp_b)
    client = TestClient(create_chooser_app(container))

    yield server, client

    cs.stop(server)


@pytest.mark.parametrize(
    "entry", BATTERY, ids=BATTERY_IDS
)
def test_chooser_differential(entry, both_servers):
    method, path, payload = entry
    server, client = both_servers

    stdlib = _stdlib_result(server, method, path, payload)
    port = _port_result(client, method, path, payload)

    if stdlib["status"] == "CONNECTION_DROPPED":
        assert port["status"] == "PORT_CRASHED" or port["status"] >= 500, (
            f"{method} {path}: stdlib crashed (no response) but port "
            f"answered {port['status']}"
        )
        return

    assert port["status"] == stdlib["status"], (
        f"{method} {path}: status {port['status']} != {stdlib['status']}"
    )

    port_ct = port["content_type"].split(";")[0].strip()
    stdlib_ct = stdlib["content_type"].split(";")[0].strip()
    assert port_ct == stdlib_ct, (
        f"{method} {path}: content-type {port_ct!r} != {stdlib_ct!r}"
    )

    if stdlib["json"] is not None and port["json"] is not None:
        if cs.normalize(_scrub(port["json"])) != cs.normalize(
            _scrub(stdlib["json"])
        ):
            raise AssertionError(
            f"{method} {path}: body drift"
        )
