import hashlib
import os
import shutil
from pathlib import Path

import pytest

# Point the suite at the synthetic fixture companion BEFORE any app
# module is imported, so a fresh clone runs the whole suite without a
# real companion definition on disk. The fixture lives in
# tests/fixtures/ava and carries no relationship history.
_FIXTURE_DEFINITIONS_DIR = (
    Path(__file__).resolve().parent / "fixtures"
)

os.environ.setdefault(
    "COMPANION_DEFINITIONS_DIR",
    str(_FIXTURE_DEFINITIONS_DIR),
)

from app.companion import discover_companions
from app.paths import (
    companion_definitions_dir,
    companion_data_home,
    creator_drafts_dir,
)


# Tests import many modules that resolve the active companion at
# import time. Select the synthetic fixture companion by identity
# rather than relying on companion discovery order.
_test_companions = discover_companions()

_test_companion = next(
    (
        companion
        for companion in _test_companions
        if companion.id == "ava"
    ),
    None,
)

if _test_companion is None:
    raise RuntimeError(
        "The test suite requires the synthetic "
        "'ava' fixture companion under tests/fixtures/ava."
    )

os.environ[
    "COMPANION_ACTIVE_ID"
] = _test_companion.id


_PRODUCTION_COMPANION_DEFINITIONS_DIR = (
    companion_definitions_dir().resolve()
)

_PRODUCTION_CREATOR_DRAFTS_DIR = (
    creator_drafts_dir().resolve()
)


import app.config as config
import app.memory as memory


def _file_digest(path):
    if not path.exists():
        return None

    return hashlib.sha256(
        path.read_bytes()
    ).hexdigest()


def _tree_digest(root):
    root = Path(root)

    if not root.exists():
        return None

    digest = hashlib.sha256()

    for path in sorted(
        root.rglob("*"),
        key=lambda item: item.as_posix(),
    ):
        relative = (
            path.relative_to(root)
            .as_posix()
        )

        if path.is_symlink():
            digest.update(
                (
                    "symlink\0"
                    + relative
                    + "\0"
                    + os.readlink(path)
                    + "\n"
                ).encode("utf-8")
            )
            continue

        if path.is_dir():
            digest.update(
                (
                    "directory\0"
                    + relative
                    + "\n"
                ).encode("utf-8")
            )
            continue

        if path.is_file():
            digest.update(
                (
                    "file\0"
                    + relative
                    + "\0"
                ).encode("utf-8")
            )
            digest.update(
                path.read_bytes()
            )
            digest.update(b"\n")
            continue

        digest.update(
            (
                "other\0"
                + relative
                + "\n"
            ).encode("utf-8")
        )

    return digest.hexdigest()


@pytest.fixture(scope="session", autouse=True)
def protect_production_companion_storage():
    protected = {
        "companion definitions": (
            _PRODUCTION_COMPANION_DEFINITIONS_DIR
        ),
        "creator drafts": (
            _PRODUCTION_CREATOR_DRAFTS_DIR
        ),
    }

    before = {
        label: _tree_digest(root)
        for label, root
        in protected.items()
    }

    yield

    after = {
        label: _tree_digest(root)
        for label, root
        in protected.items()
    }

    assert after == before, (
        "Test suite modified production companion "
        "storage. Before/after digests differ: "
        f"{before!r} != {after!r}"
    )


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
def isolate_companion_storage(
    tmp_path,
    monkeypatch,
):
    definitions_dir = (
        tmp_path
        / "companion-definitions"
    )

    data_home = (
        tmp_path
        / "companion-data"
    )

    monkeypatch.setenv(
        "COMPANION_DEFINITIONS_DIR",
        str(definitions_dir),
    )

    monkeypatch.setenv(
        "COMPANION_DATA_HOME",
        str(data_home),
    )

    # Some application entry points discover the active
    # companion from the default definitions root. Keep
    # those tests hermetic by copying the suite's explicit
    # baseline companion into this test's temporary root.
    source_profile = _test_companion

    definitions_dir.mkdir(
        parents=True,
        exist_ok=True,
    )

    shutil.copytree(
        source_profile.definition_dir,
        definitions_dir
        / source_profile.id,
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
