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
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS ava_memories (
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

    # Actual shared history.
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS shared_memories (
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

def save_ava_memory(category, key, value):
    conn = sqlite3.connect(MEMORY_DB)
    cur = conn.cursor()

    cur.execute(
        """
        INSERT INTO ava_memories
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


def get_ava_memories():
    conn = sqlite3.connect(MEMORY_DB)
    cur = conn.cursor()

    cur.execute(
        """
        SELECT category, key, value
        FROM ava_memories
        ORDER BY category, key
        """
    )

    rows = cur.fetchall()

    conn.close()

    return rows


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


# ============================================================
# Shared history
# ============================================================

def save_shared_memory(category, key, value):
    conn = sqlite3.connect(MEMORY_DB)
    cur = conn.cursor()

    cur.execute(
        """
        INSERT INTO shared_memories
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


def get_shared_memories():
    conn = sqlite3.connect(MEMORY_DB)
    cur = conn.cursor()

    cur.execute(
        """
        SELECT category, key, value
        FROM shared_memories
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


# ============================================================
# User memory extraction
# ============================================================

def extract_memories(user_text):
    """
    Extract stable, explicit information about the USER.

    This does not create Ava canon.
    """

    prompt = """
You extract long-term facts about the USER from the user's message.

Return ONLY a JSON array.

Each item must have:

{
  "category": "preference|interest|fact|person|pet|plan",
  "key": "short_identifier",
  "value": "concise factual statement"
}

Only extract information that is:
- explicitly stated by the user
- likely to remain useful beyond this conversation
- about the user

Use stable, canonical keys.

For food preferences, use these keys only:
- favorite_food
- disliked_food

Do not create keys such as:
- food_preference
- likes_food
- preferred_food
- favorite_dish
- food_likes
- food_dislikes

If the user explicitly states a favorite food, use favorite_food.

If the user explicitly states that they dislike a food, use disliked_food.

Do not infer that liking one food means disliking another.

Do not infer a favorite food from saying that they like or enjoy a food.

Do not create a favorite_food memory unless the user explicitly identifies something as a favorite.

Do not create a disliked_food memory unless the user explicitly says they dislike, hate, or otherwise do not want a food.

If the user corrects or changes an existing preference, record the new value using the existing canonical key.

Do NOT extract:
- temporary moods
- casual statements
- questions
- instructions
- information about Ava
- guesses
- implications
- invented details
- preferences inferred from context
- duplicate or synonymous keys for the same preference

If there is nothing appropriate, return [].

USER MESSAGE:
""" + user_text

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

            if key.strip() in (
                "favorite_food",
                "disliked_food",
            ):
                category = "preference"

            save_memory(
                category.strip(),
                key.strip(),
                value.strip(),
            )

    except requests.RequestException as exc:
        print(
            f"WARNING: Memory extraction failed: {exc}"
        )

    except (ValueError, TypeError) as exc:
        print(
            f"WARNING: Could not parse extracted memory: {exc}"
        )


# ============================================================
# Explicit memory commands
# ============================================================

def process_memory_command(user_text):

    text = user_text.lower().strip()

    if not (
        text.startswith("forget ")
        or text.startswith("forget that ")
        or text.startswith("forget my ")
    ):
        return False

    if "favorite food" in text:

        delete_memory(
            "preference",
            "favorite_food",
        )

        return True

    if "favorite color" in text:

        delete_memory(
            "preference",
            "favorite_color",
        )

        return True

    return False
