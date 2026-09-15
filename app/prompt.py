from app.config import ACTIVE_COMPANION
from app.memory import (
    format_companion_memories,
    format_historical_companion_memories,
    format_pending_memories,
    format_shared_history,
    format_user_memories,
)


PROMPT_MARKERS = (
    "{{COMPANION_MEMORY}}",
    "{{COMPANION_HISTORICAL}}",
    "{{COMPANION_PENDING}}",
    "{{SHARED_HISTORY}}",
    "{{USER_MEMORY}}",
    "{{MODE_INSTRUCTION}}",
)


def _load_companion_prompt_template():
    prompt_file = ACTIVE_COMPANION.prompt_file

    if prompt_file is None:
        raise RuntimeError(
            "Active companion has no prompt file configured."
        )

    if not prompt_file.is_file():
        raise FileNotFoundError(
            "Companion prompt file not found: "
            f"{prompt_file}"
        )

    template = prompt_file.read_text(
        encoding="utf-8"
    )

    missing = [
        marker
        for marker in PROMPT_MARKERS
        if marker not in template
    ]

    if missing:
        raise ValueError(
            "Companion prompt is missing required "
            "runtime markers: "
            + ", ".join(missing)
        )

    return template


def _build_mode_instruction(
    one_sentence_mode=False,
):
    if not one_sentence_mode:
        return ""

    return """
------------------------------------------------------------
ACTIVE CONVERSATION MODE
------------------------------------------------------------

One-sentence mode is active.

IMPORTANT: Your entire response must contain exactly ONE sentence.

Do not write a second sentence under any circumstances.

Use commas, semicolons, parentheses, or other punctuation instead of
starting another sentence.

The response must end after that single sentence.

Keep the response natural, conversational, and complete.

One-sentence mode affects response length only; all other personality,
factuality, memory, relationship, and behavioral rules remain active.
""".strip()


def build_system_prompt(
    one_sentence_mode=False,
):
    template = _load_companion_prompt_template()

    values = {
        "{{COMPANION_MEMORY}}":
            format_companion_memories(),

        "{{COMPANION_HISTORICAL}}":
            format_historical_companion_memories(),

        "{{COMPANION_PENDING}}":
            format_pending_memories(),

        "{{SHARED_HISTORY}}":
            format_shared_history(),

        "{{USER_MEMORY}}":
            format_user_memories(),

        "{{MODE_INSTRUCTION}}":
            _build_mode_instruction(
                one_sentence_mode
            ),
    }

    prompt = template

    for marker, value in values.items():
        prompt = prompt.replace(
            marker,
            value,
        )

    unresolved = [
        marker
        for marker in PROMPT_MARKERS
        if marker in prompt
    ]

    if unresolved:
        raise RuntimeError(
            "Companion prompt contains unresolved "
            "runtime markers: "
            + ", ".join(unresolved)
        )

    return prompt.strip()
