import pytest

from app.emotion import (
    EMOTION_VOCABULARY,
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
