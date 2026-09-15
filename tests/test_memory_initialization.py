import sqlite3
from unittest.mock import patch

from app.memory import (
    get_shared_memories,
    get_companion_memories,
    init_memory,
    save_shared_memory,
    save_companion_memory,
)


def test_new_database_starts_without_companion_seed(tmp_path):
    db = str(tmp_path / "memory.db")

    with patch("app.memory.MEMORY_DB", db):
        init_memory()

    conn = sqlite3.connect(db)

    ava_count = conn.execute(
        "SELECT COUNT(*) FROM companion_memories"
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

        save_companion_memory(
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

        before_ava = get_companion_memories()
        before_shared = get_shared_memories()

        init_memory()

        assert get_companion_memories() == before_ava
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


def test_legacy_database_is_migrated_to_generic_schema(tmp_path):
    db = tmp_path / "legacy-memory.db"

    conn = sqlite3.connect(db)

    conn.executescript(
        """
        CREATE TABLE memories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            category TEXT NOT NULL,
            key TEXT NOT NULL,
            value TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(category, key)
        );

        CREATE TABLE ava_memories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            category TEXT NOT NULL,
            key TEXT NOT NULL,
            value TEXT NOT NULL,
            status TEXT DEFAULT 'APPROVED',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE shared_memories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            category TEXT NOT NULL,
            key TEXT NOT NULL,
            value TEXT NOT NULL,
            status TEXT DEFAULT 'APPROVED',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        INSERT INTO memories
        (category, key, value)
        VALUES
        ('preference', 'coffee', 'black');

        INSERT INTO ava_memories
        (category, key, value, status)
        VALUES
        ('trait', 'curiosity', 'Very curious', 'APPROVED');

        INSERT INTO shared_memories
        (category, key, value, status)
        VALUES
        ('event', 'first_test', 'We tested migration.', 'APPROVED');
        """
    )

    conn.commit()
    conn.close()

    with patch(
        "app.memory.MEMORY_DB",
        db,
    ):
        init_memory()

    conn = sqlite3.connect(db)

    tables = {
        row[0]
        for row in conn.execute(
            """
            SELECT name
            FROM sqlite_master
            WHERE type = 'table'
              AND name NOT LIKE 'sqlite_%'
            """
        )
    }

    assert "memories" not in tables
    assert "ava_memories" not in tables

    assert {
        "user_memories",
        "companion_memories",
        "shared_memories",
    }.issubset(tables)

    assert conn.execute(
        """
        SELECT category, key, value
        FROM user_memories
        """
    ).fetchall() == [
        ("preference", "coffee", "black")
    ]

    assert conn.execute(
        """
        SELECT category, key, value, status
        FROM companion_memories
        """
    ).fetchall() == [
        (
            "trait",
            "curiosity",
            "Very curious",
            "APPROVED",
        )
    ]

    assert conn.execute(
        """
        SELECT category, key, value, status
        FROM shared_memories
        """
    ).fetchall() == [
        (
            "event",
            "first_test",
            "We tested migration.",
            "APPROVED",
        )
    ]

    conn.close()


def test_conflicting_legacy_and_generic_tables_halt(tmp_path):
    db = tmp_path / "conflict-memory.db"

    conn = sqlite3.connect(db)

    conn.executescript(
        """
        CREATE TABLE memories (
            id INTEGER PRIMARY KEY,
            category TEXT,
            key TEXT,
            value TEXT
        );

        CREATE TABLE user_memories (
            id INTEGER PRIMARY KEY,
            category TEXT,
            key TEXT,
            value TEXT
        );
        """
    )

    conn.commit()
    conn.close()

    with patch(
        "app.memory.MEMORY_DB",
        db,
    ):
        try:
            init_memory()
        except RuntimeError as exc:
            assert "migration conflict" in str(exc).lower()
        else:
            raise AssertionError(
                "Expected migration conflict"
            )
