import sqlite3

import pytest

from app.runtime_storage import (
    RUNTIME_SCHEMA_VERSION,
    RuntimeStorageError,
    init_runtime_storage,
    link_message_image,
    list_exchange_message_images,
    list_message_images,
)


def seed_message(
    db,
    exchange_id="exchange-1",
    message_id="message-1",
    ordinal=0,
):
    """Insert one exchange plus one message via raw SQL."""

    conn = sqlite3.connect(
        db
    )

    try:
        conn.execute(
            """
            INSERT OR IGNORE INTO conversation_exchanges
            (
                exchange_id,
                source,
                kind,
                state
            )
            VALUES (?, ?, ?, ?)
            """,
            (
                exchange_id,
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
                message_id,
                exchange_id,
                "user",
                "Hello",
                ordinal,
            ),
        )

        conn.commit()

    finally:
        conn.close()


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
        "conversation_message_images",
        "conversation_message_speech",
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


def create_v1_database(
    db,
):
    """Build a valid declared-v1 database by hand."""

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
                exchange_id TEXT NOT NULL UNIQUE,
                source TEXT NOT NULL,
                kind TEXT NOT NULL,
                state TEXT NOT NULL,
                created_at TIMESTAMP NOT NULL
                    DEFAULT CURRENT_TIMESTAMP,
                completed_at TIMESTAMP,
                updated_at TIMESTAMP NOT NULL
                    DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE conversation_messages (
                sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                message_id TEXT NOT NULL UNIQUE,
                exchange_id TEXT NOT NULL,
                role TEXT NOT NULL,
                text TEXT NOT NULL,
                ordinal INTEGER NOT NULL,
                created_at TIMESTAMP NOT NULL
                    DEFAULT CURRENT_TIMESTAMP,
                UNIQUE (
                    exchange_id,
                    ordinal
                ),
                FOREIGN KEY (
                    exchange_id
                )
                REFERENCES conversation_exchanges (
                    exchange_id
                )
                ON DELETE CASCADE
            );

            INSERT INTO conversation_exchanges
            (
                exchange_id,
                source,
                kind,
                state
            )
            VALUES
            (
                'exchange-1',
                'text',
                'conversation',
                'complete'
            );

            INSERT INTO conversation_messages
            (
                message_id,
                exchange_id,
                role,
                text,
                ordinal
            )
            VALUES
            (
                'message-1',
                'exchange-1',
                'user',
                'Hello',
                0
            );
            """
        )

        conn.commit()

    finally:
        conn.close()


def test_v1_database_migrates_to_current_schema_additively(
    tmp_path,
):
    db = tmp_path / "runtime.db"

    create_v1_database(
        db
    )

    init_runtime_storage(
        db
    )

    assert application_tables(
        db
    ) == {
        "runtime_schema",
        "conversation_exchanges",
        "conversation_messages",
        "conversation_message_images",
        "conversation_message_speech",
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

        assert conn.execute(
            """
            SELECT message_id, text
            FROM conversation_messages
            """
        ).fetchall() == [
            (
                "message-1",
                "Hello",
            )
        ]

    finally:
        conn.close()


def test_v2_reinitialization_is_idempotent(
    tmp_path,
):
    db = tmp_path / "runtime.db"

    init_runtime_storage(
        db
    )

    init_runtime_storage(
        db
    )

    conn = sqlite3.connect(
        db
    )

    try:
        assert conn.execute(
            """
            SELECT COUNT(*)
            FROM runtime_schema
            """
        ).fetchone() == (1,)

    finally:
        conn.close()


def test_declared_v2_missing_link_table_fails_closed(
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
            DROP TABLE conversation_message_images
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


def test_link_table_foreign_key_rejects_unknown_message(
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
                INSERT INTO conversation_message_images
                (
                    message_id,
                    artifact_id
                )
                VALUES (?, ?)
                """,
                (
                    "missing-message",
                    "artifact-1",
                ),
            )

    finally:
        conn.close()


