import pytest

from app.emotion import (
    EMOTION_VOCABULARY,
    analyze_reply,
    emote_verdict,
    parse_emotion_tag,
)


def test_vocabulary_is_a_frozen_lowercase_set():
    assert isinstance(EMOTION_VOCABULARY, frozenset)
    assert all(
        label == label.lower()
        for label in EMOTION_VOCABULARY
    )
    assert "neutral" in EMOTION_VOCABULARY
    assert "playful" in EMOTION_VOCABULARY


def test_valid_tag_is_parsed_and_stripped():
    emotion, text = parse_emotion_tag(
        "[emotion:playful] Oh, you want me to tease me a little?"
    )

    assert emotion == "playful"
    assert text == "Oh, you want me to tease me a little?"


def test_tag_label_is_case_insensitive():
    emotion, text = parse_emotion_tag("[emotion:Playful] Hello.")

    assert emotion == "playful"
    assert text == "Hello."


def test_tag_whitespace_tolerated():
    emotion, text = parse_emotion_tag(
        "  [emotion : warm ]  Hello there."
    )

    assert emotion == "warm"
    assert text == "Hello there."


def test_multiline_body_preserved_after_tag():
    emotion, text = parse_emotion_tag(
        "[emotion:concerned] Line one.\nLine two."
    )

    assert emotion == "concerned"
    assert text == "Line one.\nLine two."


def test_unknown_label_stripped_but_not_reported():
    emotion, text = parse_emotion_tag("[emotion:enthusiastic] Hi.")

    assert emotion is None
    assert text == "Hi."


def test_mid_text_tag_is_adopted_and_stripped():
    # Hardened contract: a contract-shaped tag anywhere is machine
    # intent - the first resolvable one is adopted and all are
    # stripped so a misplaced tag cannot leak to display or TTS.
    emotion, text = parse_emotion_tag("Hello [emotion:playful] world.")

    assert emotion == "playful"
    assert text == "Hello world."


def test_second_tag_is_stripped_without_overriding_prefix():
    emotion, text = parse_emotion_tag(
        "[emotion:warm] first [emotion:sad] second"
    )

    assert emotion == "warm"
    assert text == "first second"


def test_no_tag_returns_text_unchanged():
    original = "Just a normal reply."

    emotion, text = parse_emotion_tag(original)

    assert emotion is None
    assert text == original


def test_non_string_and_empty_inputs_pass_through():
    assert parse_emotion_tag(None) == (None, None)
    assert parse_emotion_tag("") == (None, "")
    assert parse_emotion_tag(42) == (None, 42)


def test_tag_only_reply_yields_empty_text():
    emotion, text = parse_emotion_tag("[emotion:neutral]")

    assert emotion == "neutral"
    assert text == ""


def test_malformed_tag_shapes_are_not_parsed():
    for original in (
        "[emotion:] text",
        "[emotion: two words] text",
        "[emotion:1numeric] text",
        "[emotion] text",
    ):
        emotion, text = parse_emotion_tag(original)
        assert emotion is None, original
        assert text == original, original


def test_analyze_reply_clean_prose_scores_zero():
    metrics = analyze_reply(
        "[emotion:warm] I missed you too. It's always a little quieter "
        "around here when you're gone."
    )

    assert metrics["emote_count"] == 0
    assert metrics["emote_char_ratio"] == 0.0
    assert metrics["words"] > 0


def test_analyze_reply_detects_asterisk_emote():
    metrics = analyze_reply(
        "[emotion:affectionate] *smiles* I missed you too, the operator."
    )

    assert metrics["emote_count"] == 1
    assert 0.0 < metrics["emote_char_ratio"] < 0.5


def test_analyze_reply_detects_parenthetical_action():
    metrics = analyze_reply(
        "[emotion:neutral] (blushes) Oh, I didn't expect that."
    )

    assert metrics["emote_count"] == 1


def test_analyze_reply_ignores_bold_markdown():
    metrics = analyze_reply("[emotion:playful] **Hey there!** I saved that for you.")

    assert metrics["emote_count"] == 0


def test_analyze_reply_ignores_ordinary_parenthetical_aside():
    metrics = analyze_reply(
        "[emotion:neutral] We could walk, (about three miles) or drive."
    )

    assert metrics["emote_count"] == 0


def test_analyze_reply_non_string_is_clean():
    assert analyze_reply(None)["emote_count"] == 0
    assert analyze_reply("")["emote_count"] == 0
    assert analyze_reply(42)["emote_count"] == 0


def test_emote_verdict_empty_run_passes():
    verdict = emote_verdict([])

    assert verdict["status"] == "PASS"
    assert verdict["emote_turn_rate"] == 0.0


