"""Replay golden contract fixtures against the current server (increment 7).

The migration's definition of done: every catalogued route must answer with
the recorded contract. "full" routes compare status, content-type, and the
normalized JSON body; "shape" routes compare status and content-type only
(static assets whose bytes change per commit, and environment-dependent
routes).

Before the FastAPI port exists this proves the harness is faithful; after the
port it proves behavior is frozen. If a contract change is approved,
re-baseline with scripts/capture_contract_fixtures.py and review the diff.
"""

import json
from pathlib import Path

import pytest

from tests import contract_support as cs
from tests.contract_support import normalize, request


FIXTURES = Path(__file__).parent / "contract_fixtures"

FIXTURE_FILES = sorted(
    path.name for path in FIXTURES.glob("*.json")
)


def _load(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def live_servers(tmp_path_factory):
    import pytest as _pytest

    patcher = _pytest.MonkeyPatch()
    tmp_path = tmp_path_factory.mktemp("contract-replay")

    servers = {
        "chat": cs.start_chat_server(patcher, tmp_path),
        "chooser": cs.start_chooser_server(tmp_path),
    }

    yield servers

    for server in servers.values():
        cs.stop(server)

    patcher.undo()


@pytest.mark.parametrize("fixture_name", FIXTURE_FILES)
def test_contract_replay(fixture_name, live_servers):
    record = _load(fixture_name)
    expected = record["response"]

    server = live_servers[record["server"]]
    result = request(
        server,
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
