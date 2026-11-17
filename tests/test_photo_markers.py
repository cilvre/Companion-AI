"""Photo-marker extraction tests.

The marker is machine-readable intent: it must be stripped from
everything the user sees or hears, while its description survives
verbatim on the turn for the photo consumer.
"""

from app.photo_markers import (
    MAX_MARKER_DESCRIPTION,
    extract_photo_markers,
)


def test_single_marker_stripped_and_captured():
    text = (
        "Sure, here you are!\n\n"
        "[photo: portrait, soft warm smile, grey hoodie]\n\n"
        "Miss me?"
    )

    clean, descriptions = extract_photo_markers(text)

    assert descriptions == [
        "portrait, soft warm smile, grey hoodie"
    ]
    assert "[photo" not in clean
    assert clean.startswith("Sure, here you are!")
    assert clean.endswith("Miss me?")


def test_multiple_markers_keep_order():
    text = (
        "[photo: close-up portrait, smile]\n"
        "two for you\n"
        "[photo: medium portrait, night city]"
    )

    clean, descriptions = extract_photo_markers(text)

    assert descriptions == [
        "close-up portrait, smile",
        "medium portrait, night city",
    ]
    assert "two for you" in clean
    assert "[photo" not in clean


def test_no_marker_is_untouched():
    text = "Just a normal reply, no photos today."

    clean, descriptions = extract_photo_markers(text)

    assert descriptions == []
    assert clean == text


def test_marker_without_colon_is_left_alone():
    text = "I said [photo] in prose once."

    clean, descriptions = extract_photo_markers(text)

    assert descriptions == []
    assert clean == text


def test_oversized_description_dropped_but_stripped():
    body = "x" * (MAX_MARKER_DESCRIPTION + 1)
    text = f"hi [photo: {body}] there"

    clean, descriptions = extract_photo_markers(text)

    assert descriptions == []
    assert "[photo" not in clean
    assert clean == "hi there"


def test_empty_description_dropped_but_stripped():
    text = "hi [photo: ] there"

    clean, descriptions = extract_photo_markers(text)

    assert descriptions == []
    assert clean == "hi there"


def test_trailing_period_trimmed_from_description():
    text = "[photo: portrait, warm smile.]"

    _, descriptions = extract_photo_markers(text)

    assert descriptions == ["portrait, warm smile"]


def test_case_insensitive_marker():
    text = "[PHOTO: portrait, smile]"

    clean, descriptions = extract_photo_markers(text)

    assert descriptions == ["portrait, smile"]
    assert clean == ""


def test_whitespace_tidied_after_strip():
    text = (
        "look  [photo: portrait]\n"
        "double  spaces  here\n\n\n\nend"
    )

    clean, descriptions = extract_photo_markers(text)

    assert descriptions == ["portrait"]
    assert "  " not in clean.replace("\n", "")
    assert "\n\n\n" not in clean


def test_non_string_input():
    assert extract_photo_markers(None) == ("", [])
    assert extract_photo_markers(42) == ("", [])
    assert extract_photo_markers("") == ("", [])


def test_marker_spanning_newline_is_not_matched():
    text = "[photo: portrait,\nwarm smile]"

    clean, descriptions = extract_photo_markers(text)

    assert descriptions == []
    assert clean == text
