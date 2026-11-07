from dataclasses import dataclass
import json

import requests


VALID_USER_MEMORY_CATEGORIES = frozenset(
    {
        "preference",
        "fact",
        "bio",
        "interest",
    }
)

VALID_USER_MEMORY_ACTIONS = frozenset(
    {
        "save",
        "clarify",
    }
)


@dataclass(frozen=True)
class UserMemoryCandidate:
    action: str
    category: str
    key: str
    value: str
    evidence: str
    clarification_goal: str | None = None


def _parse_candidate(
    item,
    user_text,
) -> UserMemoryCandidate | None:
    if not isinstance(item, dict):
        return None

    action = item.get("action")
    category = item.get("category")
    key = item.get("key")
    value = item.get("value")
    evidence = item.get("evidence")
    clarification_goal = item.get(
        "clarification_goal"
    )

    values = (
        action,
        category,
        key,
        value,
        evidence,
    )

    if not all(
        isinstance(value, str)
        and value.strip()
        for value in values
    ):
        return None

    action = action.strip()
    category = category.strip()
    key = key.strip()
    value = value.strip()
    evidence = evidence.strip()

    if action not in VALID_USER_MEMORY_ACTIONS:
        return None

    if category not in VALID_USER_MEMORY_CATEGORIES:
        return None

    # Evidence must be copied verbatim from the user's own message.
    # If the model invents or paraphrases evidence, fail closed.
    if evidence not in user_text:
        return None

    if action == "clarify":
        if (
            not isinstance(
                clarification_goal,
                str,
            )
            or not clarification_goal.strip()
        ):
            return None

        clarification_goal = (
            clarification_goal.strip()
        )
    else:
        clarification_goal = None

    return UserMemoryCandidate(
        action=action,
        category=category,
        key=key,
        value=value,
        evidence=evidence,
        clarification_goal=clarification_goal,
    )


def analyze_user_memories(
    user_text,
    companion_display_name,
    lm_studio_url,
    lm_model,
    post,
):
    """
    Analyze a user message for durable memory candidates.

    This function does not write memory. It only returns validated
    structured candidates.
    """

    prompt = f"""
Analyze the USER MESSAGE for information that might belong in durable
memory about the USER.

Return ONLY a JSON array.

Every item must have:
{{
  "action": "save|clarify",
  "category": "preference|fact|bio|interest",
  "key": "short_identifier",
  "value": "concise proposed memory",
  "evidence": "exact verbatim substring from USER MESSAGE",
  "clarification_goal": null
}}

For action "clarify", clarification_goal must instead be a concise
description of exactly what needs to be confirmed.

IMPORTANT DEFINITIONS:

SAVE:
The user's message explicitly establishes a durable, useful fact about
the USER. No inference or follow-up is required.

CLARIFY:
The user's message makes a potentially useful durable fact plausible,
but does NOT actually establish the stronger fact. One natural,
specific follow-up could confirm or reject it.

REJECT:
Do not return an item at all.

CRITICAL RULES:

1. USER means the person who wrote USER MESSAGE.
2. {companion_display_name} is the person the USER is addressing.
3. In the user's unquoted speech, "I", "me", "my", and "mine" refer to
   the USER.
4. In the user's unquoted speech, "you" and "your" refer to
   {companion_display_name}.
5. NEVER turn a question about {companion_display_name} into a memory
   about the USER.
6. NEVER save temporary test data, debugging data, session-only facts,
   temporary moods, transient states, or throwaway context.
7. NEVER infer a stronger preference than the USER actually stated.
8. Evidence must be copied EXACTLY from USER MESSAGE. Do not paraphrase
   it and do not include surrounding quote marks.
9. A SAVE candidate must be directly supported by its evidence.
10. A CLARIFY candidate may be stronger than the evidence, but the
    evidence must make that clarification genuinely relevant.
11. If a fact would not be useful in future conversations, reject it.
12. When uncertain, reject rather than guess.
13. Return at most ONE clarification candidate per message.

EXAMPLES:

USER MESSAGE:
"My favorite color is green."

VALID:
[
  {{
    "action": "save",
    "category": "preference",
    "key": "favorite_color",
    "value": "green",
    "evidence": "My favorite color is green.",
    "clarification_goal": null
  }}
]

USER MESSAGE:
"Oh, I do like green quite a bit."

VALID:
[
  {{
    "action": "clarify",
    "category": "preference",
    "key": "favorite_color",
    "value": "green",
    "evidence": "I do like green quite a bit",
    "clarification_goal": "determine whether green is the user's favorite color"
  }}
]

USER MESSAGE:
"Do you like smiling?"

VALID:
[]

USER MESSAGE:
"My microphone test number is 42."

VALID:
[]

USER MESSAGE:
"I'm tired today."

VALID:
[]

USER MESSAGE:
"I've used Linux as my main operating system for fifteen years."

VALID:
[
  {{
    "action": "save",
    "category": "fact",
    "key": "primary_operating_system",
    "value": "has used Linux as their main operating system for fifteen years",
    "evidence": "I've used Linux as my main operating system for fifteen years.",
    "clarification_goal": null
  }}
]

USER MESSAGE:
{user_text}
"""

    payload = {
        "model": lm_model,
        "messages": [
            {
                "role": "system",
                "content": (
                    "You are a conservative durable-memory analyzer. "
                    "Return only valid JSON."
                ),
            },
            {
                "role": "user",
                "content": prompt,
            },
        ],
        "temperature": 0,
        "max_tokens": 700,
        "stream": False,
        "reasoning_effort": "none",

        "chat_template_kwargs": {
            "enable_thinking": False,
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
            .strip()
        )

        if not raw:
            return ()

        decoder = json.JSONDecoder()

        try:
            parsed, _ = decoder.raw_decode(raw)
        except json.JSONDecodeError:
            return ()

        if not isinstance(parsed, list):
            return ()

        candidates = []

        for item in parsed:
            candidate = _parse_candidate(
                item,
                user_text,
            )

            if candidate is not None:
                candidates.append(candidate)

        # Never let the model turn one utterance into a questionnaire.
        clarification_seen = False
        filtered = []

        for candidate in candidates:
            if candidate.action == "clarify":
                if clarification_seen:
                    continue

                clarification_seen = True

            filtered.append(candidate)

        return tuple(filtered)

    except requests.RequestException as exc:
        print(
            "WARNING: User memory analysis failed: "
            f"{exc}"
        )
        return ()

    except (ValueError, TypeError) as exc:
        print(
            "WARNING: Could not parse user memory analysis: "
            f"{exc}"
        )
        return ()
