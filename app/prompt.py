from app.config import ACTIVE_COMPANION
from app.prompt_template import PROMPT_MARKERS

from app.memory import (
    format_companion_memories,
    format_historical_companion_memories,
    format_shared_history,
    format_shared_context,
    format_user_memories,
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


def build_system_prompt():
    template = _load_companion_prompt_template()

    values = {
        "{{COMPANION_MEMORY}}":
            format_companion_memories(),

        "{{COMPANION_HISTORICAL}}":
            format_historical_companion_memories(),

        "{{SHARED_HISTORY}}":
            format_shared_history(),

        "{{SHARED_CONTEXT}}":
            format_shared_context(),

        "{{USER_MEMORY}}":
            format_user_memories(),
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
