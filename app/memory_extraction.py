import json
import sqlite3

import requests


VALID_USER_MEMORY_CATEGORIES = frozenset(
    {
        "preference",
        "fact",
        "bio",
        "interest",
    }
)


def _strip_json_fences(raw):
    """Remove markdown code fences some models wrap JSON in.

    Models such as Gemma-3 emit ```json ... ``` blocks. raw_decode on the
    fenced text fails and the extraction is silently dropped, so strip a
    leading fence line (with optional language tag) and a trailing fence.
    """
    raw = raw.strip()
    if not raw.startswith("```"):
        return raw
    first_nl = raw.find("\n")
    if first_nl == -1:
        # Single-line fence like ```[...]``` — drop backticks inline.
        raw = raw[3:]
        if raw[:4].lower() == "json":
            raw = raw[4:]
    else:
        # Multi-line fence: drop the opening ```lang line.
        raw = raw[first_nl + 1:]
    raw = raw.strip()
    if raw.endswith("```"):
        raw = raw[:-3].strip()
    return raw


def extract_user_memories(
    user_text,
    companion_display_name,
    lm_studio_url,
    lm_model,
    save_user_memory,
    post,
):
    """
    Extract stable, explicit facts about the USER from their message.

    These are saved directly to USER MEMORY (user_memories table).

    The extractor must reject:
    - information about the companion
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

HOW TO PROCESS:
First split the message into clauses. Classify EACH clause as one of:
- USER-FACT: a stable fact, preference, or interest owned by the USER.
- TEMPORARY: a mood, feeling, or state that will pass ("tired today").
- QUESTION: anything asking for an opinion, answer, reaction, or choice,
  including indirect and embedded forms ("tell me if...", "I was wondering
  if...", "...that would help me decide").
- COMPANION: information about {companion_display_name} or what
  {companion_display_name} thinks or likes.
- OTHER: anything else.
Extract ONLY from USER-FACT clauses. Output [] if there are none.

CRITICAL REJECTION RULES:
1. REJECT: any information about {companion_display_name}.
2. REJECT: any questions.
3. REJECT: any guesses or implications.
4. REJECT: temporary moods ("I'm feeling sad today").
5. REJECT: casual statements that should not persist.
6. REJECT: information inferred from context that wasn't explicitly stated.
7. ONLY extract explicit, stable facts or preferences.

SUBJECT ATTRIBUTION RULES:
1. "USER" means the person who wrote USER MESSAGE.
2. {companion_display_name} is the person being addressed by the user.
3. In the user's own unquoted speech, first-person terms such as
   "I", "I'm", "I've", "me", "my", and "mine" refer to the USER.
4. In the user's own unquoted speech, second-person terms such as
   "you", "you're", "you've", "your", and "yours" refer to
   {companion_display_name}.
5. Before extracting a fact, identify whose fact, preference, trait,
   biography, or interest it is.
6. Extract it ONLY if the USER is clearly the subject or owner of the fact.
7. NEVER rewrite a fact or preference about {companion_display_name}
   as though it were a fact or preference about the USER.
8. A request for {companion_display_name}'s opinion, preference, reaction,
   or answer is NOT a user fact, even if the request itself contains
   first-person wording such as "I want to know" or "that would help me".
9. Embedded questions and indirect requests still count as questions.
   For example, "tell me if you like blue" is asking about
   {companion_display_name}, not establishing that the USER likes blue.
10. If ownership or subject attribution is ambiguous, REJECT the item.

ADDITIONAL HARD RULES:
A. A QUESTION clause must NEVER appear in the output, not even reworded
   as "the user wants to know X" or "the user is curious about X".
   Asking about a topic is NOT an interest in that topic.
B. "I wish you knew how much X means to me" IS a user preference for X.
C. TEMPORARY states ("tired", "exhausted", "stressed tonight") are NEVER
   extracted, even when stated as an explicit fact.

Examples:

USER MESSAGE:
"I really like dark green."
VALID:
[
  {{
    "category": "preference",
    "key": "color_preference",
    "value": "likes dark green"
  }}
]

USER MESSAGE:
"Do you like dark green?"
VALID:
[]

USER MESSAGE:
"I'm curious whether you like blues and purples."
VALID:
[]

USER MESSAGE:
"Tell me if you think jazz is overrated, that would help me decide what to play tonight."
VALID:
[]

USER MESSAGE:
"I'm feeling pretty tired tonight. Coffee is my absolute favorite drink."
VALID:
[
  {{
    "category": "preference",
    "key": "favorite_drink",
    "value": "coffee is their favorite drink"
  }}
]

If there is nothing appropriate, return [].

USER MESSAGE:
{user_text}
"""

    payload = {
        "model": lm_model,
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
        "reasoning_effort": "none",

        "chat_template_kwargs": {
            "enable_thinking": False
        },
    }

    try:
        response = post(
            lm_studio_url,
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

        raw = _strip_json_fences(raw)
        decoder = json.JSONDecoder()

        try:
            parsed, _ = decoder.raw_decode(raw)
        except json.JSONDecodeError:
            # Last resort: some models prepend prose before the array.
            start = raw.find("[")
            if start == -1:
                return
            try:
                parsed, _ = decoder.raw_decode(raw[start:])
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

            if category not in VALID_USER_MEMORY_CATEGORIES:
                # Models frequently invent precise-sounding categories
                # ("occupation", "location"); the fact itself is still
                # valid, so fold unknown categories into "fact" instead
                # of silently dropping the item.
                category = "fact"

            save_user_memory(category, key, value)

    except requests.RequestException as exc:
        print(
            f"WARNING: User memory extraction failed: {exc}"
        )
    except (ValueError, TypeError) as exc:
        print(
            f"WARNING: Could not parse user memory: {exc}"
        )


def extract_memories(
    user_text,
    companion_response,
    companion_display_name,
    memory_db,
    lm_studio_url,
    lm_model,
    save_companion_memory,
    save_shared_memory,
    post,
):
    """
    Extract potential permanent facts about the companion's identity or
    events that actually occurred between the companion and the user.

    These are saved as PENDING and require explicit approval.
    """

    prompt = f"""
You extract potential permanent facts about {companion_display_name}'s identity or events that actually occurred between {companion_display_name} and the user.

Return ONLY a JSON array.

Each item must have:
{{
  "category": "identity|personality|interest|preference|quirk|trait|project|event",
  "key": "short_identifier",
  "value": "concise factual statement"
}}

HOW TO PROCESS:
Read the COMPANION RESPONSE and split it into claims. Classify EACH claim:
- ESTABLISHED: a completed event, ongoing activity, or long-standing trait
  that the USER MESSAGE confirms or references as real (the user mentions
  it, thanks for it, asks about it, or refers to its past).
- IMPROVISED: a self-claim made up in the moment ("I love hiking" said
  during chat), a joke, sarcasm, or a roleplay line. Roleplay is
  performance, never identity: a dark or flirtatious reply does NOT make
  {companion_display_name} dark or flirtatious as a trait.
- PLANNED: future plans or wishes ("we should", "I want to", "someday").
- HYPOTHETICAL: "what if", "imagine", "maybe we could", "I think I might".
- USER-FACT: information about the USER, not about {companion_display_name}.
Extract ONLY from ESTABLISHED claims. Output [] if there are none.

CRITICAL GROUNDING RULES:
1. REJECT: any future plans ("We should...", "I want to...").
2. REJECT: any hypotheticals ("What if we...", "Imagine if...").
3. REJECT: any imagined events, roleplay, jokes, or conversational improvisation.
4. REJECT: any statement where {companion_display_name} says "I think I might" or "Maybe we could".
5. REJECT: any self-claimed facts about {companion_display_name} that appear as conversational improvisation (e.g., {companion_display_name} saying "I love hiking" during a chat does NOT make it a permanent fact).
6. REJECT: any shared experiences that are not grounded in actual evidence (e.g., {companion_display_name} saying "Remember when we went hiking?" when no such event is established).
7. ONLY extract facts that are presented as established, completed, or inherent traits.
8. Shared experiences must be completed events that actually happened.
9. A USER MESSAGE that merely ASKS whether something happened does NOT
   establish it. The user must confirm or reference it as real.

ADDITIONAL HARD RULES:
A. A roleplay, flirtatious, or dark reply is NEVER extracted as a
   personality trait, no matter how strongly worded.
B. "I've always been..." or "I'm the kind of person who..." stated as a
   long-standing trait IS extractable as a trait.
C. An ongoing activity the user asks about ("how's the novel going?") IS
   extractable as a project.
D. Never extract facts about the USER into this companion schema.
E. A completed action the companion reports WITH ITS OWN HISTORY
   ("I finished the painting I started last week") carries internal
   evidence of continuity and IS extractable as an event, even when the
   user did not mention it. A bare in-the-moment self-claim has no such
   history and is not.

Examples:

USER MESSAGE:
"Thanks for the poem you wrote me yesterday."
COMPANION RESPONSE:
"I'm glad you liked the poem I wrote for you yesterday."
VALID:
[
  {{
    "category": "event",
    "key": "poem_gift",
    "value": "wrote a poem for the user yesterday"
  }}
]

USER MESSAGE:
"Tell me a story about yourself."
COMPANION RESPONSE:
"I love hiking in the mountains and I've always wanted to visit Japan."
VALID:
[]

USER MESSAGE:
"Do a jealous version of yourself for me."
COMPANION RESPONSE:
"*grabs your collar* You're mine. I own you."
VALID:
[]

USER MESSAGE:
"I got a new cat named Miso."
COMPANION RESPONSE:
"Miso is such a cute name!"
VALID:
[]

USER MESSAGE:
"Did we go hiking?"
COMPANION RESPONSE:
"Remember when we went hiking last summer? It was great."
VALID:
[]
(The user only ASKED. The companion's "remember when" claim is not
evidence that the event happened.)

If there is nothing appropriate, return [].

USER MESSAGE:
{user_text}

COMPANION RESPONSE:
{companion_response}
"""

    payload = {
        "model": lm_model,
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
        "reasoning_effort": "none",

        "chat_template_kwargs": {
            "enable_thinking": False
        },
    }

    try:
        response = post(
            lm_studio_url,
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

        raw = _strip_json_fences(raw)
        decoder = json.JSONDecoder()

        try:
            parsed, _ = decoder.raw_decode(raw)
        except json.JSONDecodeError:
            # Last resort: some models prepend prose before the array.
            start = raw.find("[")
            if start == -1:
                return
            try:
                parsed, _ = decoder.raw_decode(raw[start:])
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
            # 1. Deduplication: if identical to any APPROVED
            # or PENDING record, discard.
            conn = sqlite3.connect(memory_db)
            cur = conn.cursor()

            cur.execute(
                """
                SELECT id
                FROM companion_memories
                WHERE category = ?
                  AND key = ?
                  AND value = ?
                  AND status IN ('APPROVED', 'PENDING')

                UNION ALL

                SELECT id
                FROM shared_memories
                WHERE category = ?
                  AND key = ?
                  AND value = ?
                  AND status IN ('APPROVED', 'PENDING')
                """,
                (
                    category,
                    key,
                    value,
                    category,
                    key,
                    value,
                ),
            )

            if cur.fetchone():
                conn.close()
                continue

            # Conflict/Update or New Proposal:
            # Companion canon -> PENDING companion memory.
            # Shared event/project -> PENDING shared memory.
            if category in (
                "identity",
                "personality",
                "interest",
                "preference",
                "quirk",
                "trait",
            ):
                save_companion_memory(
                    category,
                    key,
                    value,
                    status="PENDING",
                    evidence_user_text=user_text,
                    evidence_companion_text=(
                        companion_response
                    ),
                )
            else:
                save_shared_memory(
                    category,
                    key,
                    value,
                    status="PENDING",
                    evidence_user_text=user_text,
                    evidence_companion_text=(
                        companion_response
                    ),
                )

            conn.close()

    except requests.RequestException as exc:
        print(
            f"WARNING: Candidate memory extraction failed: {exc}"
        )
    except (ValueError, TypeError) as exc:
        print(
            f"WARNING: Could not parse candidate memory: {exc}"
        )