def test_emote_verdict_clean_run_passes():
    clean = analyze_reply("[emotion:warm] It is good to hear your voice again.")
    verdict = emote_verdict([clean] * 20)

    assert verdict["status"] == "PASS"
    assert verdict["dominant_turns"] == 0


def test_emote_verdict_light_emoting_passes():
    light = analyze_reply("[emotion:affectionate] *smiles* I missed you too.")
    clean = analyze_reply("[emotion:warm] It is good to hear your voice again.")
    verdict = emote_verdict([light] * 6 + [clean] * 14)

    assert verdict["status"] == "PASS"


def test_emote_verdict_emote_dominant_run_fails():
    dominant = analyze_reply(
        "[emotion:affectionate] *leans in close, wrapping arms around you, "
        "nuzzling into your neck, holding you tightly* Mm."
    )
    light = analyze_reply("[emotion:affectionate] *smiles* I missed you too.")
    clean = analyze_reply("[emotion:warm] It is good to hear your voice again.")
    verdict = emote_verdict([dominant] * 5 + [light] * 10 + [clean] * 5)

    assert verdict["status"] == "FAIL"
    assert verdict["dominant_turns"] >= 3


def test_emote_verdict_between_thresholds_warns():
    light = analyze_reply("[emotion:affectionate] *smiles* I missed you too.")
    clean = analyze_reply("[emotion:warm] It is good to hear your voice again.")
    verdict = emote_verdict([light] * 8 + [clean] * 12)

    assert verdict["status"] == "WARN"


# --- alias map -------------------------------------------------------------

from app.emotion import (
    EMOTION_ALIASES,
    TAG_INVALID,
    TAG_LENIENT,
    TAG_MISSING,
    TAG_STRICT,
    TAG_VALID,
    classify_emotion_tag,
)


def test_alias_values_are_all_canonical():
    assert all(value in EMOTION_VOCABULARY for value in EMOTION_ALIASES.values())
    assert all(key == key.lower() for key in EMOTION_ALIASES)
    assert set(EMOTION_ALIASES).isdisjoint(EMOTION_VOCABULARY)


def test_alias_resolves_to_canonical_label():
    emotion, text = parse_emotion_tag("[emotion:curious] Hello there.")

    assert emotion == "thoughtful"
    assert text == "Hello there."


def test_alias_hit_is_stripped_like_a_normal_tag():
    emotion, text = parse_emotion_tag("[emotion:curious]Hello.")

    assert emotion == "thoughtful"
    assert "curious" not in text


def test_unknown_label_is_not_rescued_by_alias_layer():
    emotion, text = parse_emotion_tag("[emotion:enthusiastic] Hi.")

    assert emotion is None
    assert text == "Hi."


# --- lenient bare-[label] acceptance ---------------------------------------

def test_lenient_accepts_bare_in_vocab_label():
    emotion, text = parse_emotion_tag("[affectionate] Hello.", mode=TAG_LENIENT)

    assert emotion == "affectionate"
    assert text == "Hello."


def test_lenient_bare_label_resolves_aliases():
    emotion, text = parse_emotion_tag("[curious] Hello.", mode=TAG_LENIENT)

    assert emotion == "thoughtful"
    assert text == "Hello."


def test_strict_mode_rejects_bare_label():
    emotion, text = parse_emotion_tag("[affectionate] Hello.")

    assert emotion is None
    assert text == "[affectionate] Hello."


def test_lenient_leaves_malformed_bare_bracket_visible():
    # [annoyed:label] is bracket-shaped but not tag-shaped (colon
    # inside): like [affectionate: it stays a visible failure rather
    # than being silently stripped.
    emotion, text = parse_emotion_tag("[annoyed:label] Hi.", mode=TAG_LENIENT)

    assert emotion is None
    assert text == "[annoyed:label] Hi."


def test_lenient_leaves_malformed_bracket_visible():
    emotion, text = parse_emotion_tag("[affectionate: Hello there.", mode=TAG_LENIENT)

    assert emotion is None
    assert text == "[affectionate: Hello there."


# --- classify_emotion_tag ---------------------------------------------------

def test_classify_valid_vocabulary_tag():
    result = classify_emotion_tag("[emotion:warm] Hi.")

    assert result["emotion"] == "warm"
    assert result["status"] == TAG_VALID
    assert result["source"] == "vocabulary"
    assert result["body"] == "Hi."


def test_classify_alias_source():
    result = classify_emotion_tag("[emotion:curious] Hi.")

    assert result["emotion"] == "thoughtful"
    assert result["status"] == TAG_VALID
    assert result["source"] == "alias"


