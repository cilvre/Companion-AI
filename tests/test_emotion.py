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


def test_mid_text_tag_is_not_parsed():
    original = "Hello [emotion:playful] world."

    emotion, text = parse_emotion_tag(original)

    assert emotion is None
    assert text == original


def test_second_tag_is_left_as_text():
    emotion, text = parse_emotion_tag(
        "[emotion:warm] first [emotion:sad] second"
    )

    assert emotion == "warm"
    assert text == "first [emotion:sad] second"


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
