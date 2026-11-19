import sqlite3
from pathlib import Path


RUNTIME_SCHEMA_VERSION = 4

_REQUIRED_V1_TABLES = frozenset(
    {
        "runtime_schema",
        "conversation_exchanges",
        "conversation_messages",
    }
)

_REQUIRED_V1_COLUMNS = {
    "runtime_schema": frozenset(
        {
            "id",
            "schema_version",
        }
    ),
    "conversation_exchanges": frozenset(
        {
            "sequence",
            "exchange_id",
            "source",
            "kind",
            "state",
            "created_at",
            "completed_at",
            "updated_at",
        }
    ),
    "conversation_messages": frozenset(
        {
            "sequence",
            "message_id",
            "exchange_id",
            "role",
            "text",
            "ordinal",
            "created_at",
        }
    ),
}

# Schema v2 adds one table: durable links from conversation
# messages to image artifacts. Link rows cascade with their
# message, but the artifacts themselves live in the companion
# gallery with an independent lifecycle: pruning or deleting
# conversation history never deletes gallery images.
_REQUIRED_V2_TABLES = _REQUIRED_V1_TABLES | frozenset(
    {
        "conversation_message_images",
    }
)

_REQUIRED_V2_COLUMNS = {
    **_REQUIRED_V1_COLUMNS,
    "conversation_message_images": frozenset(
        {
            "sequence",
            "message_id",
            "artifact_id",
            "created_at",
        }
    ),
}

# Schema v3 adds one table: durable links from conversation
# messages to retained speech artifacts. Speech is a parallel
# table rather than a kind column on the image links because the
# cardinality differs: a message may own many images but at most
# one retained speech artifact (regeneration replaces it). Links
# cascade with their message; artifact files live in the speech
# store with an independent lifecycle.
_REQUIRED_V3_TABLES = _REQUIRED_V2_TABLES | frozenset(
    {
        "conversation_message_speech",
    }
)

_REQUIRED_V3_COLUMNS = {
    **_REQUIRED_V2_COLUMNS,
    "conversation_message_speech": frozenset(
        {
            "sequence",
            "message_id",
            "artifact_id",
            "created_at",
        }
    ),
}

# Schema v4 adds one column: the companion-authored photo caption on
# the image link table. The [photo:] marker is stripped from stored
# message text at parse time, so without the caption on the link there
# is no durable record of the marker syntax the model used. Storing it
# lets the context-history adapter reconstruct the literal marker in
# model-facing history, which teaches the model the mechanism instead
# of only its outcome.
_REQUIRED_V4_TABLES = _REQUIRED_V3_TABLES

_REQUIRED_V4_COLUMNS = {
    **_REQUIRED_V3_COLUMNS,
    "conversation_message_images": frozenset(
        {
            "sequence",
            "message_id",
            "artifact_id",
            "created_at",
            "caption",
        }
    ),
}


class RuntimeStorageError(RuntimeError):
    """Durable companion runtime state cannot be used safely."""


def _application_tables(
    cur,
):
    return {
        row[0]
        for row in cur.execute(
            """
            SELECT name
            FROM sqlite_master
            WHERE type = 'table'
              AND name NOT LIKE 'sqlite_%'
            """
        ).fetchall()
    }


def _table_columns(
    cur,
    table,
):
    return {
        row[1]
        for row in cur.execute(
            f'PRAGMA table_info("{table}")'
        ).fetchall()
    }