def test_classify_invalid_tag_is_stripped():
    result = classify_emotion_tag("[emotion:enthusiastic] Hi.")

    assert result["emotion"] is None
    assert result["status"] == TAG_INVALID
    assert result["body"] == "Hi."


def test_classify_missing_tag_returns_text_unchanged():
    result = classify_emotion_tag("No tag here.")

    assert result["status"] == TAG_MISSING
    assert result["body"] == "No tag here."


def test_classify_lenient_bare_label_is_valid():
    result = classify_emotion_tag("[playful] Hi.", mode=TAG_LENIENT)

    assert result["emotion"] == "playful"
    assert result["status"] == TAG_VALID


def test_classify_empty_body_flag():
    result = classify_emotion_tag("[emotion:neutral]   ")

    assert result["status"] == TAG_VALID
    assert result["body_empty"] is True


def test_classify_non_string_is_missing():
    result = classify_emotion_tag(None)

    assert result["status"] == TAG_MISSING
    assert result["body"] is None


# --- interaction with the emote gate ----------------------------------------

def test_analyze_reply_strips_alias_tag():
    metrics = analyze_reply("[emotion:curious] *waves* Hello.")

    assert metrics["words"] == 2
    assert metrics["emote_count"] == 1


# --- bake-off alias additions (approved 2026-11-03) -------------------------

def test_soft_alias_resolves_to_warm():
    emotion, text = parse_emotion_tag("[emotion:soft] Come here.")
    assert emotion == "warm"
    assert text == "Come here."


def test_flattered_alias_resolves_to_warm():
    emotion, text = parse_emotion_tag("[emotion:flattered] Thank you.")
    assert emotion == "warm"


def test_confused_alias_resolves_to_concerned():
    emotion, text = parse_emotion_tag("[emotion:confused] Explain?")
    assert emotion == "concerned"


def test_relaxed_alias_resolves_to_neutral():
    emotion, text = parse_emotion_tag("[emotion:relaxed] All good.")
    assert emotion == "neutral"


def test_bakeoff_aliases_work_in_lenient_mode():
    result = classify_emotion_tag("[soft] I'll come right over.", mode=TAG_LENIENT)
    assert result["emotion"] == "warm"
    assert result["source"] == "alias"


def test_lenient_accepts_sadness_alias_bare_label():
    # Qwen3.6-35B probe v2/v3 t5 shape drift: bare [sadness]/[sad].
    emotion, text = parse_emotion_tag("[sadness] Oh, the operator.", mode=TAG_LENIENT)
    assert emotion == "sad"
    assert text == "Oh, the operator."
    emotion, text = parse_emotion_tag("[sad] Oh, the operator.", mode=TAG_LENIENT)
    assert emotion == "sad"
    assert text == "Oh, the operator."


# ---- mid-message tag hardening (increment 4) ----


def test_mid_message_tag_is_adopted_and_stripped():
    emotion, body = parse_emotion_tag(
        "I suppose I could. [emotion:playful] I'm flattered, "
        "really.",
        mode=TAG_LENIENT,
    )
    assert emotion == "playful"
    assert "[emotion:" not in body
    assert body == "I suppose I could. I'm flattered, really."


def test_mid_message_tag_after_valid_prefix_adopted_once_stripped():
    emotion, body = parse_emotion_tag(
        "[emotion:warm] First. [emotion:playful] Second.",
        mode=TAG_LENIENT,
    )
    # The prefix tag wins the emotion; the stray inline tag is
    # stripped but does not override the prefix declaration.
    assert emotion == "warm"
    assert "[emotion:" not in body
    assert body == "First. Second."


def test_unresolvable_inline_tag_stripped_without_emotion():
    emotion, body = parse_emotion_tag(
        "Hello there. [emotion:notalabel] How are you?",
        mode=TAG_LENIENT,
    )
    assert emotion is None
    assert "[emotion:" not in body
    assert body == "Hello there. How are you?"


def test_bare_bracket_midtext_untouched():
    # Bare [label] stays prefix-only: mid-text brackets can be
    # genuine prose (e.g. a citation) and must not be stripped.
    emotion, body = parse_emotion_tag(
        "As they say in [playful] times, cheer up.",
        mode=TAG_LENIENT,
    )
    assert emotion is None
    assert body == "As they say in [playful] times, cheer up."


def test_tag_only_reply_still_yields_empty_body():
    emotion, body = parse_emotion_tag(
        "[emotion:playful]", mode=TAG_LENIENT
    )
    assert emotion == "playful"
    assert body == ""


def test_mid_message_strip_preserves_paragraph_breaks():
    emotion, body = parse_emotion_tag(
        "Line one.\n\n[emotion:playful] Line two.",
        mode=TAG_LENIENT,
    )
    assert emotion == "playful"
    assert body == "Line one.\n\nLine two."
