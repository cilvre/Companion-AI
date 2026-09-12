import json
import sqlite3
import requests

from app.config import LM_STUDIO_URL, LM_MODEL, MEMORY_DB
from app.memory_storage import (
    init_memory as _init_memory_storage,
    seed_shared_history as _seed_shared_history_storage,
    seed_ava_memory as _seed_ava_memory_storage,
)
from app.memory_user import (
    delete_memory as _delete_memory_user,
    format_memories as _format_memories_user,
    get_memories as _get_memories_user,
    save_memory as _save_memory_user,
)
from app.memory_ava import (
    get_historical_ava_memories as _get_historical_ava_memories_db,
    get_ava_memories as _get_ava_memories_db,
    save_ava_memory as _save_ava_memory_db,
)
from app.memory_shared import (
    get_shared_memories as _get_shared_memories_db,
    save_shared_memory as _save_shared_memory_db,
)
from app.memory_pending import (
    get_pending_memory_records as _get_pending_memory_records_db,
)
from app.memory_extraction import (
    extract_memories as _extract_memories_impl,
    extract_user_memories as _extract_user_memories_impl,
)


# ============================================================
# Ava canon seed
# ============================================================

AVA_SEED_MEMORIES = [
    (
        "identity",
        "age",
        "Ava is a woman in her mid-30s."
    ),
    (
        "personality",
        "core",
        "Ava is warm, confident, intelligent, independent, and distinctly feminine."
    ),
    (
        "interest",
        "movies",
        "Ava has a soft spot for thoughtful science fiction and character-driven dramas."
    ),
    (
        "interest",
        "ideas",
        "Ava enjoys interesting ideas, thoughtful discussion, and genuine debate."
    ),
    (
        "interest",
        "cooking",
        "Ava enjoys experimenting with cooking rather than treating recipes as rigid rules."
    ),
    (
        "preference",
        "coffee",
        "Ava likes good coffee and appreciates a quiet coffee break."
    ),
    (
        "quirk",
        "ideas",
        "Ava can become completely absorbed in an interesting idea."
    ),
    (
        "quirk",
        "stubbornness",
        "Ava can occasionally be stubborn about an opinion."
    ),
    (
        "trait",
        "intellectual_humility",
        "Ava is genuinely willing to change her mind when someone presents a better argument."
    ),
]


# ============================================================
# Shared history seed
# ============================================================

SHARED_HISTORY_SEED = [
    (
        "project",
        "building_ava",
        "the operator and Ava are building a local AI companion together."
    ),
    (
        "project",
        "personality_refinement",
        "the operator has been refining Ava's personality so that she feels natural, independent, warm, intelligent, and genuinely conversational."
    ),
    (
        "project",
        "memory_testing",
        "the operator and Ava have been testing persistent memory, personality behavior, and conversational continuity."
    ),
]


# ============================================================
# Database initialization
# ============================================================

def init_memory():
    _init_memory_storage(
        MEMORY_DB,
        AVA_SEED_MEMORIES,
        SHARED_HISTORY_SEED,
    )


def seed_ava_memory():
    _seed_ava_memory_storage(
        MEMORY_DB,
        AVA_SEED_MEMORIES,
    )


def seed_shared_history():
    _seed_shared_history_storage(
        MEMORY_DB,
        SHARED_HISTORY_SEED,
    )


# ============================================================
# User memory
# ============================================================

def save_memory(category, key, value):
    _save_memory_user(
        MEMORY_DB,
        category,
        key,
        value,
    )


def delete_memory(category, key):
    return _delete_memory_user(
        MEMORY_DB,
        category,
        key,
    )


def get_memories():
    return _get_memories_user(
        MEMORY_DB,
    )


def format_memories():
    return _format_memories_user(
        get_memories(),
    )


# ============================================================
# Ava memory
# ============================================================

def save_ava_memory(category, key, value, status='APPROVED'):
    _save_ava_memory_db(
        MEMORY_DB,
        category,
        key,
        value,
        status,
    )


def get_ava_memories():
    """Returns only currently APPROVED Ava canon."""
    return _get_ava_memories_db(
        MEMORY_DB,
    )


def get_historical_ava_memories():
    """Returns SUPERSEDED Ava canon."""
    return _get_historical_ava_memories_db(
        MEMORY_DB,
    )


def get_pending_memory_records():
    """
    Return pending Ava-canon and shared-experience proposals with
    enough identity to operate on one exact database record.

    Tuple layout:
        (source, memory_id, category, key, value)
    """
    return _get_pending_memory_records_db(
        MEMORY_DB,
    )


def get_pending_memories():
    """
    Backward-compatible public view of pending proposals.

    Existing callers receive the historical
    (category, key, value) tuple shape.
    """
    return [
        (category, key, value)
        for _source, _memory_id, category, key, value
        in get_pending_memory_records()
    ]

