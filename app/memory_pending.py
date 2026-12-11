import sqlite3


def get_pending_memory_review_records(memory_db):
    """
    Return pending companion-canon and shared-experience proposals
    in a web-review-friendly shape.

    Each record is a dictionary containing:

        source
        memory_id
        category
        key
        value
        created_at
        evidence_user_text
        evidence_companion_text

    source is "user", "companion", or "shared".

    created_at is informational only. Exact mutation identity is
    source + memory_id.
    """
    conn = sqlite3.connect(memory_db)
    conn.row_factory = sqlite3.Row

    try:
        cur = conn.cursor()

        cur.execute(
            """
            SELECT
                source,
                memory_id,
                category,
                key,
                value,
                created_at,
                evidence_user_text,
                evidence_companion_text
            FROM (
                SELECT
                    'user' AS source,
                    id AS memory_id,
                    category,
                    key,
                    value,
                    created_at,
                    NULL AS evidence_user_text,
                    NULL AS evidence_companion_text
                FROM user_memories
                WHERE status = 'PENDING'

                UNION ALL

                SELECT
                    'companion' AS source,
                    id AS memory_id,
                    category,
                    key,
                    value,
                    created_at,
                    evidence_user_text,
                    evidence_companion_text
                FROM companion_memories
                WHERE status = 'PENDING'

                UNION ALL

                SELECT
                    'shared' AS source,
                    id AS memory_id,
                    category,
                    key,
                    value,
                    created_at,
                    evidence_user_text,
                    evidence_companion_text
                FROM shared_memories
                WHERE status = 'PENDING'
            )
            ORDER BY
                created_at DESC,
                source ASC,
                memory_id DESC
            """
        )

        return [
            dict(row)
            for row in cur.fetchall()
        ]

    finally:
        conn.close()


def get_pending_memory_records(memory_db):
    """
    Backward-compatible pending-memory view.

    Tuple layout:
        (source, memory_id, category, key, value)

    Keep this shape stable for existing callers.
    """
    rows = get_pending_memory_review_records(
        memory_db
    )

    return [
        (
            row["source"],
            row["memory_id"],
            row["category"],
            row["key"],
            row["value"],
        )
        for row in rows
    ]
