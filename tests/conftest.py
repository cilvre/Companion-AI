import hashlib
import os
from pathlib import Path

import pytest

from app.companion import discover_companions


# Tests import many modules that resolve the active companion at
# import time. Establish one deterministically before app.config or
# app.memory is imported so pytest never depends on application
# startup settings or the legacy companion selector.
_test_companions = discover_companions()

if not _test_companions:
    raise RuntimeError(
        "The test suite requires at least one "
        "companion definition."
    )

os.environ[
    "COMPANION_ACTIVE_ID"
] = _test_companions[0].id


import app.config as config
import app.memory as memory


def _file_digest(path):
    if not path.exists():
        return None

    return hashlib.sha256(
        path.read_bytes()
    ).hexdigest()


@pytest.fixture(scope="session", autouse=True)
def protect_production_memory_database():
    production_db = Path(
        config.MEMORY_DB
    ).resolve()

    existed_before = production_db.exists()
    digest_before = _file_digest(
        production_db
    )

    yield

    existed_after = production_db.exists()
    digest_after = _file_digest(
        production_db
    )

    assert existed_after == existed_before, (
        "Test suite changed existence of production "
        f"memory database: {production_db}"
    )

    assert digest_after == digest_before, (
        "Test suite modified production memory "
        f"database: {production_db}"
    )


@pytest.fixture(autouse=True)
def isolate_memory_database(
    tmp_path,
    monkeypatch,
):
    test_db = str(
        tmp_path / "memory.db"
    )

    monkeypatch.setattr(
        config,
        "MEMORY_DB",
        test_db,
    )

    monkeypatch.setattr(
        memory,
        "MEMORY_DB",
        test_db,
    )

    memory.init_memory()
