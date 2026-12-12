"""
Retrieval-based recall for shared history.

Shared history is the largest and most episodic memory section. The
always-injected core (newest rows under a small budget) keeps recent
context reliable; this module adds the depth that budget cannot carry:
rows ranked against the current user message with SQLite FTS5 bm25,
injected only when they match.

Design constraints:

- Read-only with respect to memory content. Retrieval never writes to
    shared_memories; it maintains a derived search index only.
- The index is derived state, rebuilt whenever the source table
    changes (MAX(id)/COUNT drift). A rebuild is O(active rows), which
    is the intended scale (hundreds of rows).
- FTS5 is optional. When the SQLite build lacks it, scoring falls back
    to deterministic Python token overlap so behavior degrades in
    quality only, never in availability.
- Query text is tokenized defensively: only word characters survive,
    so user input can never inject FTS5 query syntax.
"""

import re
import sqlite3


_TOKEN_PATTERN = re.compile(r"[a-z0-9]+")

_STOPWORDS = frozenset(
    {
        "a", "about", "am", "an", "and", "are", "as", "at", "be",
        "been", "but", "by", "can", "did", "do", "does", "during",
        "for",
        "from", "get", "got", "had", "has", "have", "he", "her",
        "here", "him", "his", "how", "i", "if", "in", "is", "it",
        "its", "just", "like", "me", "my", "no", "not", "of", "on",
        "or", "our", "so", "some", "she", "than", "that", "the",
        "their", "them", "then", "there", "these", "they", "this",
        "to", "too", "up", "us", "was", "we", "were", "what",
        "when", "where", "which", "who", "why", "will", "with",
        "you", "your",
    }
)

_MAX_QUERY_TERMS = 8


def tokenize(text):
    """
    Lowercase word tokens with stopwords removed.

    Returns an ordered, de-duplicated token list. Empty input or
    stopword-only input yields an empty list, which callers treat as
    "no retrieval signal".
    """

    if not isinstance(text, str):
        return []

    seen = []
    seen_set = set()

    for token in _TOKEN_PATTERN.findall(text.lower()):
        if len(token) < 3 or token in _STOPWORDS:
            continue

        if token not in seen_set:
            seen_set.add(token)
            seen.append(token)

    return seen[:_MAX_QUERY_TERMS]


def _active_history_rows(memory_db, excluded_categories):
    """
    Active shared-history rows, newest-wins per (category, key).

    Newest-wins mirrors memory_shared._fetch_shared_newest_first so
    retrieval can never surface a value the canon path has superseded.
    """

    conn = sqlite3.connect(memory_db)
    cur = conn.cursor()

    cur.execute(
        """
        SELECT id, category, key, value
        FROM shared_memories
        WHERE id IN (
            SELECT MAX(id)
            FROM shared_memories
            WHERE status IN ('APPROVED', 'PENDING')
            GROUP BY category, key
        )
        ORDER BY id DESC
        """
    )

    rows = cur.fetchall()
    conn.close()

    return [
        row
        for row in rows
        if row[1] not in excluded_categories
    ]


def _source_signature(memory_db):
    conn = sqlite3.connect(memory_db)
    cur = conn.cursor()

    cur.execute(
        """
        SELECT COALESCE(MAX(id), 0), COUNT(*)
        FROM shared_memories
        """
    )

    signature = cur.fetchone()
    conn.close()

    return signature


def _index_signature(memory_db):
    conn = sqlite3.connect(memory_db)
    cur = conn.cursor()

    try:
        cur.execute(
            "SELECT max_id, row_count FROM retrieval_index_meta "
            "WHERE name = 'shared_history'"
        )
        row = cur.fetchone()
    except sqlite3.OperationalError:
        row = None

    conn.close()

    return row


