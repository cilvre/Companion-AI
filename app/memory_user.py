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

    # Saved memories are active immediately but re-enter the review
    # queue as PENDING: a new or changed fact is an unreviewed claim
    # until the user keeps or deletes it.
    cur.execute(
        """
        INSERT INTO user_memories
        (category, key, value, status)
        VALUES (?, ?, ?, 'PENDING')
        ON CONFLICT(category, key)
        DO UPDATE SET
            value = excluded.value,
            status = 'PENDING',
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


def list_user_memories(memory_db):
    """Full active user-memory set for the review UI, no char budget.

    Unlike get_user_memories() (prompt injection, budgeted, no ids),
    this returns every active row with its id and status so the
    cleanup surface can show and act on each saved fact. Newest first.
    """
    conn = sqlite3.connect(memory_db)
    cur = conn.cursor()

    cur.execute(
        """
        SELECT id, category, key, value, status, created_at
        FROM user_memories
        WHERE status IN ('APPROVED', 'PENDING')
        ORDER BY id DESC
        """
    )

    rows = cur.fetchall()

    conn.close()

    return [
        {
            "memory_id": row[0],
            "category": row[1],
            "key": row[2],
            "value": row[3],
            "status": row[4],
            "created_at": row[5],
        }
        for row in rows
    ]


def delete_user_memory_by_id(memory_db, memory_id):
    """Delete one user memory by primary key.

    Id-scoped so the UI can act on exactly the row it rendered even
    if an extraction re-saved the same (category, key) meanwhile.
    """
    conn = sqlite3.connect(memory_db)
    cur = conn.cursor()

    cur.execute(
        """
        SELECT category, key
        FROM user_memories
        WHERE id = ?
        """,
        (memory_id,),
    )

    existing = cur.fetchone()

    cur.execute(
        """
        DELETE FROM user_memories
        WHERE id = ?
        """,
        (memory_id,),
    )

    deleted = cur.rowcount > 0

    conn.commit()

    conn.close()

    if deleted:
        print(
            f"MEMORY DELETED: {existing[0]}/{existing[1]}"
        )

    return deleted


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


def _admit_newest(rows, char_budget):
    """Keep newest rows while the formatted injection stays under budget.

    Rows arrive newest-first. A row's injected cost is the formatted
    line length ("- cat / key: value"), matching what the formatter
    emits.
    """
    kept = []
    used = 0
    for category, key, value in rows:
        cost = len(category) + len(key) + len(value) + 6
        if used + cost > char_budget and kept:
            break
        kept.append((category, key, value))
        used += cost
    return kept


def get_user_memories(memory_db, char_budget=None):
    """Active user memories, newest-first admitted under char_budget.

    Rows are never dropped from the database; the budget only bounds
    what is injected into the prompt. Oldest rows leave the prompt
    first as the table grows.
    """
    conn = sqlite3.connect(memory_db)
    cur = conn.cursor()

    cur.execute(
        """
        SELECT category, key, value
        FROM user_memories
        WHERE status IN ('APPROVED', 'PENDING')
        ORDER BY id DESC
        """
    )

    rows = cur.fetchall()

    conn.close()

    if char_budget is not None:
        rows = _admit_newest(rows, char_budget)

    rows.sort(key=lambda row: (row[0], row[1]))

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
