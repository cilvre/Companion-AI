"""Capture golden contract fixtures (increment 7, increment 0).

Skipped unless CAPTURE_CONTRACTS=1, so it never runs in a normal suite pass.
Running it re-baselines tests/contract_fixtures/ against the CURRENT stdlib
servers, which are the contract reference until the FastAPI port replaces
them. Invoked via scripts/capture_contract_fixtures.py.
"""

import json
import os

import pytest

from tests import contract_support as cs
from tests.contract_routes import ALL_ROUTES, fixture_name
from tests.contract_support import normalize, request


FIXTURES = (
    __import__("pathlib").Path(__file__).parent / "contract_fixtures"
)

pytestmark = pytest.mark.skipif(
    os.environ.get("CAPTURE_CONTRACTS") != "1",
    reason="set CAPTURE_CONTRACTS=1 to re-baseline contract fixtures",
)


def _content_type(raw):
    return raw.split(";")[0].strip()


def test_capture_contract_fixtures(monkeypatch, tmp_path):
    FIXTURES.mkdir(exist_ok=True)

    for stale in FIXTURES.glob("*.json"):
        stale.unlink()

    servers = {
        "chat": cs.start_chat_server(monkeypatch, tmp_path),
        "chooser": cs.start_chooser_server(tmp_path),
    }

    written = []

    try:
        for entry in ALL_ROUTES:
            server_key, method, path, payload, strictness = entry
            result = request(servers[server_key], method, path, payload)

            record = {
                "server": server_key,
                "method": method,
                "path": path,
                "payload": payload,
                "strictness": strictness,
                "response": {
                    "status": result["status"],
                    "content_type": _content_type(result["content_type"]),
                    "json": normalize(result["json"]),
                    "body_len": result["body_len"],
                },
            }

            name = fixture_name(entry)
            (FIXTURES / name).write_text(
                json.dumps(record, indent=2, sort_keys=True) + "\n",
                encoding="utf-8",
            )
            written.append(name)
    finally:
        for server in servers.values():
            cs.stop(server)

    assert len(written) == len(ALL_ROUTES)
