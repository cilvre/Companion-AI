PROMPT_MARKERS = (
    "{{COMPANION_MEMORY}}",
    "{{COMPANION_HISTORICAL}}",
    "{{SHARED_HISTORY}}",
    "{{SHARED_CONTEXT}}",
    "{{USER_MEMORY}}",
    "{{MODE_INSTRUCTION}}",
)


def missing_prompt_markers(
    template: str,
) -> tuple[str, ...]:
    return tuple(
        marker
        for marker in PROMPT_MARKERS
        if marker not in template
    )
