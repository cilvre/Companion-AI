import sqlite3

import pytest

from app.runtime_storage import (
    RUNTIME_SCHEMA_VERSION,
    RuntimeStorageError,
    init_runtime_storage,
)


def application_tables(
    db,
):
    conn = sqlite3.connect(
        db
    )

    try:
        return {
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

    finally:
        conn.close()


def test_init_creates_versioned_runtime_schema(
    tmp_path,
):
    db = (
        tmp_path
        / "companions"
        / "rowan"
        / "runtime.db"
    )

    returned = init_runtime_storage(
        db
    )

    assert returned == db
    assert db.is_file()

    assert application_tables(
        db
    ) == {
        "runtime_schema",
        "conversation_exchanges",
        "conversation_messages",
    }

    conn = sqlite3.connect(
        db
    )

    try:
        assert conn.execute(
            """
            SELECT schema_version
            FROM runtime_schema
            WHERE id = 1
            """
        ).fetchone() == (
            RUNTIME_SCHEMA_VERSION,
        )

    finally:
        conn.close()


def test_reinitialization_preserves_runtime_records(
    tmp_path,
):
    db = tmp_path / "runtime.db"

    init_runtime_storage(
        db
    )

    conn = sqlite3.connect(
        db
    )

    try:
        conn.execute(
            """
            INSERT INTO conversation_exchanges
            (
                exchange_id,
                source,
                kind,
                state
            )
            VALUES (?, ?, ?, ?)
            """,
            (
                "exchange-1",
                "text",
                "conversation",
                "complete",
            ),
        )

        conn.execute(
            """
            INSERT INTO conversation_messages
            (
                message_id,
                exchange_id,
                role,
                text,
                ordinal
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                "message-1",
                "exchange-1",
                "user",
                "Hello",
                0,
            ),
        )

        conn.commit()

    finally:
        conn.close()

    init_runtime_storage(
        db
    )

    conn = sqlite3.connect(
        db
    )

    try:
        assert conn.execute(
            """
            SELECT
                message_id,
                exchange_id,
                role,
                text,
                ordinal
            FROM conversation_messages
            """
        ).fetchall() == [
            (
                "message-1",
                "exchange-1",
                "user",
                "Hello",
                0,
            )
        ]

    finally:
        conn.close()


def test_unversioned_nonempty_database_fails_closed(
    tmp_path,
):
    db = tmp_path / "runtime.db"

    conn = sqlite3.connect(
        db
    )

    try:
        conn.execute(
            """
            CREATE TABLE unexpected_state (
                id INTEGER PRIMARY KEY
            )
            """
        )

        conn.commit()

    finally:
        conn.close()

    with pytest.raises(
        RuntimeStorageError,
        match="unversioned",
    ):
        init_runtime_storage(
            db
        )


def test_newer_runtime_schema_fails_closed(
    tmp_path,
):
    db = tmp_path / "runtime.db"

    init_runtime_storage(
        db
    )

    conn = sqlite3.connect(
        db
    )

    try:
        conn.execute(
            """
            UPDATE runtime_schema
            SET schema_version = ?
            WHERE id = 1
            """,
            (
                RUNTIME_SCHEMA_VERSION
                + 1,
            ),
        )

        conn.commit()

    finally:
        conn.close()

    with pytest.raises(
        RuntimeStorageError,
        match="newer than supported",
    ):
        init_runtime_storage(
            db
        )


def test_declared_v1_missing_table_fails_closed(
    tmp_path,
):
    db = tmp_path / "runtime.db"

    init_runtime_storage(
        db
    )

    conn = sqlite3.connect(
        db
    )

    try:
        conn.execute(
            """
            DROP TABLE conversation_messages
            """
        )

        conn.commit()

    finally:
        conn.close()

    with pytest.raises(
        RuntimeStorageError,
        match="missing required tables",
    ):
        init_runtime_storage(
            db
        )


def test_message_foreign_key_rejects_unknown_exchange(
    tmp_path,
):
    db = tmp_path / "runtime.db"

    init_runtime_storage(
        db
    )

    conn = sqlite3.connect(
        db
    )

    try:
        conn.execute(
            "PRAGMA foreign_keys = ON"
        )

        with pytest.raises(
            sqlite3.IntegrityError,
        ):
            conn.execute(
                """
                INSERT INTO conversation_messages
                (
                    message_id,
                    exchange_id,
                    role,
                    text,
                    ordinal
                )
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    "message-1",
                    "missing-exchange",
                    "user",
                    "Hello",
                    0,
                ),
            )

    finally:
        conn.close()