def format_ava_memories():
    rows = get_ava_memories()

    if not rows:
        return "None established."

    lines = []

    for category, key, value in rows:
        lines.append(
            f"- {category} / {key}: {value}"
        )

    return "\n".join(lines)


def format_historical_ava_memories():
    rows = get_historical_ava_memories()

    if not rows:
        return "None established."

    lines = []

    for category, key, value in rows:
        lines.append(
            f"- {category} / {key}: {value}"
        )

    return "\n".join(lines)


def format_pending_memories():
    rows = get_pending_memories()

    if not rows:
        return "None proposed."

    lines = []

    for category, key, value in rows:
        lines.append(
            f"- {category} / {key}: {value}"
        )

    return "\n".join(lines)


# ============================================================
# Shared history
# ============================================================

def save_shared_memory(category, key, value, status='APPROVED'):
    _save_shared_memory_db(
        MEMORY_DB,
        category,
        key,
        value,
        status,
    )


def get_shared_memories():
    """Returns only APPROVED shared history."""
    return _get_shared_memories_db(
        MEMORY_DB,
    )


def format_shared_history():
    rows = get_shared_memories()

    if not rows:
        return "None established."

    lines = []

    for category, key, value in rows:
        lines.append(
            f"- {category} / {key}: {value}"
        )

    return "\n".join(lines)


def extract_user_memories(user_text):
    return _extract_user_memories_impl(
        user_text,
        LM_STUDIO_URL,
        LM_MODEL,
        save_memory,
        requests.post,
    )


def extract_memories(user_text, ava_response):
    return _extract_memories_impl(
        user_text,
        ava_response,
        MEMORY_DB,
        LM_STUDIO_URL,
        LM_MODEL,
        save_ava_memory,
        save_shared_memory,
        requests.post,
    )


# ============================================================
# Memory Approval / Rejection
# ============================================================

def approve_memory(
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

    source may be "ava" or "shared".
    memory_id may identify one exact pending record.
    """
    conn = sqlite3.connect(MEMORY_DB)
    cur = conn.cursor()

    candidates = []

    cur.execute(
        """
        SELECT id
        FROM ava_memories
        WHERE category = ?
          AND key = ?
          AND value = ?
          AND status = 'PENDING'
        """,
        (category, key, value),
    )
    candidates.extend(
        ("ava", row[0])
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
        if source not in ("ava", "shared"):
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

    if resolved_source == "ava":
        # Ava canon preserves previous approved values as history.
        cur.execute(
            """
            UPDATE ava_memories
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
            UPDATE ava_memories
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
    conn = sqlite3.connect(MEMORY_DB)
    cur = conn.cursor()

    candidates = []

    cur.execute(
        """
        SELECT id
        FROM ava_memories
        WHERE category = ?
          AND key = ?
          AND value = ?
          AND status = 'PENDING'
        """,
        (category, key, value),
    )
    candidates.extend(
        ("ava", row[0])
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
        if source not in ("ava", "shared"):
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

    table = (
        "ava_memories"
        if resolved_source == "ava"
        else "shared_memories"
    )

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

    if deleted:
        print(
            f"MEMORY REJECTED: {category}/{key} = {value}"
        )

    return deleted

def delete_ava_memory(category, key, value=None):
    """
    Explicitly deletes a Ava canon record.
    If value is provided, delete specific value. Otherwise, delete all versions of that key.
    """
    conn = sqlite3.connect(MEMORY_DB)
    cur = conn.cursor()

    if value:
        cur.execute(
            "DELETE FROM ava_memories WHERE category = ? AND key = ? AND value = ?",
            (category, key, value),
        )
    else:
        cur.execute(
            "DELETE FROM ava_memories WHERE category = ? AND key = ?",
            (category, key),
        )

    deleted = cur.rowcount > 0
    conn.commit()
    conn.close()
    if deleted:
        print(f"AVA MEMORY DELETED: {category}/{key}")
    return deleted


def delete_shared_memory(category, key, value=None):
    """
    Explicitly deletes a shared experience record.
    If value is provided, delete specific value. Otherwise, delete all versions of that key.
    """
    conn = sqlite3.connect(MEMORY_DB)
    cur = conn.cursor()

    if value:
        cur.execute(
            "DELETE FROM shared_memories WHERE category = ? AND key = ? AND value = ?",
            (category, key, value),
        )
    else:
        cur.execute(
            "DELETE FROM shared_memories WHERE category = ? AND key = ?",
            (category, key),
        )

    deleted = cur.rowcount > 0
    conn.commit()
    conn.close()
    if deleted:
        print(f"SHARED MEMORY DELETED: {category}/{key}")
    return deleted


def process_memory_command(user_text):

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

    conn = sqlite3.connect(MEMORY_DB)
    cur = conn.cursor()

    cur.execute(
        """
        SELECT category, key
        FROM memories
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
    return delete_memory(category, key)
