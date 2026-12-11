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


def _admit_newest(rows, char_budget):
    """Keep newest rows while the formatted injection stays under budget."""
    kept = []
    used = 0
    for category, key, value in rows:
        cost = len(category) + len(key) + len(value) + 6
        if used + cost > char_budget and kept:
            break
        kept.append((category, key, value))
        used += cost
    return kept


def get_companion_memories(memory_db, char_budget=None):
    """Return the active companion canon (newest row per category/key).

    char_budget bounds what is injected into the prompt; rows are
    never dropped from the database. Newest rows are admitted first,
    so old canon leaves the prompt before recent canon as the table
    grows.
    """
    conn = sqlite3.connect(memory_db)
    cur = conn.cursor()

    if char_budget is None:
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
        ORDER BY id DESC
        """
    )

    rows = cur.fetchall()
    conn.close()

    rows = _admit_newest(rows, char_budget)
    rows.sort(key=lambda row: (row[0], row[1]))
    return rows


def get_historical_companion_memories(memory_db, char_budget=None):
    """Return SUPERSEDED companion canon (newest first under budget)."""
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

    if char_budget is not None:
        rows = _admit_newest(rows, char_budget)

    return rows
