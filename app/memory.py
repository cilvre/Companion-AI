import json
import sqlite3
import requests

from app.config import LM_STUDIO_URL, LM_MODEL, MEMORY_DB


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
    conn = sqlite3.connect(MEMORY_DB)
    cur = conn.cursor()

    # Existing user memory table.
    #
    # Keep this structure intact so existing memories remain
    # compatible with the current database.
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS memories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            category TEXT NOT NULL,
            key TEXT NOT NULL,
            value TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(category, key)
        )
        """
    )

    # Ava canon.
    # We use a migration strategy to remove UNIQUE constraint and add status.
    cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='ava_memories'")
    if cur.fetchone():
        cur.execute("PRAGMA table_info(ava_memories)")
        columns = [col[1] for col in cur.fetchall()]
        if "status" not in columns:
            cur.execute("ALTER TABLE ava_memories RENAME TO ava_memories_old")
            cur.execute(
                """
                CREATE TABLE ava_memories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    category TEXT NOT NULL,
                    key TEXT NOT NULL,
                    value TEXT NOT NULL,
                    status TEXT DEFAULT 'APPROVED',
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            cur.execute(
                """
                INSERT INTO ava_memories (category, key, value, status, created_at, updated_at)
                SELECT category, key, value, 'APPROVED', created_at, updated_at
                FROM ava_memories_old
                """
            )
            cur.execute("DROP TABLE ava_memories_old")
    else:
        cur.execute(
            """
            CREATE TABLE ava_memories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                category TEXT NOT NULL,
                key TEXT NOT NULL,
                value TEXT NOT NULL,
                status TEXT DEFAULT 'APPROVED',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )

    # Actual shared history.
    # We use a migration strategy to remove UNIQUE constraint and add status.
    cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='shared_memories'")
    if cur.fetchone():
        cur.execute("PRAGMA table_info(shared_memories)")
        columns = [col[1] for col in cur.fetchall()]
        if "status" not in columns:
            cur.execute("ALTER TABLE shared_memories RENAME TO shared_memories_old")
            cur.execute(
                """
                CREATE TABLE shared_memories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    category TEXT NOT NULL,
                    key TEXT NOT NULL,
                    value TEXT NOT NULL,
                    status TEXT DEFAULT 'APPROVED',
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            cur.execute(
                """
                INSERT INTO shared_memories (category, key, value, status, created_at, updated_at)
                SELECT category, key, value, 'APPROVED', created_at, updated_at
                FROM shared_memories_old
                """
            )
            cur.execute("DROP TABLE shared_memories_old")
    else:
        cur.execute(
            """
            CREATE TABLE shared_memories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                category TEXT NOT NULL,
                key TEXT NOT NULL,
                value TEXT NOT NULL,
                status TEXT DEFAULT 'APPROVED',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )

    conn.commit()
    conn.close()

    seed_ava_memory()
    seed_shared_history()


# ============================================================
# Seed Ava canon
# ============================================================

def seed_ava_memory():
    conn = sqlite3.connect(MEMORY_DB)
    cur = conn.cursor()

    for category, key, value in AVA_SEED_MEMORIES:
        cur.execute(
            """
            INSERT OR IGNORE INTO ava_memories
            (category, key, value)
            VALUES (?, ?, ?)
            """,
            (category, key, value),
        )

    conn.commit()
    conn.close()


# ============================================================
# Seed shared history
# ============================================================

def seed_shared_history():
    conn = sqlite3.connect(MEMORY_DB)
    cur = conn.cursor()

    for category, key, value in SHARED_HISTORY_SEED:
        cur.execute(
            """
            INSERT OR IGNORE INTO shared_memories
            (category, key, value)
            VALUES (?, ?, ?)
            """,
            (category, key, value),
        )

    conn.commit()
    conn.close()


# ============================================================
# User memory
# ============================================================

def save_memory(category, key, value):
    conn = sqlite3.connect(MEMORY_DB)
    cur = conn.cursor()

    cur.execute(
        """
        SELECT value
        FROM memories
        WHERE category = ? AND key = ?
        """,
        (category, key),
    )

    existing = cur.fetchone()

    cur.execute(
        """
        INSERT INTO memories
        (category, key, value)
        VALUES (?, ?, ?)
        ON CONFLICT(category, key)
        DO UPDATE SET
            value = excluded.value,
            updated_at = CURRENT_TIMESTAMP
        """,
        (category, key, value),
    )

    conn.commit()
    conn.close()

    if existing is None:
        print(
            f"MEMORY SAVED: {category}/{key} = {value}"
        )

    elif existing[0] != value:
        print(
            f"MEMORY UPDATED: {category}/{key}"
        )
        print(
            f"  Old: {existing[0]}"
        )
        print(
            f"  New: {value}"
        )


def delete_memory(category, key):
    conn = sqlite3.connect(MEMORY_DB)
    cur = conn.cursor()

    cur.execute(
        """
        SELECT value
        FROM memories
        WHERE category = ? AND key = ?
        """,
        (category, key),
    )

    existing = cur.fetchone()

    cur.execute(
        """
        DELETE FROM memories
        WHERE category = ? AND key = ?
        """,
        (category, key),
    )

    deleted = cur.rowcount > 0

    conn.commit()
    conn.close()

    if deleted:
        print(
            f"MEMORY DELETED: {category}/{key}"
        )

    return deleted


def get_memories():
    conn = sqlite3.connect(MEMORY_DB)
    cur = conn.cursor()

    cur.execute(
        """
        SELECT category, key, value
        FROM memories
        ORDER BY category, key
        """
    )

    rows = cur.fetchall()

    conn.close()

    return rows


def format_memories():
    rows = get_memories()

    if not rows:
        return "None established."

    lines = []

    for category, key, value in rows:
        lines.append(
            f"- {category} / {key}: {value}"
        )

    return "\n".join(lines)


# ============================================================
# Ava memory
# ============================================================

def save_ava_memory(category, key, value, status='APPROVED'):
    conn = sqlite3.connect(MEMORY_DB)
    cur = conn.cursor()

    if status == 'APPROVED':
        # Mark existing approved records as superseded
        cur.execute(
            """
            UPDATE ava_memories
            SET status = 'SUPERSEDED', updated_at = CURRENT_TIMESTAMP
            WHERE category = ? AND key = ? AND status = 'APPROVED'
            """,
            (category, key),
        )

    cur.execute(
        """
        INSERT INTO ava_memories
        (category, key, value, status)
        VALUES (?, ?, ?, ?)
        """,
        (category, key, value, status),
    )

    conn.commit()
    conn.close()


def get_ava_memories():
    """Returns only currently APPROVED Ava canon."""
    conn = sqlite3.connect(MEMORY_DB)
    cur = conn.cursor()

    # Get the newest approved record for each category/key pair
    cur.execute(
        """
        SELECT category, key, value
        FROM ava_memories
        WHERE id IN (
            SELECT MAX(id)
            FROM ava_memories
            WHERE status = 'APPROVED'
            GROUP BY category, key
        )
        ORDER BY category, key
        """
    )

    rows = cur.fetchall()
    conn.close()
    return rows


def get_historical_ava_memories():
    """Returns SUPERSEDED Ava canon."""
    conn = sqlite3.connect(MEMORY_DB)
    cur = conn.cursor()

    cur.execute(
        """
        SELECT category, key, value
        FROM ava_memories
        WHERE status = 'SUPERSEDED'
        ORDER BY created_at DESC
        """
    )

    rows = cur.fetchall()
    conn.close()
    return rows


def get_pending_memory_records():
    """
    Return pending Ava-canon and shared-experience proposals with
    enough identity to operate on one exact database record.

    Tuple layout:
        (source, memory_id, category, key, value)
    """
    conn = sqlite3.connect(MEMORY_DB)
    cur = conn.cursor()

    cur.execute(
        """
        SELECT source, memory_id, category, key, value
        FROM (
            SELECT
                'ava' AS source,
                id AS memory_id,
                category,
                key,
                value,
                created_at
            FROM ava_memories
            WHERE status = 'PENDING'

            UNION ALL

            SELECT
                'shared' AS source,
                id AS memory_id,
                category,
                key,
                value,
                created_at
            FROM shared_memories
            WHERE status = 'PENDING'
        )
        ORDER BY created_at DESC
        """
    )

    rows = cur.fetchall()
    conn.close()
    return rows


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
    conn = sqlite3.connect(MEMORY_DB)
    cur = conn.cursor()

    if status == 'APPROVED':
        # For shared experiences, we typically don't supersede,
        # but we prevent duplicates.
        cur.execute(
            """
            SELECT id FROM shared_memories
            WHERE category = ? AND key = ? AND value = ? AND status = 'APPROVED'
            """,
            (category, key, value),
        )
        if cur.fetchone():
            conn.close()
            return

    cur.execute(
        """
        INSERT INTO shared_memories
        (category, key, value, status)
        VALUES (?, ?, ?, ?)
        """,
        (category, key, value, status),
    )

    conn.commit()
    conn.close()


def get_shared_memories():
    """Returns only APPROVED shared history."""
    conn = sqlite3.connect(MEMORY_DB)
    cur = conn.cursor()

    cur.execute(
        """
        SELECT category, key, value
        FROM shared_memories
        WHERE status = 'APPROVED'
        ORDER BY category, key
        """
    )

    rows = cur.fetchall()
    conn.close()
    return rows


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
    """
    Extract stable, explicit facts about the USER from their message.

    These are saved directly to USER MEMORY (memories table).

    The extractor must reject:
    - information about Ava
    - questions
    - guesses
    - implications
    - temporary moods
    - casual statements that should not persist
    - information inferred from context
    """

    prompt = f"""
You extract stable, explicit facts about the USER from their message.

Return ONLY a JSON array.

Each item must have:
{{
  "category": "preference|fact|bio|interest",
  "key": "short_identifier",
  "value": "concise factual statement"
}}

CRITICAL REJECTION RULES:
1. REJECT: any information about Ava.
2. REJECT: any questions.
3. REJECT: any guesses or implications.
4. REJECT: temporary moods ("I'm feeling sad today").
5. REJECT: casual statements that should not persist.
6. REJECT: information inferred from context that wasn't explicitly stated.
7. ONLY extract explicit, stable facts or preferences.

If there is nothing appropriate, return [].

USER MESSAGE:
{user_text}
"""

    payload = {
        "model": LM_MODEL,
        "messages": [
            {
                "role": "system",
                "content": (
                    "You are a precise JSON information extractor. "
                    "Return only valid JSON."
                ),
            },
            {
                "role": "user",
                "content": prompt,
            },
        ],
        "temperature": 0,
        "max_tokens": 500,
        "stream": False,
        "chat_template_kwargs": {
            "enable_thinking": False
        },
    }

    try:
        response = requests.post(
            LM_STUDIO_URL,
            json=payload,
            timeout=60,
        )
        response.raise_for_status()
        data = response.json()
        raw = (
            data.get("choices", [{}])[0]
            .get("message", {})
            .get("content", "")
        )
        if not raw:
            return

        raw = raw.strip()
        decoder = json.JSONDecoder()
        try:
            parsed, _ = decoder.raw_decode(raw)
        except json.JSONDecodeError:
            return

        if not isinstance(parsed, list):
            return

        for item in parsed:
            if not isinstance(item, dict):
                continue

            category = item.get("category")
            key = item.get("key")
            value = item.get("value")

            if not category or not key or not value:
                continue

            save_memory(category, key, value)

    except requests.RequestException as exc:
        print(f"WARNING: User memory extraction failed: {exc}")
    except (ValueError, TypeError) as exc:
        print(f"WARNING: Could not parse user memory: {exc}")

def extract_memories(user_text, ava_response):

    """
    Extract potential permanent facts about Ava's identity or events
    that actually occurred between Ava and the user.

    These are saved as PENDING and require explicit approval.
    """

    prompt = f"""
You extract potential permanent facts about Ava's identity or events that actually occurred between Ava and the user.

Return ONLY a JSON array.

Each item must have:
{{
  "category": "identity|personality|interest|preference|quirk|trait|project|event",
  "key": "short_identifier",
  "value": "concise factual statement"
}}

CRITICAL GROUNDING RULES:
1. REJECT: any future plans ("We should...", "I want to...").
2. REJECT: any hypotheticals ("What if we...", "Imagine if...").
3. REJECT: any imagined events, roleplay, jokes, or conversational improvisation.
4. REJECT: any statement where Ava says "I think I might" or "Maybe we could".
5. REJECT: any self-claimed facts about Ava that appear as conversational improvisation (e.g., Ava saying "I love hiking" during a chat does NOT make it a permanent fact).
6. REJECT: any shared experiences that are not grounded in actual evidence (e.g., Ava saying "Remember when we went hiking?" when no such event is established).
7. ONLY extract facts that are presented as established, completed, or inherent traits.
8. Shared experiences must be completed events that actually happened.

If there is nothing appropriate, return [].

USER MESSAGE:
{user_text}

AVA RESPONSE:
{ava_response}
"""

    payload = {
        "model": LM_MODEL,
        "messages": [
            {
                "role": "system",
                "content": (
                    "You are a precise JSON information extractor. "
                    "Return only valid JSON."
                ),
            },
            {
                "role": "user",
                "content": prompt,
            },
        ],
        "temperature": 0,
        "max_tokens": 500,
        "stream": False,
        "chat_template_kwargs": {
            "enable_thinking": False
        },
    }

    try:
        response = requests.post(
            LM_STUDIO_URL,
            json=payload,
            timeout=60,
        )
        response.raise_for_status()
        data = response.json()
        raw = (
            data.get("choices", [{}])[0]
            .get("message", {})
            .get("content", "")
        )
        if not raw:
            return

        raw = raw.strip()
        decoder = json.JSONDecoder()
        try:
            parsed, _ = decoder.raw_decode(raw)
        except json.JSONDecodeError:
            return

        if not isinstance(parsed, list):
            return

        for item in parsed:
            if not isinstance(item, dict):
                continue

            category = item.get("category")
            key = item.get("key")
            value = item.get("value")

            if not category or not key or not value:
                continue

            # Collision & Update Logic
            # 1. Deduplication: if identical to any APPROVED or PENDING, discard.
            conn = sqlite3.connect(MEMORY_DB)
            cur = conn.cursor()
            cur.execute(
                """
                SELECT id FROM ava_memories WHERE category = ? AND key = ? AND value = ? AND status IN ('APPROVED', 'PENDING')
                UNION ALL
                SELECT id FROM shared_memories WHERE category = ? AND key = ? AND value = ? AND status IN ('APPROVED', 'PENDING')
                """,
                (category, key, value, category, key, value),
            )
            if cur.fetchone():
                conn.close()
                continue

            # 2. Conflict/Update or New Proposal:
            # If it's Ava canon, we use save_ava_memory with status='PENDING'
            # If it's shared memory, we use save_shared_memory with status='PENDING'

            if category in ("identity", "personality", "interest", "preference", "quirk", "trait"):
                save_ava_memory(category, key, value, status='PENDING')
            else:
                save_shared_memory(category, key, value, status='PENDING')

            conn.close()

    except requests.RequestException as exc:
        print(f"WARNING: Candidate memory extraction failed: {exc}")
    except (ValueError, TypeError) as exc:
        print(f"WARNING: Could not parse candidate memory: {exc}")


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