def _create_v1_schema(
    cur,
):
    cur.execute(
        """
        CREATE TABLE runtime_schema (
            id INTEGER PRIMARY KEY
                CHECK (id = 1),
            schema_version INTEGER NOT NULL
                CHECK (schema_version >= 1)
        )
        """
    )

    cur.execute(
        """
        INSERT INTO runtime_schema
        (
            id,
            schema_version
        )
        VALUES (1, ?)
        """,
        (
            RUNTIME_SCHEMA_VERSION,
        ),
    )

    cur.execute(
        """
        CREATE TABLE conversation_exchanges (
            sequence INTEGER PRIMARY KEY AUTOINCREMENT,
            exchange_id TEXT NOT NULL UNIQUE
                CHECK (
                    length(trim(exchange_id)) > 0
                ),
            source TEXT NOT NULL
                CHECK (
                    length(trim(source)) > 0
                ),
            kind TEXT NOT NULL
                CHECK (
                    length(trim(kind)) > 0
                ),
            state TEXT NOT NULL
                CHECK (
                    length(trim(state)) > 0
                ),
            created_at TIMESTAMP NOT NULL
                DEFAULT CURRENT_TIMESTAMP,
            completed_at TIMESTAMP,
            updated_at TIMESTAMP NOT NULL
                DEFAULT CURRENT_TIMESTAMP
        )
        """
    )

    cur.execute(
        """
        CREATE TABLE conversation_messages (
            sequence INTEGER PRIMARY KEY AUTOINCREMENT,
            message_id TEXT NOT NULL UNIQUE
                CHECK (
                    length(trim(message_id)) > 0
                ),
            exchange_id TEXT NOT NULL,
            role TEXT NOT NULL
                CHECK (
                    role IN ('user', 'companion')
                ),
            text TEXT NOT NULL,
            ordinal INTEGER NOT NULL
                CHECK (ordinal >= 0),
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
        )
        """
    )


def _read_schema_version(
    cur,
):
    try:
        rows = cur.execute(
            """
            SELECT schema_version
            FROM runtime_schema
            WHERE id = 1
            """
        ).fetchall()
    except sqlite3.Error as exc:
        raise RuntimeStorageError(
            "Runtime schema metadata is invalid."
        ) from exc

    if len(rows) != 1:
        raise RuntimeStorageError(
            "Runtime database must contain exactly "
            "one schema metadata record."
        )

    version = rows[0][0]

    if (
        isinstance(
            version,
            bool,
        )
        or not isinstance(
            version,
            int,
        )
        or version < 1
    ):
        raise RuntimeStorageError(
            "Runtime schema version is invalid."
        )

    return version


def _create_message_images_table(
    cur,
):
    cur.execute(
        """
        CREATE TABLE conversation_message_images (
            sequence INTEGER PRIMARY KEY AUTOINCREMENT,
            message_id TEXT NOT NULL,
            artifact_id TEXT NOT NULL
                CHECK (
                    length(trim(artifact_id)) > 0
                ),
            created_at TIMESTAMP NOT NULL
                DEFAULT CURRENT_TIMESTAMP,
            UNIQUE (
                message_id,
                artifact_id
            ),
            FOREIGN KEY (
                message_id
            )
            REFERENCES conversation_messages (
                message_id
            )
            ON DELETE CASCADE
        )
        """
    )


def _migrate_v1_to_v2(
    cur,
):
    """Additive v1 -> v2 migration: link table plus version bump."""

    _create_message_images_table(
        cur
    )

    cur.execute(
        """
        UPDATE runtime_schema
        SET schema_version = 2
        WHERE id = 1
        """
    )


def _create_message_speech_table(
    cur,
):
    cur.execute(
        """
        CREATE TABLE conversation_message_speech (
            sequence INTEGER PRIMARY KEY AUTOINCREMENT,
            message_id TEXT NOT NULL
                UNIQUE
                CHECK (
                    length(trim(message_id)) > 0
                ),
            artifact_id TEXT NOT NULL
                CHECK (
                    length(trim(artifact_id)) > 0
                ),
            created_at TIMESTAMP NOT NULL
                DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (
                message_id
            )
            REFERENCES conversation_messages (
                message_id
            )
            ON DELETE CASCADE
        )
        """
    )


def _add_image_caption_column(
    cur,
):
    cur.execute(
        "ALTER TABLE conversation_message_images "
        "ADD COLUMN caption TEXT"
    )


