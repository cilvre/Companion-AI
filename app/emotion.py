"""
Explicit companion emotion declaration channel.

The companion prompt contract asks the model to begin every reply
with a structured emotion tag, for example:

    [emotion:playful] Oh, you want me to tease you a little?

The tag is a machine-readable signal for downstream consumers
(delivery-voice selection, avatar expression) and is stripped before
display, persistence, and speech. Unlike asterisk stage directions,
which are prose a humanizer must guess about, this tag is a closed
vocabulary parsed with a strict contract.

Parsing never fails: a missing tag means "no declaration" (None),
and any tag-shaped prefix is stripped even when its label is unknown,
so malformed model output cannot leak into chat text or TTS.
"""

import re


# Closed vocabulary aligned with the identity expression vocabulary.
# Kept deliberately small: every label must be usable as a delivery
# anchor class for the voice path and an expression for the visual
# path, or it does not belong here.
# EMOTION_LABELS is the canonical order used by prompt contracts;
# EMOTION_VOCABULARY is the parse-time membership set derived from it.
EMOTION_LABELS = (
    "neutral",
    "warm",
    "playful",
    "teasing",
    "affectionate",
    "concerned",
    "sad",
    "excited",
    "thoughtful",
)

EMOTION_VOCABULARY = frozenset(EMOTION_LABELS)

# Matches a tag-shaped prefix only. Anything after the tag (including
# a second tag) is ordinary text and is never touched.
_EMOTION_TAG_PREFIX = re.compile(
    r"^\s*\[emotion\s*:\s*([A-Za-z][A-Za-z0-9_-]*)\s*\]\s*"
)


def parse_emotion_tag(text):
    """
    Split a companion reply into (emotion, clean_text).

    Returns (None, text) unchanged when text is not a string, is
    empty, or carries no tag-shaped prefix. When a tag is present the
    prefix is always removed; the returned emotion is the lowercase
    label when it is in the vocabulary, otherwise None.
    """

    if not isinstance(text, str) or not text:
        return None, text

    match = _EMOTION_TAG_PREFIX.match(text)

    if match is None:
        return None, text

    label = match.group(1).lower()
    clean = text[match.end():]

    emotion = label if label in EMOTION_VOCABULARY else None

    return emotion, clean