def test_link_rows_cascade_with_their_messages(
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

        conn.execute(
            """
            INSERT INTO conversation_message_images
            (
                message_id,
                artifact_id
            )
            VALUES (?, ?)
            """,
            (
                "message-1",
                "artifact-1",
            ),
        )

        conn.commit()

        conn.execute(
            """
            DELETE FROM conversation_messages
            WHERE message_id = ?
            """,
            (
                "message-1",
            ),
        )

        conn.commit()

        assert conn.execute(
            """
            SELECT COUNT(*)
            FROM conversation_message_images
            """
        ).fetchone() == (0,)

    finally:
        conn.close()


def test_link_table_rejects_blank_artifact_id(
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

        with pytest.raises(
            sqlite3.IntegrityError,
        ):
            conn.execute(
                """
                INSERT INTO conversation_message_images
                (
                    message_id,
                    artifact_id
                )
                VALUES (?, ?)
                """,
                (
                    "message-1",
                    "   ",
                ),
            )

    finally:
        conn.close()


def test_link_and_list_message_images(
    tmp_path,
):
    db = tmp_path / "runtime.db"

    init_runtime_storage(
        db
    )

    seed_message(
        db
    )

    link_message_image(
        db,
        "message-1",
        "artifact-b",
    )
    link_message_image(
        db,
        "message-1",
        "artifact-a",
    )

    assert list_message_images(
        db,
        "message-1",
    ) == [
        "artifact-b",
        "artifact-a",
    ]


def test_linking_same_pair_twice_keeps_one_link(
    tmp_path,
):
    db = tmp_path / "runtime.db"

    init_runtime_storage(
        db
    )

    seed_message(
        db
    )

    link_message_image(
        db,
        "message-1",
        "artifact-1",
    )
    link_message_image(
        db,
        "message-1",
        "artifact-1",
    )

    assert list_message_images(
        db,
        "message-1",
    ) == [
        "artifact-1",
    ]


def test_link_to_unknown_message_fails_closed(
    tmp_path,
):
    db = tmp_path / "runtime.db"

    init_runtime_storage(
        db
    )

    with pytest.raises(
        RuntimeStorageError,
        match="unknown conversation message",
    ):
        link_message_image(
            db,
            "never-stored",
            "artifact-1",
        )


def test_link_store_rejects_blank_identifiers(
    tmp_path,
):
    db = tmp_path / "runtime.db"

    init_runtime_storage(
        db
    )

    with pytest.raises(
        RuntimeStorageError,
        match="non-empty",
    ):
        link_message_image(
            db,
            "  ",
            "artifact-1",
        )

    with pytest.raises(
        RuntimeStorageError,
        match="non-empty",
    ):
        link_message_image(
            db,
            "message-1",
            "",
        )


def test_exchange_image_map_is_ordered_and_skips_empty(
    tmp_path,
):
    db = tmp_path / "runtime.db"

    init_runtime_storage(
        db
    )

    seed_message(
        db
    )

    seed_message(
        db,
        message_id="message-2",
        ordinal=1,
    )

    link_message_image(
        db,
        "message-2",
        "artifact-2",
    )
    link_message_image(
        db,
        "message-1",
        "artifact-1a",
    )
    link_message_image(
        db,
        "message-1",
        "artifact-1b",
    )

    assert list_exchange_message_images(
        db,
        "exchange-1",
    ) == {
        "message-1": [
            "artifact-1a",
            "artifact-1b",
        ],
        "message-2": [
            "artifact-2",
        ],
    }


def test_exchange_image_map_excludes_other_exchanges(
    tmp_path,
):
    db = tmp_path / "runtime.db"

    init_runtime_storage(
        db
    )

    seed_message(
        db,
        exchange_id="exchange-2",
        message_id="message-9",
    )

    link_message_image(
        db,
        "message-9",
        "artifact-9",
    )

    assert list_exchange_message_images(
        db,
        "exchange-1",
    ) == {}

    assert list_exchange_message_images(
        db,
        "exchange-2",
    ) == {
        "message-9": [
            "artifact-9",
        ],
    }


# ---- v3 -> v4 migration: photo caption column ----


def test_v3_database_migrates_to_v4_additively(
    tmp_path,
):
    db = tmp_path / "runtime.db"

    init_runtime_storage(
        db
    )

    # Downgrade the fresh v4 database to a valid declared v3 shape
    # (drop the caption column, stamp version 3), then migrate up.
    conn = sqlite3.connect(
        db
    )
    try:
        conn.execute(
            "ALTER TABLE conversation_message_images "
            "DROP COLUMN caption"
        )
        conn.execute(
            "UPDATE runtime_schema "
            "SET schema_version = 3 "
            "WHERE id = 1"
        )
        conn.execute(
            """
            INSERT INTO conversation_exchanges
            (
                exchange_id,
                source,
                kind,
                state
            )
            VALUES
            (
                'exchange-1',
                'text',
                'conversation',
                'complete'
            )
            """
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
            VALUES
            (
                'message-1',
                'exchange-1',
                'companion',
                'here you go',
                0
            )
            """
        )
        conn.execute(
            """
            INSERT INTO conversation_message_images
            (
                message_id,
                artifact_id
            )
            VALUES
            (
                'message-1',
                'artifact-1'
            )
            """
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
            SELECT schema_version
            FROM runtime_schema
            WHERE id = 1
            """
        ).fetchone() == (
            RUNTIME_SCHEMA_VERSION,
        )

        # The pre-migration link survives with a NULL caption.
        assert conn.execute(
            """
            SELECT message_id, artifact_id, caption
            FROM conversation_message_images
            """
        ).fetchall() == [
            (
                "message-1",
                "artifact-1",
                None,
            )
        ]
    finally:
        conn.close()


def test_v4_fresh_schema_has_caption_column(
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
            row[1]
            for row in conn.execute(
                "PRAGMA table_info("
                "conversation_message_images)"
            ).fetchall()
        }
        assert "caption" in columns
    finally:
        conn.close()
