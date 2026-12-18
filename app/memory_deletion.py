import sqlite3

from app.memory_retrieval import delete_vectors_for_rows


def delete_companion_memory(
    memory_db,
    category,
    key,
    value=None,
):
    """
    Explicitly delete a companion canon record.

    If value is provided, delete that specific value.
    Otherwise, delete all versions of that key.
    """
    conn = sqlite3.connect(memory_db)
    cur = conn.cursor()

    if value:
        cur.execute(
            """
            DELETE FROM companion_memories
            WHERE category = ?
              AND key = ?
              AND value = ?
            """,
            (category, key, value),
        )
    else:
        cur.execute(
            """
            DELETE FROM companion_memories
            WHERE category = ?
              AND key = ?
            """,
            (category, key),
        )

    deleted = cur.rowcount > 0

    conn.commit()
    conn.close()

    if deleted:
        print(
            f"COMPANION MEMORY DELETED: {category}/{key}"
        )

    return deleted


def delete_shared_memory(
    memory_db,
    category,
    key,
    value=None,
):
    """
    Explicitly delete a shared experience record.

    If value is provided, delete that specific value.
    Otherwise, delete all versions of that key.
    """
    conn = sqlite3.connect(memory_db)
    cur = conn.cursor()

    if value:
        cur.execute(
            """
            SELECT id
            FROM shared_memories
            WHERE category = ?
              AND key = ?
              AND value = ?
            """,
            (category, key, value),
        )
    else:
        cur.execute(
            """
            SELECT id
            FROM shared_memories
            WHERE category = ?
              AND key = ?
            """,
            (category, key),
        )
    doomed_ids = [row[0] for row in cur.fetchall()]

    if value:
        cur.execute(
            """
            DELETE FROM shared_memories
            WHERE category = ?
              AND key = ?
              AND value = ?
            """,
            (category, key, value),
        )
    else:
        cur.execute(
            """
            DELETE FROM shared_memories
            WHERE category = ?
              AND key = ?
            """,
            (category, key),
        )

    deleted = cur.rowcount > 0

    conn.commit()
    conn.close()

    delete_vectors_for_rows(memory_db, doomed_ids)

    if deleted:
        print(
            f"SHARED MEMORY DELETED: {category}/{key}"
        )

    return deleted


def process_memory_command(
    memory_db,
    user_text,
    delete_user_memory,
):
    text = user_text.lower().strip()

    if not (
        text.startswith("forget ")
        or text.startswith("forget that ")
        or text.startswith("forget my ")
    ):
        return False

    target = text

    for prefix in [
        "forget my ",
        "forget that ",
        "forget ",
    ]:
        if target.startswith(prefix):
            target = target[len(prefix):].strip()
            break

    target = target.rstrip(".!?").strip()

    if not target:
        return False

    snake_target = target.replace(" ", "_")

    conn = sqlite3.connect(memory_db)
    cur = conn.cursor()

    cur.execute(
        """
        SELECT category, key
        FROM user_memories
        WHERE lower(key) = ?
        ORDER BY category, key
        """,
        (snake_target,),
    )

    matches = cur.fetchall()
    conn.close()

    # A destructive forget command must identify exactly one memory.
    if len(matches) != 1:
        return False

    category, key = matches[0]

    return delete_user_memory(category, key)
