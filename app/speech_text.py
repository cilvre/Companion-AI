import re

from app.emotion import EMOTION_ALIASES, EMOTION_VOCABULARY

# Emotion words the model may emit as asterisk stage directions
# (*curious*, *teasing*). They are delivery cues, not emphasized
# speech, so they must never reach TTS.
_EMOTION_WORDS = frozenset(
    {word.lower() for word in EMOTION_VOCABULARY}
    | {word.lower() for word in EMOTION_ALIASES}
)


_ASTERISK_SPAN = re.compile(
    r"(?P<marker>\*{1,2})"
    r"(?P<body>[^*\n]+?)"
    r"(?P=marker)"
)


# These are deliberately stage-direction cues rather than a general
# English verb list. Ordinary emphasized speech should survive.
_STAGE_DIRECTION_WORDS = {
    "blush",
    "blushes",
    "blushing",
    "breathe",
    "breathes",
    "breathing",
    "chuckle",
    "chuckles",
    "chuckling",
    "exhale",
    "exhales",
    "expression",
    "frown",
    "frowns",
    "frowning",
    "gaze",
    "gazes",
    "gazing",
    "gently",
    "giggle",
    "giggles",
    "giggling",
    "glance",
    "glances",
    "glancing",
    "grin",
    "grins",
    "grinning",
    "inhale",
    "inhales",
    "laugh",
    "laughs",
    "laughing",
    "lean",
    "leans",
    "leaning",
    "look",
    "looks",
    "looking",
    "nod",
    "nods",
    "nodding",
    "pause",
    "pauses",
    "pausing",
    "playfully",
    "quietly",
    "reach",
    "reaches",
    "reaching",
    "shrug",
    "shrugs",
    "shrugging",
    "sigh",
    "sighs",
    "sighing",
    "smile",
    "smiles",
    "smiling",
    "smirk",
    "smirks",
    "smirking",
    "softens",
    "softly",
    "stand",
    "stands",
    "standing",
    "step",
    "steps",
    "stepping",
    "teasingly",
    "thoughtfully",
    "tilt",
    "tilts",
    "tilting",
    "touch",
    "touches",
    "touching",
    "warmly",
    "wave",
    "waves",
    "waving",
    "wink",
    "winks",
    "winking",
}


# Asterisk emotes that describe audible laughter. When one is present
# the delivery should actually laugh, so the TTS emotion is overridden
# to the service's "laughing" instruct regardless of the tagged emotion.
_LAUGH_EMOTE = re.compile(
    r"\*[^*\n]{0,20}(?:laugh|chuckle|giggle|cackle|snort)[^*\n]{0,20}\*",
    re.IGNORECASE,
)


def has_laugh_emote(text):
    return bool(text) and bool(_LAUGH_EMOTE.search(text))


def speech_emotion(text, emotion):
    """Delivery emotion for TTS: audible-laugh emotes win."""
    if has_laugh_emote(text):
        return "laughing"
    return emotion


def _words(text):
    return re.findall(
        r"[A-Za-z]+(?:'[A-Za-z]+)?",
        text.lower(),
    )


def _looks_like_stage_direction(text):
    """
    Decide whether an asterisk span looks like an action/emote.

    Asterisk markup itself is ambiguous: it can mean either Markdown
    emphasis or a roleplay-style stage direction. Keep ordinary
    emphasized words, but discard spans containing known physical,
    expressive, or delivery cues.
    """
    words = _words(text)

    if not words:
        return False

    return any(
        word in _STAGE_DIRECTION_WORDS or word in _EMOTION_WORDS
        for word in words
    )


def sanitize_text_for_model_history(text):
    """
    Return companion text as the model should see it in history.

    Models imitate their own conversation history: emotes the model
    emitted come back amplified on the next turn, so stage directions
    are stripped from the history the model is sent. The durable
    transcript keeps the original text for display; only the
    model-facing view is sanitized.

    Same span rules as speech: stage directions are removed, ordinary
    Markdown emphasis keeps its words. If stripping would empty the
    message (a reply that was nothing but emotes), the original text
    is kept - an empty history turn is worse than one echoed emote.

    Deterministic and append-only safe: the same stored text always
    produces the same sanitized output, so LM Studio's prefix cache
    keeps hitting across turns.
    """
    if not text or not text.strip():
        return text or ""

    # Fast path: no asterisk markup means byte-identical passthrough,
    # so ordinary history is never rewritten at all.
    if "*" not in text:
        return text

    def replace_span(match):
        body = match.group("body").strip()
        if _looks_like_stage_direction(body):
            return ""
        return body

    sanitized = _ASTERISK_SPAN.sub(replace_span, text)

    # Same whitespace repair as the speech path.
    sanitized = re.sub(r"[ \t]+", " ", sanitized)
    sanitized = re.sub(r" +([,.!?;:])", r"\1", sanitized)
    sanitized = re.sub(r"\n[ \t]+", "\n", sanitized)
    sanitized = re.sub(r"\n{3,}", "\n\n", sanitized)
    sanitized = sanitized.strip()

    if not sanitized:
        return text

    return sanitized


def prepare_text_for_speech(text):
    """
    Return companion text suitable for TTS.

    The original response is never modified by this function.

    Stage directions such as:

        *smiles warmly*
        **laughs softly**

    are omitted from speech.

    Ordinary Markdown emphasis such as:

        I *really* mean that.
        That was **very** kind.

    keeps the emphasized words while removing only the Markdown
    asterisks.
    """
    if not text or not text.strip():
        return ""

    def replace_span(match):
        body = match.group("body").strip()

        if _looks_like_stage_direction(body):
            return ""

        return body

    spoken = _ASTERISK_SPAN.sub(
        replace_span,
        text,
    )

    # Removing an emote can leave doubled whitespace.
    spoken = re.sub(
        r"[ \t]+",
        " ",
        spoken,
    )

    spoken = re.sub(
        r" +([,.!?;:])",
        r"\1",
        spoken,
    )

    spoken = re.sub(
        r"\n[ \t]+",
        "\n",
        spoken,
    )

    spoken = re.sub(
        r"\n{3,}",
        "\n\n",
        spoken,
    )

    spoken = spoken.strip()

    # A removed action can occasionally leave punctuation only.
    # Do not send punctuation-only content to TTS.
    if not re.search(
        r"[A-Za-z0-9]",
        spoken,
    ):
        return ""

    return spoken
