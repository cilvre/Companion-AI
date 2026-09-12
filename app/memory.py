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


from app.memory_review import (
    approve_memory as _approve_memory_review,
    reject_memory as _reject_memory_review,
)

from app.memory_deletion import (
    delete_shared_memory as _delete_shared_memory_impl,
    delete_ava_memory as _delete_ava_memory_impl,
    process_memory_command as _process_memory_command_impl,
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
    return _approve_memory_review(
        MEMORY_DB,
        category,
        key,
        value,
        source=source,
        memory_id=memory_id,
    )


def reject_memory(
    category,
    key,
    value,
    source=None,
    memory_id=None,
):
    return _reject_memory_review(
        MEMORY_DB,
        category,
        key,
        value,
        source=source,
        memory_id=memory_id,
    )


def delete_ava_memory(category, key, value=None):
    return _delete_ava_memory_impl(
        MEMORY_DB,
        category,
        key,
        value,
    )


def delete_shared_memory(category, key, value=None):
    return _delete_shared_memory_impl(
        MEMORY_DB,
        category,
        key,
        value,
    )


def process_memory_command(user_text):
    return _process_memory_command_impl(
        MEMORY_DB,
        user_text,
        delete_memory,
    )