def _migrate_v3_to_v4(
    cur,
):
    """Additive v3 -> v4 migration: caption column plus bump."""

    _add_image_caption_column(
        cur
    )

    cur.execute(
        """
        UPDATE runtime_schema
        SET schema_version = 4
        WHERE id = 1
        """
    )


def _migrate_v2_to_v3(
    cur,
):
    """Additive v2 -> v3 migration: speech link table plus bump."""

    _create_message_speech_table(
        cur
    )

    cur.execute(
        """
        UPDATE runtime_schema
        SET schema_version = 3
        WHERE id = 1
        """
    )


def _validate_schema_shape(
    cur,
    required_tables,
    required_columns,
):
    tables = _application_tables(
        cur
    )

    missing = (
        required_tables
        - tables
    )

    if missing:
        raise RuntimeStorageError(
            "Runtime schema is "
            "missing required tables: "
            + ", ".join(
                sorted(
                    missing
                )
            )
        )

    unexpected = (
        tables
        - required_tables
    )

    if unexpected:
        raise RuntimeStorageError(
            "Runtime schema contains "
            "unexpected application tables: "
            + ", ".join(
                sorted(
                    unexpected
                )
            )
        )

    for (
        table,
        expected_columns,
    ) in required_columns.items():
        actual_columns = _table_columns(
            cur,
            table,
        )

        missing_columns = (
            expected_columns
            - actual_columns
        )

        unexpected_columns = (
            actual_columns
            - expected_columns
        )

        if (
            missing_columns
            or unexpected_columns
        ):
            details = []

            if missing_columns:
                details.append(
                    "missing columns: "
                    + ", ".join(
                        sorted(
                            missing_columns
                        )
                    )
                )

            if unexpected_columns:
                details.append(
                    "unexpected columns: "
                    + ", ".join(
                        sorted(
                            unexpected_columns
                        )
                    )
                )

            raise RuntimeStorageError(
                "Runtime schema "
                f"table {table!r} does not match "
                "the required shape ("
                + "; ".join(
                    details
                )
                + ")."
            )


def _validate_v1_schema(
    cur,
):
    _validate_schema_shape(
        cur,
        _REQUIRED_V1_TABLES,
        _REQUIRED_V1_COLUMNS,
    )


def _validate_v2_schema(
    cur,
):
    _validate_schema_shape(
        cur,
        _REQUIRED_V2_TABLES,
        _REQUIRED_V2_COLUMNS,
    )


def _validate_v3_schema(
    cur,
):
    _validate_schema_shape(
        cur,
        _REQUIRED_V3_TABLES,
        _REQUIRED_V3_COLUMNS,
    )


def _validate_v4_schema(
    cur,
):
    _validate_schema_shape(
        cur,
        _REQUIRED_V4_TABLES,
        _REQUIRED_V4_COLUMNS,
    )


