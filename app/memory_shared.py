import sqlite3


SHARED_CONTEXT_CATEGORIES = frozenset(
    {
        "relationship_state",
        "shared_context",
    }
)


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
        # Approved shared records do not normally supersede one
        # another, but exact duplicates are prevented.
        cur.execute(
            """
            SELECT id
            FROM shared_memories
            WHERE category = ?
              AND key = ?
              AND value = ?
              AND status = 'APPROVED'
            """,
            (
                category,
                key,
                value,
            ),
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


def _admit_newest(rows, char_budget):
    """Keep newest rows while the formatted injection stays under budget.

    Rows must arrive newest-first. A row's injected cost is the
    formatted line length ("- cat / key: value"), matching what the
    formatter emits. The first row is always admitted so a single
    oversized row cannot starve the section entirely.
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


def _fetch_shared_newest_first(memory_db):
    """Active shared rows, newest-wins per (category, key), newest first.

    Newest-wins means: when a newer active record competes with an
    older one for the same key, only the newest is returned. The older
    record stays in the database untouched, so it automatically
    becomes the accepted value again if the newer one is rejected
    during review.
    """
    conn = sqlite3.connect(memory_db)
    cur = conn.cursor()

    cur.execute(
        """
        SELECT category, key, value
        FROM shared_memories
        WHERE id IN (
            SELECT MAX(id)
            FROM shared_memories
            WHERE status IN ('APPROVED', 'PENDING')
            GROUP BY category, key
        )
        ORDER BY id DESC
        """
    )

    rows = cur.fetchall()
    conn.close()

    return rows


def get_shared_memories(
    memory_db,
    char_budget=None,
):
    """Return active shared records (newest-wins per category/key).

    char_budget bounds prompt injection only (newest rows admitted
    first); the database is never trimmed by this path.
    """
    rows = _fetch_shared_newest_first(memory_db)

    if char_budget is not None:
        rows = _admit_newest(rows, char_budget)

    rows.sort(key=lambda row: (row[0], row[1]))

    return rows


def get_shared_history(
    memory_db,
    char_budget=None,
):
    """
    Return approved shared records that represent established history.

    Unknown and legacy categories remain history by default so adding
    the context distinction does not silently change old semantics.

    char_budget bounds prompt injection only (newest rows admitted
    first); the database is never trimmed by this path.
    """
    rows = [
        row
        for row in _fetch_shared_newest_first(memory_db)
        if row[0] not in SHARED_CONTEXT_CATEGORIES
    ]

    if char_budget is not None:
        rows = _admit_newest(rows, char_budget)

    rows.sort(key=lambda row: (row[0], row[1]))

    return rows


def get_shared_context(
    memory_db,
    char_budget=None,
):
    """Return approved current shared state and circumstances."""
    rows = [
        row
        for row in _fetch_shared_newest_first(memory_db)
        if row[0] in SHARED_CONTEXT_CATEGORIES
    ]

    if char_budget is not None:
        rows = _admit_newest(rows, char_budget)

    rows.sort(key=lambda row: (row[0], row[1]))

    return rows