def test_exchange_completion_time_is_explicit_and_nullable(
    tmp_path,
):
    db = tmp_path / "runtime.db"

    init_runtime_storage(
        db
    )

    conn = sqlite3.connect(
        db
    )

    try:
        columns = {
            row[1]: row
            for row in conn.execute(
                """
                PRAGMA table_info(
                    conversation_exchanges
                )
                """
            ).fetchall()
        }

        assert "completed_at" in columns

        conn.execute(
            """
            INSERT INTO conversation_exchanges
            (
                exchange_id,
                source,
                kind,
                state
            )
            VALUES (?, ?, ?, ?)
            """,
            (
                "exchange-open",
                "text",
                "conversation",
                "in_progress",
            ),
        )

        assert conn.execute(
            """
            SELECT completed_at
            FROM conversation_exchanges
            WHERE exchange_id = ?
            """,
            (
                "exchange-open",
            ),
        ).fetchone() == (
            None,
        )

        conn.execute(
            """
            UPDATE conversation_exchanges
            SET
                state = ?,
                completed_at = CURRENT_TIMESTAMP,
                updated_at = CURRENT_TIMESTAMP
            WHERE exchange_id = ?
            """,
            (
                "complete",
                "exchange-open",
            ),
        )

        completed_at = conn.execute(
            """
            SELECT completed_at
            FROM conversation_exchanges
            WHERE exchange_id = ?
            """,
            (
                "exchange-open",
            ),
        ).fetchone()[0]

        assert isinstance(
            completed_at,
            str,
        )

        assert completed_at

    finally:
        conn.close()


def test_declared_v1_missing_column_fails_closed(
    tmp_path,
):
    db = tmp_path / "runtime.db"

    conn = sqlite3.connect(
        db
    )

    try:
        conn.executescript(
            """
            CREATE TABLE runtime_schema (
                id INTEGER PRIMARY KEY,
                schema_version INTEGER NOT NULL
            );

            INSERT INTO runtime_schema
                (id, schema_version)
            VALUES
                (1, 1);

            CREATE TABLE conversation_exchanges (
                sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                exchange_id TEXT NOT NULL,
                source TEXT NOT NULL,
                kind TEXT NOT NULL,
                state TEXT NOT NULL,
                created_at TIMESTAMP NOT NULL,
                updated_at TIMESTAMP NOT NULL
            );

            CREATE TABLE conversation_messages (
                sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                message_id TEXT NOT NULL,
                exchange_id TEXT NOT NULL,
                role TEXT NOT NULL,
                text TEXT NOT NULL,
                ordinal INTEGER NOT NULL,
                created_at TIMESTAMP NOT NULL
            );
            """
        )

        conn.commit()

    finally:
        conn.close()

    with pytest.raises(
        RuntimeStorageError,
        match="missing columns: completed_at",
    ):
        init_runtime_storage(
            db
        )


def test_declared_v1_unexpected_table_fails_closed(
    tmp_path,
):
    db = tmp_path / "runtime.db"

    init_runtime_storage(
        db
    )

    conn = sqlite3.connect(
        db
    )

    try:
        conn.execute(
            """
            CREATE TABLE stray_runtime_state (
                id INTEGER PRIMARY KEY
            )
            """
        )

        conn.commit()

    finally:
        conn.close()

    with pytest.raises(
        RuntimeStorageError,
        match="unexpected application tables",
    ):
        init_runtime_storage(
            db
        )
