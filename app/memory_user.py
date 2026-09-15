import sqlite3


def save_user_memory(memory_db, category, key, value):
    conn = sqlite3.connect(memory_db)
    cur = conn.cursor()

    cur.execute(
        """
        SELECT value
        FROM user_memories
        WHERE category = ? AND key = ?
        """,
        (category, key),
    )

    existing = cur.fetchone()

    cur.execute(
        """
        INSERT INTO user_memories
        (category, key, value)
        VALUES (?, ?, ?)
        ON CONFLICT(category, key)
        DO UPDATE SET
            value = excluded.value,
            updated_at = CURRENT_TIMESTAMP
        """,
        (category, key, value),
    )

    conn.commit()
    conn.close()

    if existing is None:
        print(
            f"MEMORY SAVED: {category}/{key} = {value}"
        )

    elif existing[0] != value:
        print(
            f"MEMORY UPDATED: {category}/{key}"
        )
        print(
            f"  Old: {existing[0]}"
        )
        print(
            f"  New: {value}"
        )


def delete_user_memory(memory_db, category, key):
    conn = sqlite3.connect(memory_db)
    cur = conn.cursor()

    cur.execute(
        """
        SELECT value
        FROM user_memories
        WHERE category = ? AND key = ?
        """,
        (category, key),
    )

    existing = cur.fetchone()

    cur.execute(
        """
        DELETE FROM user_memories
        WHERE category = ? AND key = ?
        """,
        (category, key),
    )

    deleted = cur.rowcount > 0

    conn.commit()
    conn.close()

    if deleted:
        print(
            f"MEMORY DELETED: {category}/{key}"
        )

    return deleted


def get_user_memories(memory_db):
    conn = sqlite3.connect(memory_db)
    cur = conn.cursor()

    cur.execute(
        """
        SELECT category, key, value
        FROM user_memories
        ORDER BY category, key
        """
    )

    rows = cur.fetchall()

    conn.close()

    return rows


def format_user_memories(rows):
    if not rows:
        return "None established."

    lines = []

    for category, key, value in rows:
        lines.append(
            f"- {category} / {key}: {value}"
        )

    return "\n".join(lines)