def init_runtime_storage(
    runtime_db,
):
    """
    Create or validate one companion's durable runtime database.

    Runtime schema changes are explicit and versioned. A non-empty
    database without runtime schema metadata is rejected rather than
    guessed at or silently repurposed.
    """

    runtime_db = (
        Path(runtime_db)
        .expanduser()
    )

    runtime_db.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    conn = sqlite3.connect(
        runtime_db
    )

    try:
        conn.execute(
            "PRAGMA foreign_keys = ON"
        )

        cur = conn.cursor()

        tables = _application_tables(
            cur
        )

        if "runtime_schema" not in tables:
            if tables:
                raise RuntimeStorageError(
                    "Runtime database contains "
                    "unversioned application tables: "
                    + ", ".join(
                        sorted(
                            tables
                        )
                    )
                )

            _create_v1_schema(
                cur
            )

            # Fresh databases are created directly at the current
            # schema version: the v1 tables plus the v2 link table.
            cur.execute(
                """
                UPDATE runtime_schema
                SET schema_version = ?
                WHERE id = 1
                """,
                (
                    RUNTIME_SCHEMA_VERSION,
                ),
            )

            _create_message_images_table(
                cur
            )

            _add_image_caption_column(
                cur
            )

            _create_message_speech_table(
                cur
            )

        version = _read_schema_version(
            cur
        )

        if version > RUNTIME_SCHEMA_VERSION:
            raise RuntimeStorageError(
                "Runtime database schema version "
                f"{version} is newer than supported "
                f"version {RUNTIME_SCHEMA_VERSION}."
            )

        if version == 1:
            # Validate the declared v1 shape before migrating so a
            # corrupted v1 database fails closed instead of being
            # migrated into an invalid v2 shape.
            _validate_v1_schema(
                cur
            )

            _migrate_v1_to_v2(
                cur
            )

            version = 2

        if version == 2:
            # Validate the declared v2 shape before migrating so a
            # corrupted v2 database fails closed instead of being
            # migrated into an invalid v3 shape.
            _validate_v2_schema(
                cur
            )

            _migrate_v2_to_v3(
                cur
            )

            version = 3

        if version == 3:
            # Validate the declared v3 shape before migrating so a
            # corrupted v3 database fails closed instead of being
            # migrated into an invalid v4 shape.
            _validate_v3_schema(
                cur
            )

            _migrate_v3_to_v4(
                cur
            )

            version = 4

        if version < RUNTIME_SCHEMA_VERSION:
            raise RuntimeStorageError(
                "Runtime database schema migration "
                f"from version {version} is not "
                "implemented."
            )

        _validate_v4_schema(
            cur
        )

        conn.commit()

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()

    return runtime_db


def _require_nonblank(
    value,
    label,
):
    if (
        not isinstance(
            value,
            str,
        )
        or not value.strip()
    ):
        raise RuntimeStorageError(
            f"{label} must be a non-empty string."
        )

    return value.strip()


def link_message_image(
    runtime_db,
    message_id,
    artifact_id,
):
    """
    Record durably that a conversation message owns an image artifact.

    The link is idempotent: linking the same message and artifact
    twice keeps one link row. The message must already exist, so
    links can never be created for messages that were never stored.
    """

    message_id = _require_nonblank(
        message_id,
        "message_id",
    )
    artifact_id = _require_nonblank(
        artifact_id,
        "artifact_id",
    )

    conn = sqlite3.connect(
        Path(runtime_db).expanduser()
    )

    try:
        conn.execute(
            "PRAGMA foreign_keys = ON"
        )

        known_message = conn.execute(
            """
            SELECT 1
            FROM conversation_messages
            WHERE message_id = ?
            LIMIT 1
            """,
            (
                message_id,
            ),
        ).fetchone()

        if known_message is None:
            raise RuntimeStorageError(
                f"Cannot link image to unknown "
                f"conversation message "
                f"{message_id!r}."
            )

        conn.execute(
            """
            INSERT OR IGNORE INTO
                conversation_message_images
                (
                    message_id,
                    artifact_id
                )
            VALUES (?, ?)
            """,
            (
                message_id,
                artifact_id,
            ),
        )

        conn.commit()

    finally:
        conn.close()


def list_message_images(
    runtime_db,
    message_id,
):
    """Artifact ids linked to one message, in link order."""

    message_id = _require_nonblank(
        message_id,
        "message_id",
    )

    conn = sqlite3.connect(
        Path(runtime_db).expanduser()
    )

    try:
        rows = conn.execute(
            """
            SELECT artifact_id
            FROM conversation_message_images
            WHERE message_id = ?
            ORDER BY sequence
            """,
            (
                message_id,
            ),
        ).fetchall()

    finally:
        conn.close()

    return [
        row[0]
        for row in rows
    ]


