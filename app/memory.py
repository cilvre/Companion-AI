import json
import sqlite3
import requests

from app.config import (
    COMPANION_DISPLAY_NAME,
    LM_STUDIO_URL,
    LM_MODEL,
    MEMORY_DB,
    MEMORY_EMBED_URL,
    MEMORY_INJECT_USER_CHARS,
    MEMORY_INJECT_COMPANION_CHARS,
    MEMORY_INJECT_HISTORICAL_CHARS,
    MEMORY_INJECT_SHARED_HISTORY_CHARS,
    MEMORY_INJECT_SHARED_RETRIEVED_CHARS,
    MEMORY_INJECT_SHARED_CONTEXT_CHARS,
)
from app.memory_retrieval import (
    retrieve_shared_history as _retrieve_shared_history,
)
from app.memory_storage import (
    init_memory as _init_memory_storage,
)
from app.memory_user import (
    delete_user_memory as _delete_user_memory_user,
    delete_user_memory_by_id as _delete_user_memory_by_id_user,
    list_user_memories as _list_user_memories_user,
    format_user_memories as _format_user_memories_user,
    get_user_memories as _get_user_memories_user,
    save_user_memory as _save_user_memory_user,
)
from app.memory_companion import (
    get_historical_companion_memories as _get_historical_companion_memories_db,
    get_companion_memories as _get_companion_memories_db,
    save_companion_memory as _save_companion_memory_db,
)
from app.memory_shared import (
    SHARED_CONTEXT_CATEGORIES,
    get_shared_memories as _get_shared_memories_db,
    get_shared_history as _get_shared_history_db,
    get_shared_context as _get_shared_context_db,
    save_shared_memory as _save_shared_memory_db,
)
from app.memory_browse import (
    list_all_memories as _list_all_memories_db,
    delete_memory_by_id as _delete_memory_by_id_db,
)
from app.memory_pending import (
    get_pending_memory_records as _get_pending_memory_records_db,
    get_pending_memory_review_records
    as _get_pending_memory_review_records_db,
)
from app.memory_extraction import (
    extract_memories as _extract_memories_impl,
    extract_user_memories as _extract_user_memories_impl,
)
from app.user_memory_analysis import (
    analyze_user_memories as _analyze_user_memories_impl,
)
from app.user_memory_clarification import (
    resolve_user_memory_clarification
    as _resolve_user_memory_clarification_impl,
)
from app.user_memory_validation import (
    response_asks_memory_clarification
    as _response_asks_memory_clarification_impl,
    validate_user_memory_candidate
    as _validate_user_memory_candidate_impl,
)


from app.memory_review import (
    approve_memory as _approve_memory_review,
    reject_memory as _reject_memory_review,
)

from app.memory_deletion import (
    delete_shared_memory as _delete_shared_memory_impl,
    delete_companion_memory as _delete_companion_memory_impl,
    process_memory_command as _process_memory_command_impl,
)

# ============================================================
# Database initialization
# ============================================================

def init_memory():
    _init_memory_storage(MEMORY_DB)


# ============================================================
# User memory
# ============================================================

def save_user_memory(category, key, value):
    _save_user_memory_user(
        MEMORY_DB,
        category,
        key,
        value,
    )


def delete_user_memory(category, key):
    return _delete_user_memory_user(
        MEMORY_DB,
        category,
        key,
    )


def list_user_memories():
    return _list_user_memories_user(MEMORY_DB)


def delete_user_memory_by_id(memory_id):
    return _delete_user_memory_by_id_user(
        MEMORY_DB,
        memory_id,
    )


def list_all_memories():
    return _list_all_memories_db(MEMORY_DB)


def delete_memory_by_id(source, memory_id):
    return _delete_memory_by_id_db(
        MEMORY_DB,
        source,
        memory_id,
    )


def get_user_memories(char_budget=MEMORY_INJECT_USER_CHARS):
    return _get_user_memories_user(
        MEMORY_DB,
        char_budget=char_budget,
    )


def format_user_memories():
    return _format_user_memories_user(
        get_user_memories(),
    )


# ============================================================
# Companion memory
# ============================================================

def save_companion_memory(
    category,
    key,
    value,
    status="APPROVED",
    evidence_user_text=None,
    evidence_companion_text=None,
):
    _save_companion_memory_db(
        MEMORY_DB,
        category,
        key,
        value,
        status,
        evidence_user_text=evidence_user_text,
        evidence_companion_text=evidence_companion_text,
    )


def get_companion_memories(
    char_budget=MEMORY_INJECT_COMPANION_CHARS,
):
    """Active companion canon, bounded for prompt injection."""
    return _get_companion_memories_db(
        MEMORY_DB,
        char_budget=char_budget,
    )


def get_historical_companion_memories(
    char_budget=MEMORY_INJECT_HISTORICAL_CHARS,
):
    """SUPERSEDED companion canon, bounded for prompt injection."""
    return _get_historical_companion_memories_db(
        MEMORY_DB,
        char_budget=char_budget,
    )


