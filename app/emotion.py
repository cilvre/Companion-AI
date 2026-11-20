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

Two tolerance layers sit on top of the strict contract:

1. EMOTION_ALIASES maps curated near-synonyms onto canonical labels
   (curious -> thoughtful). An alias hit returns the canonical label
   and counts as valid. Aliases are hand-curated, never fuzzy: a
   word outside the vocabulary and the alias map still counts
   invalid, which keeps the TTS anchor / avatar expression surface
   closed and keeps invented labels visible as a model defect signal.

2. TAG_LENIENT mode additionally accepts a bare bracketed label
   ([playful] without the "emotion:" prefix) when the label resolves
   through the vocabulary or the alias map. Models drift into this
   short form often (observed repeatedly in the 2026-11-03 bake-off);
   the label is right and only the syntax drifted. Lenient mode is
   opt-in per call; the production default stays strict.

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

# Curated near-synonyms accepted at parse time and normalized onto a
# canonical label. Hand-curated only, never fuzzy matching. Keys and
# values are lowercase; every value must be in EMOTION_VOCABULARY.
# Downstream consumers (voice anchors, avatar expressions) only ever
# see canonical labels: the alias layer is parse-time normalization,
# invisible past this boundary.
EMOTION_ALIASES = {
    "curious": "thoughtful",
    "interested": "thoughtful",
    "caring": "affectionate",
    "loving": "affectionate",
    "tender": "affectionate",
    "happy": "excited",
    "thrilled": "excited",
    "glad": "excited",
    "amused": "playful",
    "mischievous": "playful",
    "wistful": "sad",
    "lonely": "sad",
    "worried": "concerned",
    "anxious": "concerned",
    "flirty": "teasing",
    # 2026-11-03 bake-off additions, approved by the operator after
    # each was observed in a real run (see docs sec 9-10):
    "soft": "warm",          # Qwen user-echo leak, seen twice
    "flattered": "warm",     # Lumimaid Dell H2 t10
    "confused": "concerned", # Lumimaid Dell H1 t16
    "relaxed": "neutral",    # Qwen9B Dell H2 t6
    "proud": "excited",      # Ava Dell roleplay, 2026-11-19
    "sadness": "sad",       # Qwen3.6-35B probe v2 t5 (2026-11-04)
}

# Parse modes for classify_emotion_tag / parse_emotion_tag.
TAG_STRICT = "strict"
TAG_LENIENT = "lenient"

# Tag classification outcomes.
TAG_VALID = "valid"
TAG_INVALID = "invalid"
TAG_MISSING = "missing"

# Matches a tag-shaped prefix only. Anything after the tag (including
# a second tag) is ordinary text and is never touched.
_EMOTION_TAG_PREFIX = re.compile(
    r"^\s*\[emotion\s*:\s*([A-Za-z][A-Za-z0-9_-]*)\s*\]\s*"
)

# Lenient-mode fallback: a bare bracketed single-word label such as
# [playful]. Only accepted when the label resolves through the
# vocabulary or the alias map. Malformed shapes like [affectionate:
# (colon, unclosed bracket) deliberately match neither regex and
# therefore stay visible failures.
_BARE_LABEL_PREFIX = re.compile(
    r"^\s*\[([A-Za-z][A-Za-z0-9_-]*)\]\s*"
)

# Contract-shaped emotion tags appearing anywhere in the reply, not
# just at the prefix. Models that imitate the tag format sometimes
# place it mid-message; a tag-shaped span is machine intent, never
# prose, so every occurrence is removed from the body and the first
# resolvable one still yields the emotion.
_EMOTION_TAG_INLINE = re.compile(
    r"\[emotion\s*:\s*([A-Za-z][A-Za-z0-9_-]*)\s*\]"
)


def _resolve_label(label):
    """
    Map a raw lowercase label onto a canonical emotion, or None.

    Vocabulary hits resolve to themselves; alias hits resolve to the
    canonical target; anything else is None.
    """

    if label in EMOTION_VOCABULARY:
        return label
    return EMOTION_ALIASES.get(label)


