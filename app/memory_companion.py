import sqlite3


def save_companion_memory(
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
        # Mark existing approved records as superseded.
        cur.execute(
            """
            UPDATE companion_memories
            SET status = 'SUPERSEDED',
                updated_at = CURRENT_TIMESTAMP
            WHERE category = ?
              AND key = ?
              AND status = 'APPROVED'
            """,
            (category, key),
        )

    cur.execute(
        """
        INSERT INTO companion_memories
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


def get_companion_memories(memory_db):
    """Return the active companion canon (newest row per category/key)."""
    conn = sqlite3.connect(memory_db)
    cur = conn.cursor()

    cur.execute(
        """
        SELECT category, key, value
        FROM companion_memories
        WHERE id IN (
            SELECT MAX(id)
            FROM companion_memories
            WHERE status IN ('APPROVED', 'PENDING')
            GROUP BY category, key
        )
        ORDER BY category, key
        """
    )

    rows = cur.fetchall()
    conn.close()

    return rows


def get_historical_companion_memories(memory_db):
    """Return SUPERSEDED companion canon."""
    conn = sqlite3.connect(memory_db)
    cur = conn.cursor()

    cur.execute(
        """
        SELECT category, key, value
        FROM companion_memories
        WHERE status = 'SUPERSEDED'
        ORDER BY created_at DESC
        """
    )

    rows = cur.fetchall()
    conn.close()

    return rows
