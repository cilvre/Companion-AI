import sqlite3


def save_shared_memory(
    memory_db,
    category,
    key,
    value,
    status="APPROVED",
    evidence_user_text=None,
    evidence_companion_text=None,
):
    conn = sqlite3.connect(memory_db)
    cur = conn.cursor()

    if status == "APPROVED":
        # For shared experiences, we typically don't supersede,
        # but we prevent duplicates.
        cur.execute(
            """
            SELECT id
            FROM shared_memories
            WHERE category = ?
              AND key = ?
              AND value = ?
              AND status = 'APPROVED'
            """,
            (category, key, value),
        )

        if cur.fetchone():
            conn.close()
            return

    cur.execute(
        """
        INSERT INTO shared_memories
        (
            category,
            key,
            value,
            status,
            evidence_user_text,
            evidence_companion_text
        )
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            category,
            key,
            value,
            status,
            evidence_user_text,
            evidence_companion_text,
        ),
    )

    conn.commit()
    conn.close()


def get_shared_memories(memory_db):
    """Return only APPROVED shared history."""
    conn = sqlite3.connect(memory_db)
    cur = conn.cursor()

    cur.execute(
        """
        SELECT category, key, value
        FROM shared_memories
        WHERE status = 'APPROVED'
        ORDER BY category, key
        """
    )

    rows = cur.fetchall()
    conn.close()

    return rows
