import sqlite3


def get_pending_memory_records(memory_db):
    """
    Return pending companion-canon and shared-experience proposals with
    enough identity to operate on one exact database record.

    Tuple layout:
        (source, memory_id, category, key, value)
    """
    conn = sqlite3.connect(memory_db)
    cur = conn.cursor()

    cur.execute(
        """
        SELECT source, memory_id, category, key, value
        FROM (
            SELECT
                'companion' AS source,
                id AS memory_id,
                category,
                key,
                value,
                created_at
            FROM companion_memories
            WHERE status = 'PENDING'

            UNION ALL

            SELECT
                'shared' AS source,
                id AS memory_id,
                category,
                key,
                value,
                created_at
            FROM shared_memories
            WHERE status = 'PENDING'
        )
        ORDER BY created_at DESC
        """
    )

    rows = cur.fetchall()
    conn.close()

    return rows
