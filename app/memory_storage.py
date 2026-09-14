import sqlite3
from pathlib import Path


def init_memory(memory_db):
    memory_db = Path(memory_db).expanduser()
    memory_db.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    conn = sqlite3.connect(memory_db)
    cur = conn.cursor()

    # Existing user memory table.
    #
    # Keep this structure intact so existing memories remain
    # compatible with the current database.
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS memories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            category TEXT NOT NULL,
            key TEXT NOT NULL,
            value TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(category, key)
        )
        """
    )

    # Ava canon.
    # Remove the legacy UNIQUE constraint and add lifecycle status.
    cur.execute(
        """
        SELECT name
        FROM sqlite_master
        WHERE type='table'
          AND name='ava_memories'
        """
    )

    if cur.fetchone():
        cur.execute(
            "PRAGMA table_info(ava_memories)"
        )
        columns = [
            col[1]
            for col in cur.fetchall()
        ]

        if "status" not in columns:
            cur.execute(
                """
                ALTER TABLE ava_memories
                RENAME TO ava_memories_old
                """
            )
            cur.execute(
                """
                CREATE TABLE ava_memories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    category TEXT NOT NULL,
                    key TEXT NOT NULL,
                    value TEXT NOT NULL,
                    status TEXT DEFAULT 'APPROVED',
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            cur.execute(
                """
                INSERT INTO ava_memories
                (
                    category,
                    key,
                    value,
                    status,
                    created_at,
                    updated_at
                )
                SELECT
                    category,
                    key,
                    value,
                    'APPROVED',
                    created_at,
                    updated_at
                FROM ava_memories_old
                """
            )
            cur.execute(
                "DROP TABLE ava_memories_old"
            )
    else:
        cur.execute(
            """
            CREATE TABLE ava_memories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                category TEXT NOT NULL,
                key TEXT NOT NULL,
                value TEXT NOT NULL,
                status TEXT DEFAULT 'APPROVED',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )

    # Actual shared history.
    # Remove the legacy UNIQUE constraint and add lifecycle status.
    cur.execute(
        """
        SELECT name
        FROM sqlite_master
        WHERE type='table'
          AND name='shared_memories'
        """
    )

    if cur.fetchone():
        cur.execute(
            "PRAGMA table_info(shared_memories)"
        )
        columns = [
            col[1]
            for col in cur.fetchall()
        ]

        if "status" not in columns:
            cur.execute(
                """
                ALTER TABLE shared_memories
                RENAME TO shared_memories_old
                """
            )
            cur.execute(
                """
                CREATE TABLE shared_memories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    category TEXT NOT NULL,
                    key TEXT NOT NULL,
                    value TEXT NOT NULL,
                    status TEXT DEFAULT 'APPROVED',
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            cur.execute(
                """
                INSERT INTO shared_memories
                (
                    category,
                    key,
                    value,
                    status,
                    created_at,
                    updated_at
                )
                SELECT
                    category,
                    key,
                    value,
                    'APPROVED',
                    created_at,
                    updated_at
                FROM shared_memories_old
                """
            )
            cur.execute(
                "DROP TABLE shared_memories_old"
            )
    else:
        cur.execute(
            """
            CREATE TABLE shared_memories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                category TEXT NOT NULL,
                key TEXT NOT NULL,
                value TEXT NOT NULL,
                status TEXT DEFAULT 'APPROVED',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )

    conn.commit()
    conn.close()
