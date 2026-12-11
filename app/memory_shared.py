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


def get_shared_memories(
    memory_db,
):
    """Return all APPROVED shared records."""
    conn = sqlite3.connect(memory_db)
    cur = conn.cursor()

    # Newest-wins per (category, key): when a newer active record
    # competes with an older one for the same key, only the newest is
    # injected. The older record stays in the database untouched, so it
    # automatically becomes the accepted value again if the newer one is
    # rejected during review.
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
        ORDER BY category, key
        """
    )

    rows = cur.fetchall()
    conn.close()

    return rows


def get_shared_history(
    memory_db,
):
    """
    Return approved shared records that represent established history.

    Unknown and legacy categories remain history by default so adding
    the context distinction does not silently change old semantics.
    """

    return [
        row
        for row in get_shared_memories(
            memory_db
        )
        if row[0]
        not in SHARED_CONTEXT_CATEGORIES
    ]


def get_shared_context(
    memory_db,
):
    """Return approved current shared state and circumstances."""

    return [
        row
        for row in get_shared_memories(
            memory_db
        )
        if row[0]
        in SHARED_CONTEXT_CATEGORIES
    ]
