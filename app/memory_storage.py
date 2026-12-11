import sqlite3
from pathlib import Path


def _table_exists(cur, table):
    return (
        cur.execute(
            """
            SELECT 1
            FROM sqlite_master
            WHERE type = 'table'
              AND name = ?
            """,
            (table,),
        ).fetchone()
        is not None
    )


def _table_columns(cur, table):
    return [
        row[1]
        for row in cur.execute(
            f'PRAGMA table_info("{table}")'
        ).fetchall()
    ]


def _create_user_memories(cur):
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS user_memories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            category TEXT NOT NULL,
            key TEXT NOT NULL,
            value TEXT NOT NULL,
            status TEXT DEFAULT 'APPROVED',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(category, key)
        )
        """
    )


def _create_companion_memories(cur):
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS companion_memories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            category TEXT NOT NULL,
            key TEXT NOT NULL,
            value TEXT NOT NULL,
            status TEXT DEFAULT 'APPROVED',
            evidence_user_text TEXT,
            evidence_companion_text TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )


def _create_shared_memories(cur):
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS shared_memories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            category TEXT NOT NULL,
            key TEXT NOT NULL,
            value TEXT NOT NULL,
            status TEXT DEFAULT 'APPROVED',
            evidence_user_text TEXT,
            evidence_companion_text TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )


def _ensure_provenance_columns(cur, table):
    columns = set(
        _table_columns(
            cur,
            table,
        )
    )

    if "evidence_user_text" not in columns:
        cur.execute(
            f'ALTER TABLE "{table}" '
            'ADD COLUMN evidence_user_text TEXT'
        )

    if "evidence_companion_text" not in columns:
        cur.execute(
            f'ALTER TABLE "{table}" '
            'ADD COLUMN evidence_companion_text TEXT'
        )


def _rebuild_lifecycle_table(cur, table):
    temporary = f"{table}_legacy"

    if _table_exists(cur, temporary):
        raise RuntimeError(
            "Memory migration cannot continue because "
            f"{temporary!r} already exists."
        )

    cur.execute(
        f'ALTER TABLE "{table}" '
        f'RENAME TO "{temporary}"'
    )

    if table == "companion_memories":
        _create_companion_memories(cur)
    elif table == "shared_memories":
        _create_shared_memories(cur)
    else:
        raise RuntimeError(
            f"Unsupported lifecycle table: {table}"
        )

    cur.execute(
        f"""
        INSERT INTO "{table}"
        (
            id,
            category,
            key,
            value,
            status,
            created_at,
            updated_at
        )
        SELECT
            id,
            category,
            key,
            value,
            'APPROVED',
            created_at,
            updated_at
        FROM "{temporary}"
        """
    )

    cur.execute(
        f'DROP TABLE "{temporary}"'
    )


def _ensure_user_memory_status_column(cur):
    """Add the review status column to pre-existing user_memories tables.

    Existing rows are grandfathered as APPROVED: they were saved under
    the old always-save regime, so dumping them into the review queue on
    upgrade would flood it.
    """
    columns = set(_table_columns(cur, "user_memories"))

    if "status" not in columns:
        cur.execute(
            "ALTER TABLE user_memories ADD COLUMN status TEXT DEFAULT 'APPROVED'"
        )


def init_memory(memory_db):
    memory_db = Path(memory_db).expanduser()
    memory_db.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    conn = sqlite3.connect(memory_db)

    try:
        cur = conn.cursor()

        # ----------------------------------------------------
        # User memory
        # ----------------------------------------------------

        legacy_user = _table_exists(
            cur,
            "memories",
        )
        generic_user = _table_exists(
            cur,
            "user_memories",
        )

        if legacy_user and generic_user:
            raise RuntimeError(
                "Memory migration conflict: both "
                "'memories' and 'user_memories' exist."
            )

        if legacy_user:
            cur.execute(
                """
                ALTER TABLE memories
                RENAME TO user_memories
                """
            )
        elif not generic_user:
            _create_user_memories(cur)

        # ----------------------------------------------------
        # Companion memory
        # ----------------------------------------------------

        legacy_companion = _table_exists(
            cur,
            "ava_memories",
        )
        generic_companion = _table_exists(
            cur,
            "companion_memories",
        )

        if legacy_companion and generic_companion:
            raise RuntimeError(
                "Memory migration conflict: both "
                "'ava_memories' and "
                "'companion_memories' exist."
            )

        if legacy_companion:
            cur.execute(
                """
                ALTER TABLE ava_memories
                RENAME TO companion_memories
                """
            )
            generic_companion = True

        if not generic_companion:
            _create_companion_memories(cur)
        elif "status" not in _table_columns(
            cur,
            "companion_memories",
        ):
            _rebuild_lifecycle_table(
                cur,
                "companion_memories",
            )

        # ----------------------------------------------------
        # Shared history
        # ----------------------------------------------------

        if not _table_exists(
            cur,
            "shared_memories",
        ):
            _create_shared_memories(cur)
        elif "status" not in _table_columns(
            cur,
            "shared_memories",
        ):
            _rebuild_lifecycle_table(
                cur,
                "shared_memories",
            )

        _ensure_user_memory_status_column(cur)

        _ensure_provenance_columns(
            cur,
            "companion_memories",
        )
        _ensure_provenance_columns(
            cur,
            "shared_memories",
        )

        conn.commit()

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()
