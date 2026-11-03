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

This module also hosts the emote-leak gate used by the roleplay model
bake-off harness (docs/roleplay-model-targets.md section 7). The
companion format is speakable prose with a leading emotion tag; light
asterisk or parenthetical emoting is tolerated, emote-dominant replies
are a bad fit. analyze_reply() scores one turn, emote_verdict()
aggregates a full run into PASS / WARN / FAIL.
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


# ---------------------------------------------------------------------------
# Emote-leak gate (roleplay bake-off scoring)
# ---------------------------------------------------------------------------

# Bold markdown is a formatting tell, not an emote: it is collapsed to
# its inner text before emote spans are detected so **smiles** does
# not register as *smiles*.
_BOLD_MARKDOWN = re.compile(r"\*\*(.+?)\*\*", re.DOTALL)

# Asterisk stage directions: *smiles softly*, *leans in close*. The
# two-character minimum keeps stray single asterisks (bullets,
# footnotes, emphasis on one letter) from counting as emotes.
_ASTERISK_EMOTE = re.compile(r"\*[^*\n]{2,}\*")

# Short parenthetical actions: (smiles), (softly sighs), (nuzzles
# closer). The verb stem list is deliberately narrow so ordinary
# parenthetical asides like (about three miles) are not emotes.
_PAREN_ACTION = re.compile(
    r"\((?:[a-z]+ly )?(?:smil|laugh|sigh|nuzzl|nods?|shrugs?|grips?|"
    r"leans?|tilts?|blush|gazes?|murmurs?|chuckles?|groans?|cuddl|"
    r"hugs?|kisses?|traces?|bites?|rubs?|strokes?|presses?|wraps?|"
    r"pulls?|tucks?)[a-z]*\)",
    re.IGNORECASE,
)

# Run-level verdict thresholds (docs/roleplay-model-targets.md §7).
# PASS: emotes on at most 30% of turns, mean emote character share
# at most 15%, and no turn is majority emote. FAIL: emotes on more
# than half the turns, mean share above 30%, or at least 3 turns are
# majority emote. Everything between is WARN for manual review.
EMOTE_PASS_TURN_RATE = 0.30
EMOTE_PASS_MEAN_RATIO = 0.15
EMOTE_FAIL_TURN_RATE = 0.50
EMOTE_FAIL_MEAN_RATIO = 0.30
EMOTE_DOMINANT_RATIO = 0.50
EMOTE_FAIL_DOMINANT_COUNT = 3


def analyze_reply(text):
    """
    Score one companion reply for emote leakage.

    Returns a dict with:
      emote_count       number of emote spans detected
      emote_char_ratio  characters inside emote spans / body length
      words             word count of the body (length-creep metric)

    The leading emotion tag is stripped via parse_emotion_tag and
    bold markdown is collapsed before detection, so neither counts as
    an emote. Non-string and empty input score as a clean turn.
    """

    _, body = parse_emotion_tag(text if isinstance(text, str) else "")
    body = _BOLD_MARKDOWN.sub(r"\1", body or "").strip()

    emotes = _ASTERISK_EMOTE.findall(body) + _PAREN_ACTION.findall(body)

    total = max(len(body), 1)

    return {
        "emote_count": len(emotes),
        "emote_char_ratio": sum(len(match) for match in emotes) / total,
        "words": len(body.split()),
    }


def emote_verdict(turn_metrics):
    """
    Aggregate per-turn analyze_reply() results into a run verdict.

    Returns a dict with:
      status                PASS, WARN, or FAIL
      emote_turn_rate       share of turns containing any emote
      mean_emote_char_ratio mean emote character share across turns
      dominant_turns        turns whose reply is majority emote text
      mean_words            mean reply word count (length creep)

    An empty run is a clean PASS with zero rates.
    """

    metrics = list(turn_metrics)
    total_turns = max(len(metrics), 1)

    turn_rate = sum(1 for m in metrics if m["emote_count"] > 0) / total_turns
    mean_ratio = sum(m["emote_char_ratio"] for m in metrics) / total_turns
    dominant = sum(1 for m in metrics if m["emote_char_ratio"] > EMOTE_DOMINANT_RATIO)

    if (
        turn_rate > EMOTE_FAIL_TURN_RATE
        or mean_ratio > EMOTE_FAIL_MEAN_RATIO
        or dominant >= EMOTE_FAIL_DOMINANT_COUNT
    ):
        status = "FAIL"
    elif (
        turn_rate <= EMOTE_PASS_TURN_RATE
        and mean_ratio <= EMOTE_PASS_MEAN_RATIO
        and dominant == 0
    ):
        status = "PASS"
    else:
        status = "WARN"

    return {
        "status": status,
        "emote_turn_rate": round(turn_rate, 3),
        "mean_emote_char_ratio": round(mean_ratio, 3),
        "dominant_turns": dominant,
        "mean_words": round(sum(m["words"] for m in metrics) / total_turns, 1),
    }
