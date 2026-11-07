from dataclasses import dataclass
import json
from threading import RLock

import requests

from app.user_memory_analysis import (
    UserMemoryCandidate,
)


VALID_CLARIFICATION_RESOLUTIONS = frozenset(
    {
        "confirm",
        "reject",
        "unresolved",
    }
)


@dataclass(frozen=True)
class PendingUserMemoryClarification:
    category: str
    key: str
    value: str
    evidence: str
    clarification_goal: str


class UserMemoryClarificationState:
    """
    Session-local pending user-memory clarification.

    A pending clarification is deliberately transient. It is not a
    memory record and disappears when the process ends.
    """

    def __init__(self):
        self._lock = RLock()
        self._pending = None

    def set_candidate(
        self,
        candidate: UserMemoryCandidate,
    ) -> PendingUserMemoryClarification:
        if candidate.action != "clarify":
            raise ValueError(
                "candidate must require clarification"
            )

        if not candidate.clarification_goal:
            raise ValueError(
                "clarification goal is required"
            )

        pending = PendingUserMemoryClarification(
            category=candidate.category,
            key=candidate.key,
            value=candidate.value,
            evidence=candidate.evidence,
            clarification_goal=(
                candidate.clarification_goal
            ),
        )

        with self._lock:
            self._pending = pending

        return pending

    def peek(
        self,
    ) -> PendingUserMemoryClarification | None:
        with self._lock:
            return self._pending

    def consume(
        self,
    ) -> PendingUserMemoryClarification | None:
        """
        Return and clear the pending clarification.

        A clarification applies only to the immediately following user
        turn. This prevents a later bare "yes" from confirming stale
        conversational state.
        """

        with self._lock:
            pending = self._pending
            self._pending = None
            return pending

    def clear(self):
        with self._lock:
            self._pending = None


USER_MEMORY_CLARIFICATIONS = (
    UserMemoryClarificationState()
)


def resolve_user_memory_clarification(
    pending,
    user_text,
    lm_studio_url,
    lm_model,
    post,
) -> str:
    """
    Determine whether the user's immediate reply confirms or rejects one
    exact pending proposition.

    The pending state is managed separately. This function only
    classifies the reply.
    """

    if not isinstance(
        pending,
        PendingUserMemoryClarification,
    ):
        raise TypeError(
            "pending must be a "
            "PendingUserMemoryClarification"
        )

    if not isinstance(user_text, str):
        raise TypeError(
            "user_text must be a string"
        )

    prompt = f"""
Determine whether the USER'S REPLY confirms, rejects, or leaves
unresolved the exact proposition below.

Return ONLY this JSON object:
{{
  "resolution": "confirm|reject|unresolved"
}}

PROPOSITION:
category: {pending.category}
key: {pending.key}
value: {pending.value}

WHY CLARIFICATION WAS REQUESTED:
{pending.clarification_goal}

ORIGINAL EVIDENCE:
{pending.evidence}

USER'S REPLY:
{user_text}

RULES:

1. CONFIRM only when the reply clearly establishes that the proposition
   is true.
2. REJECT when the reply clearly says the proposition is false or
   corrects it to something else.
3. UNRESOLVED when the reply is ambiguous, uncertain, unrelated, evasive,
   or does not actually answer the proposition.
4. A simple "yes", "yeah", "definitely", "it is", or equivalent may
   CONFIRM when it clearly answers the pending clarification.
5. A simple "no", "nope", "not really", "not my favorite", or equivalent
   may REJECT when it clearly answers the pending clarification.
6. "Maybe", "I'm not sure", "I don't know", or an unrelated response is
   UNRESOLVED.
7. If the reply supplies a different value, REJECT the pending
   proposition. The new value will be analyzed separately.
8. Do not invent facts and do not reinterpret the proposition.

Examples:

PROPOSITION:
favorite_color = green

USER'S REPLY:
"Yes."
VALID:
{{"resolution":"confirm"}}

USER'S REPLY:
"No, I just like green."
VALID:
{{"resolution":"reject"}}

USER'S REPLY:
"No, blue is actually my favorite."
VALID:
{{"resolution":"reject"}}

USER'S REPLY:
"Maybe. I'm not really sure."
VALID:
{{"resolution":"unresolved"}}

USER'S REPLY:
"Anyway, what are we doing tomorrow?"
VALID:
{{"resolution":"unresolved"}}
"""

    payload = {
        "model": lm_model,
        "messages": [
            {
                "role": "system",
                "content": (
                    "You classify the user's answer to one "
                    "specific proposition. Return only valid JSON."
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
            return "unresolved"

        decoder = json.JSONDecoder()

        try:
            parsed, _ = decoder.raw_decode(
                raw
            )
        except json.JSONDecodeError:
            return "unresolved"

        if not isinstance(parsed, dict):
            return "unresolved"

        resolution = parsed.get(
            "resolution"
        )

        if resolution not in (
            VALID_CLARIFICATION_RESOLUTIONS
        ):
            return "unresolved"

        return resolution

    except requests.RequestException as exc:
        print(
            "WARNING: User memory clarification "
            f"failed: {exc}"
        )

        return "unresolved"

    except (ValueError, TypeError) as exc:
        print(
            "WARNING: Could not parse user memory "
            f"clarification: {exc}"
        )

        return "unresolved"
