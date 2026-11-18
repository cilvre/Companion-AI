"""Replay the golden chooser fixtures against the FastAPI port (inc 7-2).

Same fixtures, same doubles, same assertions as the stdlib replay suite -
only the transport differs. The port dispatches through the stdlib
handler code itself, so this proves the shim preserves the wire contract.
"""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.webapp.chooser import create_chooser_app
from tests import contract_support as cs
from tests.contract_support import normalize


FIXTURES = Path(__file__).parent / "contract_fixtures"

CHOOSER_FIXTURE_FILES = sorted(
    path.name
    for path in FIXTURES.glob("chooser_*.json")
)


@pytest.fixture(scope="module")
def chooser_client(tmp_path_factory):
    tmp_path = tmp_path_factory.mktemp("contract-replay-fastapi-chooser")
    container = cs.build_chooser_container_for_contract(tmp_path)
    return TestClient(create_chooser_app(container))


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


@pytest.mark.parametrize("fixture_name", CHOOSER_FIXTURE_FILES)
def test_contract_replay_fastapi_chooser(fixture_name, chooser_client):
    record = json.loads((FIXTURES / fixture_name).read_text(encoding="utf-8"))
    expected = record["response"]

    result = _result(
        chooser_client,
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
