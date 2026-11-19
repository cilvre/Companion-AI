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


PHOTO_CAPABILITY_BEGIN = "{{PHOTO_CAPABILITY_BEGIN}}"
PHOTO_CAPABILITY_END = "{{PHOTO_CAPABILITY_END}}"


def _strip_marker_line(template, index):
    """Split at ``index`` removing the marker and the rest of its line."""

    newline = template.find("\n", index)
    if newline == -1:
        return template[:index], ""
    return template[:index], template[newline + 1 :]


def _apply_photo_capability(template, *, image_enabled):
    """Keep or drop the companion's photo-capability section.

    The section between the PHOTO_CAPABILITY markers teaches the photo
    marker mechanism. It must only reach the model when image
    generation is actually enabled: a model taught it can send photos
    will keep writing markers (and believing them) even when the
    system cannot deliver. Companions without the markers are
    unchanged.
    """

    begin = template.find(PHOTO_CAPABILITY_BEGIN)
    if begin == -1:
        return template

    head, rest = _strip_marker_line(template, begin)

    end = rest.find(PHOTO_CAPABILITY_END)
    if end == -1:
        raise ValueError(
            "Companion prompt has "
            + PHOTO_CAPABILITY_BEGIN
            + " without "
            + PHOTO_CAPABILITY_END
        )

    inner, tail = _strip_marker_line(rest, end)

    if not image_enabled:
        inner = ""

    return head + inner + tail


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

    from app.application_settings import APPLICATION_SETTINGS

    prompt = template

    for marker, value in values.items():
        prompt = prompt.replace(
            marker,
            value,
        )

    prompt = _apply_photo_capability(
        prompt,
        image_enabled=(
            APPLICATION_SETTINGS.state().image_enabled
        ),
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