def _rebuild_index(memory_db, rows):
    conn = sqlite3.connect(memory_db)
    cur = conn.cursor()

    try:
        cur.execute(
            "CREATE TABLE IF NOT EXISTS retrieval_index_meta ("
            "name TEXT PRIMARY KEY, "
            "max_id INTEGER NOT NULL, "
            "row_count INTEGER NOT NULL)"
        )

        cur.execute(
            "CREATE VIRTUAL TABLE IF NOT EXISTS "
            "shared_history_fts USING fts5("
            "category, key, value, "
            "content='', contentless_delete=1)"
        )

        cur.execute("DELETE FROM shared_history_fts")

        for row_id, category, key, value in rows:
            cur.execute(
                "INSERT INTO shared_history_fts "
                "(rowid, category, key, value) "
                "VALUES (?, ?, ?, ?)",
                (row_id, category, key, value),
            )

        max_id = rows[0][0] if rows else 0

        cur.execute(
            "INSERT OR REPLACE INTO retrieval_index_meta "
            "(name, max_id, row_count) VALUES (?, ?, ?)",
            ("shared_history", max_id, len(rows)),
        )

        conn.commit()
        available = True

    except sqlite3.OperationalError:
        # No FTS5 in this SQLite build; callers use the fallback.
        available = False

    finally:
        conn.close()

    return available


def _fts_ranked(memory_db, terms):
    """
    Row ids ranked by bm25 over the FTS index.

    Terms are OR-joined and each is quoted, so ranking prefers rows
    matching more query terms without exposing FTS5 syntax to input.
    """

    match = " OR ".join(f'"{term}"' for term in terms)

    conn = sqlite3.connect(memory_db)
    cur = conn.cursor()

    try:
        cur.execute(
            """
            SELECT rowid
            FROM shared_history_fts
            WHERE shared_history_fts MATCH ?
            ORDER BY bm25(shared_history_fts)
            """,
            (match,),
        )

        ranked = [row[0] for row in cur.fetchall()]

    finally:
        conn.close()

    return ranked


def _fallback_ranked(rows, terms):
    """
    Deterministic token-overlap scoring when FTS5 is unavailable.

    Score is matched-term count with a small bonus for matches in the
    key (keys are curated labels, so a key hit is stronger). Ties
    break toward newer rows, matching the core section's recency bias.
    """

    scored = []

    for position, (row_id, category, key, value) in enumerate(rows):
        key_tokens = set(tokenize(key))
        value_tokens = set(tokenize(value))

        score = 0

        for term in terms:
            if term in key_tokens:
                score += 2
            elif term in value_tokens:
                score += 1

        if score > 0:
            scored.append((score, -position, row_id))

    scored.sort(reverse=True)

    return [row_id for _, _, row_id in scored]


def retrieve_shared_history(
    memory_db,
    query,
    *,
    excluded_categories,
    char_budget,
    exclude_keys=(),
):
    """
    Shared-history rows relevant to the query, under a char budget.

    Returns rows as (category, key, value) tuples ranked by relevance,
    newest-first within equal relevance. Rows whose (category, key)
    appear in exclude_keys are skipped so retrieved depth never
    duplicates the always-injected core. An empty or stopword-only
    query returns no rows: no signal, no injection.
    """

    if char_budget is None or char_budget <= 0:
        return []

    terms = tokenize(query)

    if not terms:
        return []

    rows = _active_history_rows(
        memory_db,
        excluded_categories,
    )

    if not rows:
        return []

    rows_by_id = {row[0]: row for row in rows}

    if _index_signature(memory_db) != _source_signature(memory_db):
        _rebuild_index(memory_db, rows)

    try:
        ranked_ids = _fts_ranked(memory_db, terms)
    except sqlite3.OperationalError:
        ranked_ids = _fallback_ranked(rows, terms)

    excluded = set(exclude_keys)

    ordered_ids = [
        row_id
        for row_id in ranked_ids
        if row_id in rows_by_id
        and (rows_by_id[row_id][1], rows_by_id[row_id][2])
        not in excluded
    ]

    kept = []
    used = 0

    for row_id in ordered_ids:
        _, category, key, value = rows_by_id[row_id]

        cost = len(category) + len(key) + len(value) + 6

        if used + cost > char_budget and kept:
            break

        kept.append((category, key, value))
        used += cost

    return kept