def list_exchange_message_images(
    runtime_db,
    exchange_id,
):
    """
    Map message id to its artifact ids for one exchange.

    Messages without images are absent from the map. Ordered by
    message ordinal then link order so callers can rebuild a
    transcript's image layout in conversation order.
    """

    exchange_id = _require_nonblank(
        exchange_id,
        "exchange_id",
    )

    conn = sqlite3.connect(
        Path(runtime_db).expanduser()
    )

    try:
        rows = conn.execute(
            """
            SELECT
                links.message_id,
                links.artifact_id
            FROM conversation_message_images
                AS links
            JOIN conversation_messages
                AS messages
                ON messages.message_id =
                    links.message_id
            WHERE messages.exchange_id = ?
            ORDER BY
                messages.ordinal,
                links.sequence
            """,
            (
                exchange_id,
            ),
        ).fetchall()

    finally:
        conn.close()

    images_by_message: dict[
        str, list[str]
    ] = {}

    for message_id, artifact_id in rows:
        images_by_message.setdefault(
            message_id,
            [],
        ).append(
            artifact_id
        )

    return images_by_message


def link_message_speech(
    runtime_db,
    message_id,
    artifact_id,
):
    """
    Record durably that a conversation message owns a speech artifact.

    One message owns at most one retained speech artifact: linking a
    new artifact replaces the previous one (regeneration semantics).
    The message must already exist, so links can never be created for
    messages that were never stored.
    """

    message_id = _require_nonblank(
        message_id,
        "message_id",
    )
    artifact_id = _require_nonblank(
        artifact_id,
        "artifact_id",
    )

    conn = sqlite3.connect(
        Path(runtime_db).expanduser()
    )

    try:
        conn.execute(
            "PRAGMA foreign_keys = ON"
        )

        known_message = conn.execute(
            """
            SELECT 1
            FROM conversation_messages
            WHERE message_id = ?
            LIMIT 1
            """,
            (
                message_id,
            ),
        ).fetchone()

        if known_message is None:
            raise RuntimeStorageError(
                f"Cannot link speech to unknown "
                f"conversation message "
                f"{message_id!r}."
            )

        conn.execute(
            """
            INSERT INTO conversation_message_speech
                (
                    message_id,
                    artifact_id
                )
            VALUES (?, ?)
            ON CONFLICT (message_id) DO
                UPDATE SET
                    artifact_id = excluded.artifact_id,
                    created_at =
                        CURRENT_TIMESTAMP
            """,
            (
                message_id,
                artifact_id,
            ),
        )

        conn.commit()

    finally:
        conn.close()


def list_message_speech(
    runtime_db,
    message_id,
):
    """Artifact id of the speech linked to one message, or None."""

    message_id = _require_nonblank(
        message_id,
        "message_id",
    )

    conn = sqlite3.connect(
        Path(runtime_db).expanduser()
    )

    try:
        row = conn.execute(
            """
            SELECT artifact_id
            FROM conversation_message_speech
            WHERE message_id = ?
            """,
            (
                message_id,
            ),
        ).fetchone()

    finally:
        conn.close()

    if row is None:
        return None

    return row[0]


def list_exchange_message_speech(
    runtime_db,
    exchange_id,
):
    """
    Map message id to its speech artifact id for one exchange.

    Messages without speech are absent from the map.
    """

    exchange_id = _require_nonblank(
        exchange_id,
        "exchange_id",
    )

    conn = sqlite3.connect(
        Path(runtime_db).expanduser()
    )

    try:
        rows = conn.execute(
            """
            SELECT
                links.message_id,
                links.artifact_id
            FROM conversation_message_speech
                AS links
            JOIN conversation_messages
                AS messages
                ON messages.message_id =
                    links.message_id
            WHERE messages.exchange_id = ?
            ORDER BY
                messages.ordinal,
                links.sequence
            """,
            (
                exchange_id,
            ),
        ).fetchall()

    finally:
        conn.close()

    return {
        message_id: artifact_id
        for message_id, artifact_id in rows
    }
