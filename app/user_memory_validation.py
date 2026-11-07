import json

import requests

from app.user_memory_analysis import (
    UserMemoryCandidate,
)


VALID_VALIDATION_RESULTS = frozenset(
    {
        "accept",
        "reject",
    }
)


def validate_user_memory_candidate(
    candidate,
    user_text,
    companion_display_name,
    lm_studio_url,
    lm_model,
    post,
) -> bool:
    """
    Independently verify that a proposed user-memory candidate has the
    semantic strength claimed by its action.

    The analyzer proposes. This validator can only accept or reject.
    It cannot create or strengthen a memory.
    """

    if not isinstance(
        candidate,
        UserMemoryCandidate,
    ):
        raise TypeError(
            "candidate must be a UserMemoryCandidate"
        )

    prompt = f"""
Audit one proposed durable-memory candidate about the USER.

Return ONLY:
{{"result":"accept|reject"}}

USER MESSAGE:
{user_text}

PROPOSED CANDIDATE:
action: {candidate.action}
category: {candidate.category}
key: {candidate.key}
value: {candidate.value}
evidence: {candidate.evidence}

The person addressed as "you" in USER MESSAGE is
{companion_display_name}, not the USER.

ACCEPT a SAVE candidate only if:
1. The evidence explicitly establishes the proposed fact about the USER.
2. The key and value do not make the evidence stronger or more specific.
3. It is reasonably durable and useful in future conversations.
4. It is not test data, debugging information, a temporary state, or
   throwaway conversational context.

ACCEPT a CLARIFY candidate only if:
1. The evidence is explicitly about the USER.
2. The proposed stronger fact is genuinely plausible from that evidence.
3. The stronger fact is NOT already established.
4. One concise follow-up question could meaningfully resolve it.
5. The proposed fact would be useful enough to remember if confirmed.

REJECT when:
- the candidate is about {companion_display_name};
- the evidence is merely a question to {companion_display_name};
- key or value adds "favorite", "best", "always", "never", or another
  stronger claim that the evidence does not establish;
- the evidence only says the USER likes something but a SAVE candidate
  claims it is their favorite;
- the information is temporary, test-related, trivial, or not useful
  enough to persist;
- ownership, meaning, or support is ambiguous.

Examples:

USER MESSAGE:
"My favorite color is green."
SAVE favorite_color = green
→ ACCEPT

USER MESSAGE:
"I like green quite a bit."
SAVE favorite_color = green
→ REJECT

USER MESSAGE:
"I like green quite a bit."
CLARIFY favorite_color = green
→ ACCEPT

USER MESSAGE:
"I think I like jade green as a shade of green."
SAVE favorite_green_shade = jade green
→ REJECT

USER MESSAGE:
"Do you like smiling?"
SAVE smiling_preference = likes smiling
→ REJECT

USER MESSAGE:
"My microphone test number is 42."
SAVE microphone_test_number = 42
→ REJECT
"""

    payload = {
        "model": lm_model,
        "messages": [
            {
                "role": "system",
                "content": (
                    "You are a conservative semantic verifier. "
                    "Reject any unsupported strengthening. "
                    "Return only valid JSON."
                ),
            },
            {
                "role": "user",
                "content": prompt,
            },
        ],
        "temperature": 0,
        "max_tokens": 100,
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
            return False

        try:
            parsed, _ = json.JSONDecoder().raw_decode(
                raw
            )
        except json.JSONDecodeError:
            return False

        if not isinstance(parsed, dict):
            return False

        result = parsed.get("result")

        if result not in VALID_VALIDATION_RESULTS:
            return False

        return result == "accept"

    except (
        requests.RequestException,
        ValueError,
        TypeError,
    ) as exc:
        print(
            "WARNING: User memory candidate validation "
            f"failed: {exc}"
        )
        return False


def response_asks_memory_clarification(
    candidate,
    companion_response,
    companion_display_name,
    lm_studio_url,
    lm_model,
    post,
) -> bool:
    """
    Verify that the companion actually asked the user to confirm or
    reject the exact proposed proposition.

    A related question is not sufficient. The question must be directly
    answerable with yes/no such that yes confirms the proposition and no
    rejects it.
    """

    if not isinstance(
        candidate,
        UserMemoryCandidate,
    ):
        raise TypeError(
            "candidate must be a UserMemoryCandidate"
        )

    if candidate.action != "clarify":
        return False

    if not isinstance(
        companion_response,
        str,
    ):
        return False

    if "?" not in companion_response:
        return False

    prompt = f"""
Audit whether {companion_display_name}'s response actually asks the USER
to confirm or reject the EXACT proposed proposition.

Return ONLY:
{{"result":"yes|no"}}

PROPOSED PROPOSITION:
category: {candidate.category}
key: {candidate.key}
value: {candidate.value}

CLARIFICATION GOAL:
{candidate.clarification_goal}

COMPANION RESPONSE:
{companion_response}

STRICT ACCEPTANCE TEST:

Return YES only if ALL of these are true:

1. The response directly asks about the exact proposed proposition.
2. The relevant question can naturally be answered with "yes" or "no".
3. If the USER answered only "yes", that answer would logically CONFIRM
   the exact proposed proposition.
4. If the USER answered only "no", that answer would logically REJECT
   the exact proposed proposition.
5. The response does not merely ask for adjacent details, examples,
   reasons, shades, variants, elaboration, or a related preference.

Return NO if ANY of those conditions fail.

IMPORTANT:
A topically related question is NOT enough.

Examples:

PROPOSITION:
favorite_color = green

RESPONSE:
"Is green actually your favorite color?"
RESULT:
{{"result":"yes"}}

RESPONSE:
"Green seems to be growing on you. Is it your favorite?"
RESULT:
{{"result":"yes"}}

RESPONSE:
"What are some of your favorite shades of green?"
RESULT:
{{"result":"no"}}

RESPONSE:
"Which shade of green do you like most?"
RESULT:
{{"result":"no"}}

RESPONSE:
"Why do you like green?"
RESULT:
{{"result":"no"}}

RESPONSE:
"What do you picture when you think of jade green?"
RESULT:
{{"result":"no"}}

The key distinction is whether a bare YES would establish the exact
proposition. If not, return NO.
"""

    payload = {
        "model": lm_model,
        "messages": [
            {
                "role": "system",
                "content": (
                    "You are a strict proposition-confirmation "
                    "validator. Related questions do not count. "
                    "Return only valid JSON."
                ),
            },
            {
                "role": "user",
                "content": prompt,
            },
        ],
        "temperature": 0,
        "max_tokens": 100,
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

        raw = (
            response.json()
            .get("choices", [{}])[0]
            .get("message", {})
            .get("content", "")
            .strip()
        )

        if not raw:
            return False

        try:
            parsed, _ = json.JSONDecoder().raw_decode(
                raw
            )
        except json.JSONDecodeError:
            return False

        return (
            isinstance(parsed, dict)
            and parsed.get("result") == "yes"
        )

    except (
        requests.RequestException,
        ValueError,
        TypeError,
    ) as exc:
        print(
            "WARNING: Clarification-response validation "
            f"failed: {exc}"
        )
        return False
