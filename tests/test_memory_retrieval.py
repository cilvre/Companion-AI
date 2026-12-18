import sqlite3

import pytest

from app.memory_retrieval import (
    retrieve_shared_history,
    tokenize,
)
from app.memory_shared import save_shared_memory


CONTEXT_CATEGORIES = frozenset(
    {
        "relationship_state",
        "shared_context",
    }
)


@pytest.fixture()
def memory_db():
    # The autouse conftest fixture already isolates and initializes
    # a per-test memory database; reuse it rather than re-creating.
    from app import memory as memory_module

    return memory_module.MEMORY_DB


def seed(memory_db, category, key, value):
    save_shared_memory(memory_db, category, key, value)


def test_tokenize_drops_stopwords_and_short_tokens():
    assert tokenize("How is my knee doing?") == [
        "knee",
        "doing",
    ]

    assert tokenize("") == []
    assert tokenize("and the or") == []
    assert tokenize(None) == []


def test_retrieval_matches_relevant_row(memory_db):
    seed(memory_db, "shared_history", "trip", "hiked the Appalachian Trail section near Vermont")
    seed(memory_db, "shared_history", "dinner", "tried the new ramen place downtown")

    rows = retrieve_shared_history(
        memory_db,
        "how was the hiking trip going",
        excluded_categories=CONTEXT_CATEGORIES,
        char_budget=2000,
    )

    assert ("shared_history", "trip") in [
        (row[0], row[1]) for row in rows
    ]
    assert ("shared_history", "dinner") not in [
        (row[0], row[1]) for row in rows
    ]


def test_no_query_terms_returns_nothing(memory_db):
    seed(memory_db, "shared_history", "trip", "hiking in Vermont")

    assert (
        retrieve_shared_history(
            memory_db,
            "how are you",
            excluded_categories=CONTEXT_CATEGORIES,
            char_budget=2000,
        )
        == []
    )


def test_context_categories_are_excluded(memory_db):
    seed(memory_db, "relationship_state", "status", "still dating")

    assert (
        retrieve_shared_history(
            memory_db,
            "dating status",
            excluded_categories=CONTEXT_CATEGORIES,
            char_budget=2000,
        )
        == []
    )


def test_core_keys_are_deduped(memory_db):
    seed(memory_db, "shared_history", "trip", "hiking in Vermont")

    rows = retrieve_shared_history(
        memory_db,
        "hiking Vermont",
        excluded_categories=CONTEXT_CATEGORIES,
        char_budget=2000,
        exclude_keys={("shared_history", "trip")},
    )

    assert rows == []


def test_char_budget_bounds_injection(memory_db):
    for index in range(20):
        seed(
            memory_db,
            "shared_history",
            f"night{index}",
            f"gaming night number {index} with the whole crew",
        )

    rows = retrieve_shared_history(
        memory_db,
        "gaming night crew",
        excluded_categories=CONTEXT_CATEGORIES,
        char_budget=120,
    )

    assert 0 < len(rows) < 20

    used = sum(
        len(row[0]) + len(row[1]) + len(row[2]) + 6
        for row in rows
    )

    assert used <= 120 or len(rows) == 1


def test_superseded_rows_never_surface(memory_db):
    seed(memory_db, "shared_history", "trip", "old hiking story")

    conn = sqlite3.connect(memory_db)
    conn.execute(
        "UPDATE shared_memories SET status = 'SUPERSEDED'"
    )
    conn.commit()
    conn.close()

    assert (
        retrieve_shared_history(
            memory_db,
            "hiking story",
            excluded_categories=CONTEXT_CATEGORIES,
            char_budget=2000,
        )
        == []
    )


def test_index_rebuilds_after_source_change(memory_db):
    seed(memory_db, "shared_history", "trip", "hiking in Vermont")

    # First retrieval builds the index.
    assert retrieve_shared_history(
        memory_db,
        "hiking Vermont",
        excluded_categories=CONTEXT_CATEGORIES,
        char_budget=2000,
    )

    seed(memory_db, "shared_history", "concert", "saw the jazz trio live")

    # New row must be findable without any manual invalidation.
    rows = retrieve_shared_history(
        memory_db,
        "jazz concert",
        excluded_categories=CONTEXT_CATEGORIES,
        char_budget=2000,
    )

    assert ("shared_history", "concert") in [
        (row[0], row[1]) for row in rows
    ]


def test_fts_query_syntax_cannot_leak(memory_db):
    seed(memory_db, "shared_history", "trip", "hiking in Vermont")

    # Quotes/NEAR/AND are FTS5 syntax; tokenization must neutralize
    # them so a hostile message cannot error or over-match.
    rows = retrieve_shared_history(
        memory_db,
        'hiking" NEAR trip AND NOT',
        excluded_categories=CONTEXT_CATEGORIES,
        char_budget=2000,
    )

    assert ("shared_history", "trip") in [
        (row[0], row[1]) for row in rows
    ]


def test_fallback_scorer_orders_by_overlap(memory_db):
    seed(memory_db, "shared_history", "trip", "hiking in Vermont")
    seed(memory_db, "shared_history", "dinner", "ramen downtown")

    rows = [
        (1, "shared_history", "trip", "hiking in Vermont"),
        (2, "shared_history", "dinner", "ramen downtown"),
    ]

    from app.memory_retrieval import _fallback_ranked

    ranked = _fallback_ranked(rows, tokenize("hiking Vermont trip"))

    assert ranked == [1]