def classify_emotion_tag(text, mode=TAG_STRICT):
    """
    Classify a companion reply's emotion tag.

    Returns a dict with:
      emotion     canonical label, or None when absent/unresolvable
      body        reply text with any tag-shaped prefix stripped
      status      TAG_VALID, TAG_INVALID (tag-shaped, unknown label),
                  or TAG_MISSING (no tag-shaped prefix at all)
      source      "vocabulary", "alias", or None
      body_empty  True when the remaining body is blank, i.e. the
                  model emitted a tag and nothing else (an empty
                  chat bubble / silent TTS in production)

    mode=TAG_STRICT accepts only the contract form [emotion:label].
    mode=TAG_LENIENT additionally accepts a bare [label] when it
    resolves through the vocabulary or the alias map; an
    unresolvable bare label is still stripped and reported invalid
    so it cannot leak into chat text or TTS.

    Never raises: non-string or empty input classifies as TAG_MISSING
    with the input returned unchanged as body.
    """

    if not isinstance(text, str) or not text:
        return {
            "emotion": None,
            "body": text,
            "status": TAG_MISSING,
            "source": None,
            "body_empty": False,
        }

    match = _EMOTION_TAG_PREFIX.match(text)
    emotion = None
    source = None
    status = TAG_MISSING

    if match is not None:
        label = match.group(1).lower()
        emotion = _resolve_label(label)
        if emotion is not None:
            source = "vocabulary" if label in EMOTION_VOCABULARY else "alias"
            status = TAG_VALID
        else:
            status = TAG_INVALID
    elif mode == TAG_LENIENT:
        match = _BARE_LABEL_PREFIX.match(text)
        if match is not None:
            label = match.group(1).lower()
            emotion = _resolve_label(label)
            if emotion is not None:
                source = "vocabulary" if label in EMOTION_VOCABULARY else "alias"
                status = TAG_VALID
            else:
                status = TAG_INVALID
        else:
            match = None

    if match is None:
        return {
            "emotion": None,
            "body": text,
            "status": TAG_MISSING,
            "source": None,
            "body_empty": not text.strip(),
        }

    body = text[match.end():]

    return {
        "emotion": emotion,
        "body": body,
        "status": status,
        "source": source,
        "body_empty": not body.strip(),
    }


def parse_emotion_tag(text, mode=TAG_STRICT):
    """
    Split a companion reply into (emotion, clean_text).

    Returns (None, text) unchanged when text is not a string, is
    empty, or carries no tag-shaped prefix. When a tag is present the
    prefix is always removed; the returned emotion is the canonical
    lowercase label when it is in the vocabulary or the alias map,
    otherwise None. mode=TAG_LENIENT additionally accepts the bare
    [label] form; see classify_emotion_tag for full semantics.

    Hardening for imitative models: when no valid prefix tag exists,
    the first resolvable [emotion:label] anywhere in the body is
    adopted as the emotion, and every contract-shaped tag remaining
    in the body is stripped so a misplaced tag can never leak into
    display text, persistence, memory extraction, or speech. Bare
    [label] forms stay prefix-only: mid-text brackets can be genuine
    prose.
    """

    result = classify_emotion_tag(text, mode=mode)
    emotion = result["emotion"]
    body = result["body"]

    if not isinstance(body, str) or not body:
        return emotion, body

    inline_matches = list(_EMOTION_TAG_INLINE.finditer(body))

    if not inline_matches:
        return emotion, body

    if emotion is None:
        for match in inline_matches:
            candidate = _resolve_label(match.group(1).lower())
            if candidate is not None:
                emotion = candidate
                break

    body = _EMOTION_TAG_INLINE.sub("", body)
    body = re.sub(r"[ \t]{2,}", " ", body)
    body = re.sub(r"[ \t]+\n", "\n", body)
    body = re.sub(r"\n[ \t]+", "\n", body)
    body = body.strip()

    return emotion, body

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
