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
