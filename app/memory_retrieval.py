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
- Semantic scoring is optional. When an embedding endpoint is
    configured, row vectors are embedded incrementally (new rows
    only) into a side table and blended with the lexical ranking via
    reciprocal rank fusion. Any embedding failure leaves the lexical
    ranking untouched.
"""

import re
import sqlite3
import struct

from app.memory_embedding import (
    cosine,
    embed_texts,
)


# Cosines below this are conversational noise, not recall. Measured on
# Qwen3-Embedding-0.6B: related pairs ~0.6+, unrelated pairs ~0.2-0.35.
MEMORY_EMBED_MIN_COSINE = 0.45

# Reciprocal rank fusion constant; standard value for small
# candidate pools.
_RRF_K = 60

_EMBED_BATCH_SIZE = 32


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

        _prune_orphan_vectors(cur)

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


def _load_vectors(memory_db):
    """
    Row id -> vector map from the side table.

    The table is derived, incremental state: shared_memories rows are
    immutable (supersede = new row), so a stored vector never goes
    stale for its row id. Rows that leave the active set simply stop
    being scored; the table is never a source of truth.
    """

    conn = sqlite3.connect(memory_db)
    cur = conn.cursor()

    vectors = {}

    try:
        cur.execute(
            "SELECT rowid, dim, vector FROM shared_history_vectors"
        )

        for row_id, dim, blob in cur.fetchall():
            if isinstance(blob, bytes):
                components = list(struct.unpack(f"{dim}f", blob))

                if components:
                    vectors[row_id] = components

    except sqlite3.OperationalError:
        vectors = {}

    finally:
        conn.close()

    return vectors


def delete_vectors_for_rows(memory_db, row_ids):
    """Drop cached embeddings for deleted shared_memories row ids.

    Vectors are keyed by the shared_memories rowid; delete paths must
    call this so a deleted memory's embedding stops influencing
    similarity search (backlog item 7). Missing table or rows are
    no-ops, matching _load_vectors/_store_vectors tolerance.
    """
    if not row_ids:
        return

    conn = sqlite3.connect(memory_db)
    cur = conn.cursor()

    try:
        cur.executemany(
            "DELETE FROM shared_history_vectors WHERE rowid = ?",
            [(row_id,) for row_id in row_ids],
        )
        conn.commit()
    except sqlite3.OperationalError:
        pass
    finally:
        conn.close()


def _prune_orphan_vectors(cur):
    """Delete vectors whose shared_memories row no longer exists.

    Runs inside the index rebuild so pre-existing orphans (from
    deletes before this fix) self-heal at next rebuild.
    """
    try:
        cur.execute(
            "DELETE FROM shared_history_vectors "
            "WHERE rowid NOT IN (SELECT id FROM shared_memories)"
        )
    except sqlite3.OperationalError:
        pass


def _store_vectors(memory_db, pairs):
    if not pairs:
        return

    conn = sqlite3.connect(memory_db)
    cur = conn.cursor()

    try:
        cur.execute(
            "CREATE TABLE IF NOT EXISTS shared_history_vectors ("
            "rowid INTEGER PRIMARY KEY, "
            "dim INTEGER NOT NULL, "
            "vector BLOB NOT NULL)"
        )

        for row_id, vector in pairs:
            cur.execute(
                "INSERT OR REPLACE INTO shared_history_vectors "
                "(rowid, dim, vector) VALUES (?, ?, ?)",
                (
                    row_id,
                    len(vector),
                    struct.pack(f"{len(vector)}f", *vector),
                ),
            )

        conn.commit()

    except sqlite3.OperationalError:
        pass

    finally:
        conn.close()


def _semantic_ranked(
    memory_db,
    rows,
    query,
    *,
    embed_endpoint,
    embed_fn,
):
    """
    Row ids ranked by cosine similarity to the query, threshold-gated.

    Returns an empty list when embeddings are disabled or any part of
    the embedding path fails; the caller then relies on lexical
    ranking alone.
    """

    if not embed_endpoint:
        return []

    vectors = _load_vectors(memory_db)

    missing = [row for row in rows if row[0] not in vectors]

    if missing:
        texts = [
            f"{key}: {value}"
            for _, _, key, value in missing
        ]

        for start in range(0, len(texts), _EMBED_BATCH_SIZE):
            batch = texts[start : start + _EMBED_BATCH_SIZE]
            batch_rows = missing[start : start + _EMBED_BATCH_SIZE]

            embedded = embed_fn(
                batch,
                embed_endpoint,
                timeout_seconds=60.0,
            )

            if embedded is None:
                break

            _store_vectors(
                memory_db,
                [
                    (row[0], vector)
                    for row, vector in zip(batch_rows, embedded)
                ],
            )

            for row, vector in zip(batch_rows, embedded):
                vectors[row[0]] = vector

    query_vector = embed_fn(
        [query],
        embed_endpoint,
        timeout_seconds=10.0,
    )

    if not query_vector:
        return []

    scored = []

    for row_id, _, _, _ in rows:
        vector = vectors.get(row_id)

        if vector is None:
            continue

        similarity = cosine(query_vector[0], vector)

        if (
            similarity is not None
            and similarity >= MEMORY_EMBED_MIN_COSINE
        ):
            scored.append((similarity, row_id))

    scored.sort(reverse=True)

    return [row_id for _, row_id in scored]


def _fuse_rankings(lexical_ids, semantic_ids, rows):
    """
    Reciprocal rank fusion of the lexical and semantic rankings.

    A row earns 1/(K + rank) from each ranking it appears in, so a
    row ranked well by both scorers outranks a row ranked well by
    only one. Rows in neither ranking are not candidates. Ties break
    toward newer rows.
    """

    scores = {}

    for rank, row_id in enumerate(lexical_ids):
        scores[row_id] = scores.get(row_id, 0.0) + 1.0 / (
            _RRF_K + rank + 1
        )

    for rank, row_id in enumerate(semantic_ids):
        scores[row_id] = scores.get(row_id, 0.0) + 1.0 / (
            _RRF_K + rank + 1
        )

    recency = {row[0]: -position for position, row in enumerate(rows)}

    return sorted(
        scores,
        key=lambda row_id: (scores[row_id], recency.get(row_id, 0)),
        reverse=True,
    )


def retrieve_shared_history(
    memory_db,
    query,
    *,
    excluded_categories,
    char_budget,
    exclude_keys=(),
    embed_endpoint=None,
    embed_fn=None,
):
    """
    Shared-history rows relevant to the query, under a char budget.

    Returns rows as (category, key, value) tuples ranked by relevance,
    newest-first within equal relevance. Rows whose (category, key)
    appear in exclude_keys are skipped so retrieved depth never
    duplicates the always-injected core. An empty or stopword-only
    query returns no rows: no signal, no injection.

    When embed_endpoint is set, semantic ranking is fused with the
    lexical ranking; embedding failures silently reduce to lexical
    ranking. embed_fn is injectable for tests and defaults to the
    HTTP client.
    """

    if embed_fn is None:
        embed_fn = embed_texts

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
        lexical_ids = _fts_ranked(memory_db, terms)
    except sqlite3.OperationalError:
        lexical_ids = _fallback_ranked(rows, terms)

    semantic_ids = _semantic_ranked(
        memory_db,
        rows,
        query,
        embed_endpoint=embed_endpoint,
        embed_fn=embed_fn,
    )

    ranked_ids = _fuse_rankings(lexical_ids, semantic_ids, rows)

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