def test_format_shared_history_appends_retrieved_section():
    from app import memory as memory_module
    from app.config import MEMORY_INJECT_SHARED_HISTORY_CHARS

    # Core budget admits only the newest rows; seed an old row that
    # the core cannot carry, then verify retrieval surfaces it under
    # an explicit header for a matching message.
    seed(memory_module.MEMORY_DB, "shared_history", "old_trip", "camped beside Lake Crescent in Olympic National Park")

    for index in range(30):
        seed(
            memory_module.MEMORY_DB,
            "shared_history",
            f"recent{index}",
            "x" * 40,
        )

    plain = memory_module.format_shared_history()
    assert "old_trip" not in plain

    retrieved = memory_module.format_shared_history(
        "tell me about the lake camping trip"
    )

    assert "RELEVANT EARLIER SHARED HISTORY" in retrieved
    assert "old_trip" in retrieved

    # Core-only text is a prefix of the retrieval-augmented text.
    assert retrieved.startswith(plain)


# --- backlog item 7: shared-memory deletes must drop cached vectors ---


def _vector_rowids(memory_db):
    conn = sqlite3.connect(memory_db)
    cur = conn.cursor()
    try:
        cur.execute("SELECT rowid FROM shared_history_vectors")
        row_ids = {row[0] for row in cur.fetchall()}
    except sqlite3.OperationalError:
        row_ids = set()
    finally:
        conn.close()
    return row_ids


def _shared_rowid(memory_db, category, key, value):
    conn = sqlite3.connect(memory_db)
    cur = conn.cursor()
    cur.execute(
        "SELECT id FROM shared_memories"
        " WHERE category = ? AND key = ? AND value = ?",
        (category, key, value),
    )
    row = cur.fetchone()
    conn.close()
    return row[0]


def _fake_embed(texts, endpoint_url, *, timeout_seconds=30.0):
    return [[0.0, 1.0, 0.0] for _ in texts]


def _populate_vectors(memory_db):
    retrieve_shared_history(
        memory_db,
        "trip",
        excluded_categories=CONTEXT_CATEGORIES,
        char_budget=2000,
        embed_endpoint="http://embed.test",
        embed_fn=_fake_embed,
    )


def test_delete_shared_memory_removes_vector(memory_db):
    from app.memory_deletion import delete_shared_memory

    seed(memory_db, "shared_history", "trip", "hiked the trail")
    row_id = _shared_rowid(
        memory_db, "shared_history", "trip", "hiked the trail"
    )
    _populate_vectors(memory_db)
    assert row_id in _vector_rowids(memory_db)

    assert delete_shared_memory(memory_db, "event", "walk") is False
    assert delete_shared_memory(memory_db, "shared_history", "trip") is True

    assert row_id not in _vector_rowids(memory_db)


def test_delete_memory_by_id_removes_shared_vector(memory_db):
    from app.memory_browse import delete_memory_by_id

    seed(memory_db, "shared_history", "trip", "hiked the trail")
    row_id = _shared_rowid(
        memory_db, "shared_history", "trip", "hiked the trail"
    )
    _populate_vectors(memory_db)
    assert row_id in _vector_rowids(memory_db)

    assert delete_memory_by_id(memory_db, "shared", row_id) is True

    assert row_id not in _vector_rowids(memory_db)


def test_reject_pending_shared_memory_removes_vector(memory_db):
    from app.memory_review import reject_memory

    save_shared_memory(
        memory_db,
        "shared_history",
        "trip",
        "hiked the trail",
        status="PENDING",
    )
    row_id = _shared_rowid(
        memory_db, "shared_history", "trip", "hiked the trail"
    )
    _populate_vectors(memory_db)
    assert row_id in _vector_rowids(memory_db)

    assert (
        reject_memory(
            memory_db,
            "shared_history",
            "trip",
            "hiked the trail",
            source="shared",
        )
        is True
    )

    assert row_id not in _vector_rowids(memory_db)


def test_index_rebuild_prunes_orphan_vectors(memory_db):
    seed(memory_db, "shared_history", "trip", "hiked the trail")
    _populate_vectors(memory_db)

    # Forge an orphan the way pre-fix deletes left them: a vector row
    # whose shared_memories row is already gone.
    conn = sqlite3.connect(memory_db)
    cur = conn.cursor()
    cur.execute(
        "INSERT OR REPLACE INTO shared_history_vectors"
        " (rowid, dim, vector) VALUES (999999, 3, x'000000000000000000000000')"
    )
    conn.commit()
    conn.close()
    assert 999999 in _vector_rowids(memory_db)

    # Any source change flips the index signature and rebuilds.
    seed(memory_db, "shared_history", "dinner", "ramen downtown")
    retrieve_shared_history(
        memory_db,
        "ramen",
        excluded_categories=CONTEXT_CATEGORIES,
        char_budget=2000,
        embed_endpoint="http://embed.test",
        embed_fn=_fake_embed,
    )

    assert 999999 not in _vector_rowids(memory_db)
