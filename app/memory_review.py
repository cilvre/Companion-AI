import sqlite3

from app.memory_retrieval import delete_vectors_for_rows


def approve_memory(
    memory_db,
    category,
    key,
    value,
    source=None,
    memory_id=None,
):
    """
    Move exactly one PENDING memory to APPROVED.

    Existing three-argument callers remain supported. If the same
    proposal identity exists in more than one pending record, approval
    fails rather than guessing which table the caller intended.

    source may be "companion" or "shared".
    memory_id may identify one exact pending record.
    """
    conn = sqlite3.connect(memory_db)
    cur = conn.cursor()

    candidates = []

    cur.execute(
        """
        SELECT id
        FROM user_memories
        WHERE category = ?
          AND key = ?
          AND value = ?
          AND status = 'PENDING'
        """,
        (category, key, value),
    )
    candidates.extend(
        ("user", row[0])
        for row in cur.fetchall()
    )

    cur.execute(
        """
        SELECT id
        FROM companion_memories
        WHERE category = ?
          AND key = ?
          AND value = ?
          AND status = 'PENDING'
        """,
        (category, key, value),
    )
    candidates.extend(
        ("companion", row[0])
        for row in cur.fetchall()
    )

    cur.execute(
        """
        SELECT id
        FROM shared_memories
        WHERE category = ?
          AND key = ?
          AND value = ?
          AND status = 'PENDING'
        """,
        (category, key, value),
    )
    candidates.extend(
        ("shared", row[0])
        for row in cur.fetchall()
    )

    if source is not None:
        if source not in ("user", "companion", "shared"):
            conn.close()
            return False

        candidates = [
            candidate
            for candidate in candidates
            if candidate[0] == source
        ]

    if memory_id is not None:
        candidates = [
            candidate
            for candidate in candidates
            if candidate[1] == memory_id
        ]

    if len(candidates) != 1:
        conn.close()
        print(
            "Pending memory approval was not uniquely identified: "
            f"{category}/{key} = {value}"
        )
        return False

    resolved_source, resolved_id = candidates[0]

    if resolved_source == "user":
        # User memories are already active; approval only marks the
        # claim as reviewed so it leaves the cleanup queue.
        cur.execute(
            """
            UPDATE user_memories
            SET status = 'APPROVED',
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
              AND status = 'PENDING'
            """,
            (resolved_id,),
        )
    elif resolved_source == "companion":
        # Companion canon preserves previous approved values as history.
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
            UPDATE companion_memories
            SET status = 'APPROVED',
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
              AND status = 'PENDING'
            """,
            (resolved_id,),
        )
    else:
        cur.execute(
            """
            UPDATE shared_memories
            SET status = 'APPROVED',
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
              AND status = 'PENDING'
            """,
            (resolved_id,),
        )

    approved = cur.rowcount == 1

    conn.commit()
    conn.close()

    if approved:
        print(
            f"MEMORY APPROVED: {category}/{key} = {value}"
        )

    return approved


def reject_memory(
    memory_db,
    category,
    key,
    value,
    source=None,
    memory_id=None,
):
    """
    Delete exactly one PENDING proposal.

    Ambiguous matches fail rather than deleting records from multiple
    memory domains.
    """
    conn = sqlite3.connect(memory_db)
    cur = conn.cursor()

    candidates = []

    cur.execute(
        """
        SELECT id
        FROM user_memories
        WHERE category = ?
          AND key = ?
          AND value = ?
          AND status = 'PENDING'
        """,
        (category, key, value),
    )
    candidates.extend(
        ("user", row[0])
        for row in cur.fetchall()
    )

    cur.execute(
        """
        SELECT id
        FROM companion_memories
        WHERE category = ?
          AND key = ?
          AND value = ?
          AND status = 'PENDING'
        """,
        (category, key, value),
    )
    candidates.extend(
        ("companion", row[0])
        for row in cur.fetchall()
    )

    cur.execute(
        """
        SELECT id
        FROM shared_memories
        WHERE category = ?
          AND key = ?
          AND value = ?
          AND status = 'PENDING'
        """,
        (category, key, value),
    )
    candidates.extend(
        ("shared", row[0])
        for row in cur.fetchall()
    )

    if source is not None:
        if source not in ("user", "companion", "shared"):
            conn.close()
            return False

        candidates = [
            candidate
            for candidate in candidates
            if candidate[0] == source
        ]

    if memory_id is not None:
        candidates = [
            candidate
            for candidate in candidates
            if candidate[1] == memory_id
        ]

    if len(candidates) != 1:
        conn.close()
        print(
            "Pending memory rejection was not uniquely identified: "
            f"{category}/{key} = {value}"
        )
        return False

    resolved_source, resolved_id = candidates[0]

    table = {
        "user": "user_memories",
        "companion": "companion_memories",
        "shared": "shared_memories",
    }[resolved_source]

    cur.execute(
        f"""
        DELETE FROM {table}
        WHERE id = ?
          AND status = 'PENDING'
        """,
        (resolved_id,),
    )

    deleted = cur.rowcount == 1

    conn.commit()
    conn.close()

    if deleted and resolved_source == "shared":
        delete_vectors_for_rows(memory_db, [resolved_id])

    if deleted:
        print(
            f"MEMORY REJECTED: {category}/{key} = {value}"
        )

    return deleted
