"""Replay the golden chat fixtures against the FastAPI port (increment 7).

Same fixtures, same deterministic doubles, and the same assertions as
tests/test_contract_replay.py - only the transport differs (TestClient
instead of a socket). Passing here and there is the increment's proof
that the port is behavior-frozen.
"""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.webapp.chat import create_chat_app
from tests import contract_support as cs
from tests.contract_support import normalize


FIXTURES = Path(__file__).parent / "contract_fixtures"

CHAT_FIXTURE_FILES = sorted(
    path.name
    for path in FIXTURES.glob("chat_*.json")
)


@pytest.fixture(scope="module")
def chat_client(tmp_path_factory):
    patcher = pytest.MonkeyPatch()
    tmp_path = tmp_path_factory.mktemp("contract-replay-fastapi")
    cs.patch_chat_doubles(patcher, tmp_path)

    client = TestClient(create_chat_app())

    yield client

    patcher.undo()


def _result(client, method, path, payload):
    headers = {}
    body = None
    if payload is not None:
        body = json.dumps(payload)
        headers["Content-Type"] = "application/json"

    response = client.request(method, path, content=body, headers=headers)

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


@pytest.mark.parametrize("fixture_name", CHAT_FIXTURE_FILES)
def test_contract_replay_fastapi(fixture_name, chat_client):
    record = json.loads((FIXTURES / fixture_name).read_text(encoding="utf-8"))
    expected = record["response"]

    result = _result(
        chat_client,
        record["method"],
        record["path"],
        record["payload"],
    )

    assert result["status"] == expected["status"], (
        f"{fixture_name}: status "
        f"{result['status']} != {expected['status']}"
    )

    actual_ct = result["content_type"].split(";")[0].strip()
    assert actual_ct == expected["content_type"], (
        f"{fixture_name}: content-type "
        f"{actual_ct!r} != {expected['content_type']!r}"
    )

    if record["strictness"] == "full":
        assert normalize(result["json"]) == expected["json"], (
            f"{fixture_name}: body drift"
        )
