PROMPT_MARKERS = (
    "{{COMPANION_MEMORY}}",
    "{{COMPANION_HISTORICAL}}",
    "{{SHARED_HISTORY}}",
    "{{SHARED_CONTEXT}}",
    "{{USER_MEMORY}}",
)

# Markers wrapping a companion prompt's photo-capability section.
# The runtime keeps or drops the section based on whether image
# generation is actually enabled (app.prompt._apply_photo_capability).
PHOTO_CAPABILITY_BEGIN = "{{PHOTO_CAPABILITY_BEGIN}}"
PHOTO_CAPABILITY_END = "{{PHOTO_CAPABILITY_END}}"


def missing_prompt_markers(
    template: str,
) -> tuple[str, ...]:
    return tuple(
        marker
        for marker in PROMPT_MARKERS
        if marker not in template
    )
