import sqlite3

from app.memory_retrieval import delete_vectors_for_rows


def list_all_memories(memory_db):
    """Every active saved memory across the three stores.

    The settings "browse all saved memories" dialog originally read
    user_memories only, which hid every approved companion and shared
    record (approvals land in all three tables). This UNION mirrors
    the pending-review query in app.memory_pending: one row per saved
    fact, tagged with its source table so deletes can be id-scoped.
    """
    conn = sqlite3.connect(memory_db)
    cur = conn.cursor()

    cur.execute(
        """
        SELECT source, memory_id, category, key, value, status, created_at
        FROM (
            SELECT
                'user' AS source,
                id AS memory_id,
                category,
                key,
                value,
                status,
                created_at
            FROM user_memories
            WHERE status IN ('APPROVED', 'PENDING')

            UNION ALL

            SELECT
                'companion' AS source,
                id AS memory_id,
                category,
                key,
                value,
                status,
                created_at
            FROM companion_memories
            WHERE status IN ('APPROVED', 'PENDING')

            UNION ALL

            SELECT
                'shared' AS source,
                id AS memory_id,
                category,
                key,
                value,
                status,
                created_at
            FROM shared_memories
            WHERE status IN ('APPROVED', 'PENDING')
        )
        ORDER BY created_at DESC, source ASC, memory_id DESC
        """
    )

    rows = cur.fetchall()

    conn.close()

    return [
        {
            "source": row[0],
            "memory_id": row[1],
            "category": row[2],
            "key": row[3],
            "value": row[4],
            "status": row[5],
            "created_at": row[6],
        }
        for row in rows
    ]


def delete_memory_by_id(memory_db, source, memory_id):
    """Delete one saved memory by source table + primary key.

    Id-scoped like the user-memory delete, so the UI acts on exactly
    the row it rendered even if extraction re-saved the same
    (category, key) meanwhile. Unknown sources and missing rows
    return False.
    """
    table = {
        "user": "user_memories",
        "companion": "companion_memories",
        "shared": "shared_memories",
    }.get(source)

    if table is None:
        return False

    conn = sqlite3.connect(memory_db)
    cur = conn.cursor()

    cur.execute(
        f"DELETE FROM {table} WHERE id = ?",
        (memory_id,),
    )

    deleted = cur.rowcount > 0

    conn.commit()

    conn.close()

    if table == "shared_memories" and deleted:
        delete_vectors_for_rows(memory_db, [memory_id])

    if deleted:
        print(f"MEMORY DELETED: {source}/{memory_id}")

    return deleted