def get_pending_memory_records():
    """
    Return pending companion-canon and shared-experience proposals with
    enough identity to operate on one exact database record.

    Tuple layout:
        (source, memory_id, category, key, value)
    """
    return _get_pending_memory_records_db(
        MEMORY_DB,
    )


def get_pending_memory_review_records():
    """
    Return pending proposals with stable identity and review metadata.

    Intended for interfaces such as the web memory-review screen.
    """
    return _get_pending_memory_review_records_db(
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

def format_companion_memories():
    rows = get_companion_memories()

    if not rows:
        return "None established."

    lines = []

    for category, key, value in rows:
        lines.append(
            f"- {category} / {key}: {value}"
        )

    return "\n".join(lines)


def format_historical_companion_memories():
    rows = get_historical_companion_memories()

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

def save_shared_memory(
    category,
    key,
    value,
    status="APPROVED",
    evidence_user_text=None,
    evidence_companion_text=None,
):
    _save_shared_memory_db(
        MEMORY_DB,
        category,
        key,
        value,
        status,
        evidence_user_text=evidence_user_text,
        evidence_companion_text=evidence_companion_text,
    )


def get_shared_memories():
    """Return all APPROVED shared records."""
    return _get_shared_memories_db(
        MEMORY_DB,
    )


def get_shared_history(
    char_budget=MEMORY_INJECT_SHARED_HISTORY_CHARS,
):
    return _get_shared_history_db(
        MEMORY_DB,
        char_budget=char_budget,
    )


def get_shared_context(
    char_budget=MEMORY_INJECT_SHARED_CONTEXT_CHARS,
):
    return _get_shared_context_db(
        MEMORY_DB,
        char_budget=char_budget,
    )


def _format_shared_rows(
    rows,
):
    if not rows:
        return "None established."

    lines = []

    for category, key, value in rows:
        lines.append(
            f"- {category} / {key}: {value}"
        )

    return "\n".join(lines)


def get_retrieved_shared_history(
    query,
    char_budget=MEMORY_INJECT_SHARED_RETRIEVED_CHARS,
    exclude_keys=(),
):
    """Shared-history rows relevant to the query, deduped against core."""
    return _retrieve_shared_history(
        MEMORY_DB,
        query,
        excluded_categories=SHARED_CONTEXT_CATEGORIES,
        char_budget=char_budget,
        exclude_keys=exclude_keys,
        embed_endpoint=MEMORY_EMBED_URL or None,
    )


def format_shared_history(current_user_text=None):
    """
    Shared history: always-injected core plus retrieved depth.

    The core is the newest rows under the section budget (reliable,
    independent of wording). When a current user message is given,
    additional rows ranked against it are appended under an explicit
    header, so old episodic memory is available without paying its
    full injection cost on every turn.
    """

    core = get_shared_history()

    text = _format_shared_rows(core)

    if not current_user_text or not isinstance(
        current_user_text,
        str,
    ):
        return text

    retrieved = get_retrieved_shared_history(
        current_user_text,
        exclude_keys={(row[0], row[1]) for row in core},
    )

    if not retrieved:
        return text

    return (
        text
        + "\n\nRELEVANT EARLIER SHARED HISTORY "
        + "(retrieved for this message):\n"
        + _format_shared_rows(retrieved)
    )


def format_shared_context():
    return _format_shared_rows(
        get_shared_context()
    )


def extract_user_memories(user_text):
    return _extract_user_memories_impl(
        user_text,
        COMPANION_DISPLAY_NAME,
        LM_STUDIO_URL,
        LM_MODEL,
        save_user_memory,
        requests.post,
    )


def analyze_user_memories(user_text):
    return _analyze_user_memories_impl(
        user_text,
        COMPANION_DISPLAY_NAME,
        LM_STUDIO_URL,
        LM_MODEL,
        requests.post,
    )


def resolve_user_memory_clarification(
    pending,
    user_text,
):
    return _resolve_user_memory_clarification_impl(
        pending,
        user_text,
        LM_STUDIO_URL,
        LM_MODEL,
        requests.post,
    )


def validate_user_memory_candidate(
    candidate,
    user_text,
):
    return _validate_user_memory_candidate_impl(
        candidate,
        user_text,
        COMPANION_DISPLAY_NAME,
        LM_STUDIO_URL,
        LM_MODEL,
        requests.post,
    )


def response_asks_memory_clarification(
    candidate,
    companion_response,
):
    return _response_asks_memory_clarification_impl(
        candidate,
        companion_response,
        COMPANION_DISPLAY_NAME,
        LM_STUDIO_URL,
        LM_MODEL,
        requests.post,
    )


def extract_memories(user_text, companion_response):
    return _extract_memories_impl(
        user_text,
        companion_response,
        COMPANION_DISPLAY_NAME,
        MEMORY_DB,
        LM_STUDIO_URL,
        LM_MODEL,
        save_companion_memory,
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


def delete_companion_memory(category, key, value=None):
    return _delete_companion_memory_impl(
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
        delete_user_memory,
    )
