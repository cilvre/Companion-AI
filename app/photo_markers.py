"""Companion-authored photo markers.

The companion offers a photo by writing a marker into its reply:

    [photo: portrait, soft warm smile, grey hoodie, warm indoor light]

The marker is machine-readable intent, not prose: it is stripped
before display, persistence, memory extraction, and speech (the same
lifecycle as the emotion tag), and the description inside becomes the
caption-style prompt for one photo generation via the shared
PhotoService.

The description is companion-authored by design; the template layer
owns the trigger prefix and structure, so the marker body only needs
the caption slots after the trigger.
"""

import re

MAX_MARKER_DESCRIPTION = 400

_MARKER = re.compile(
    r"\[\s*photo\s*:\s*([^\]\n]{1,500}?)\s*\]",
    re.IGNORECASE,
)

# The context builder appends a photo-event note to the model's own
# past photo messages (app.context_history.PHOTO_EVENT_ANNOTATION).
# Models can imitate that note and echo it into a live reply; it is
# machine-readable context, not prose, so it is stripped with the same
# lifecycle as the marker itself.
_ECHOED_PHOTO_NOTE = re.compile(
    r"\[\s*Note:\s*you sent a photo[^\]]*\]",
    re.IGNORECASE,
)


def extract_photo_markers(text):
    """Split a companion reply into (clean_text, descriptions).

    Returns the reply with every marker removed (surrounding
    whitespace tidied) and the list of marker descriptions in the
    order they appeared. A malformed or oversized description is
    dropped rather than passed to the provider; the marker is still
    stripped so the user never sees raw marker syntax.

    Non-string input returns ("", []).
    """

    if not isinstance(text, str) or not text:
        return ("", []) if not isinstance(text, str) else (text, [])

    descriptions = []

    for match in _MARKER.finditer(text):
        body = match.group(1).strip().rstrip(".")
        if body and len(body) <= MAX_MARKER_DESCRIPTION:
            descriptions.append(body)

    clean = _MARKER.sub("", text)
    clean = _ECHOED_PHOTO_NOTE.sub("", clean)
    clean = re.sub(r"[ \t]{2,}", " ", clean)
    clean = re.sub(r"[ \t]+\n", "\n", clean)
    clean = re.sub(r"\n{3,}", "\n\n", clean)

    return (clean.strip(), descriptions)


def reconstruct_photo_marker(caption):
    """
    Rebuild the literal photo marker the companion originally wrote.

    The marker is stripped from stored text at parse time, so durable
    history shows the companion claiming a photo without the syntax
    that made it real. Models imitate their own history: they copy the
    claim and skip the mechanism. Restoring the marker in model-facing
    history teaches the cause, not just the outcome.

    Returns None for a missing or blank caption so callers can fall
    back to the outcome-only annotation.
    """

    if not isinstance(caption, str):
        return None

    caption = caption.strip()

    if not caption:
        return None

    return f"[photo: {caption}]"
