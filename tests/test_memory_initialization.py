import sqlite3
from unittest.mock import patch

from app.memory import (
    get_shared_memories,
    get_ava_memories,
    init_memory,
    save_shared_memory,
    save_ava_memory,
)


def test_new_database_starts_without_companion_seed(tmp_path):
    db = str(tmp_path / "memory.db")

    with patch("app.memory.MEMORY_DB", db):
        init_memory()

    conn = sqlite3.connect(db)

    ava_count = conn.execute(
        "SELECT COUNT(*) FROM ava_memories"
    ).fetchone()[0]

    shared_count = conn.execute(
        "SELECT COUNT(*) FROM shared_memories"
    ).fetchone()[0]

    conn.close()

    assert ava_count == 0
    assert shared_count == 0


def test_reinitialization_preserves_database_authority(tmp_path):
    db = str(tmp_path / "memory.db")

    with patch("app.memory.MEMORY_DB", db):
        init_memory()

        save_ava_memory(
            "identity",
            "name",
            "Test Companion",
            status="APPROVED",
        )

        save_shared_memory(
            "event",
            "created",
            "The companion was initialized.",
            status="APPROVED",
        )

        before_ava = get_ava_memories()
        before_shared = get_shared_memories()

        init_memory()

        assert get_ava_memories() == before_ava
        assert get_shared_memories() == before_shared


def test_initialization_creates_companion_data_directory(tmp_path):
    db = (
        tmp_path
        / "companions"
        / "rowan"
        / "memory.db"
    )

    assert not db.parent.exists()

    with patch(
        "app.memory.MEMORY_DB",
        db,
    ):
        init_memory()

    assert db.is_file()
