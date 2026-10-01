import sqlite3
from pathlib import Path


RUNTIME_SCHEMA_VERSION = 1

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


def _validate_v1_schema(
    cur,
):
    tables = _application_tables(
        cur
    )

    missing = (
        _REQUIRED_V1_TABLES
        - tables
    )

    if missing:
        raise RuntimeStorageError(
            "Runtime schema version 1 is "
            "missing required tables: "
            + ", ".join(
                sorted(
                    missing
                )
            )
        )

    unexpected = (
        tables
        - _REQUIRED_V1_TABLES
    )

    if unexpected:
        raise RuntimeStorageError(
            "Runtime schema version 1 contains "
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
    ) in _REQUIRED_V1_COLUMNS.items():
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
                "Runtime schema version 1 "
                f"table {table!r} does not match "
                "the required shape ("
                + "; ".join(
                    details
                )
                + ")."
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

        version = _read_schema_version(
            cur
        )

        if version > RUNTIME_SCHEMA_VERSION:
            raise RuntimeStorageError(
                "Runtime database schema version "
                f"{version} is newer than supported "
                f"version {RUNTIME_SCHEMA_VERSION}."
            )

        if version < RUNTIME_SCHEMA_VERSION:
            raise RuntimeStorageError(
                "Runtime database schema migration "
                f"from version {version} is not "
                "implemented."
            )

        _validate_v1_schema(
            cur
        )

        conn.commit()

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()

    return runtime_db
