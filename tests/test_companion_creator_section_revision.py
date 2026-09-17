import pytest

from app.creator.section_revision import (
    SectionInputSnapshot,
    SectionRevision,
    confirm_section_revision,
)


def snapshot(
    *,
    warmth=4,
    skipped=(),
):
    return SectionInputSnapshot.capture(
        "personality",
        {
            "warmth": warmth,
            "traits": (
                "private",
                "curious",
            ),
        },
        skipped,
    )


def test_snapshot_canonicalizes_answer_order():
    first = SectionInputSnapshot.capture(
        "personality",
        {
            "warmth": 4,
            "traits": (
                "private",
                "curious",
            ),
        },
    )

    second = SectionInputSnapshot.capture(
        "personality",
        {
            "traits": (
                "private",
                "curious",
            ),
            "warmth": 4,
        },
    )

    assert first == second

    assert first.answer_mapping() == {
        "traits": (
            "private",
            "curious",
        ),
        "warmth": 4,
    }


def test_snapshot_canonicalizes_skipped_questions():
    first = SectionInputSnapshot.capture(
        "personality",
        {},
        (
            "custom_note",
            "humor_note",
        ),
    )

    second = SectionInputSnapshot.capture(
        "personality",
        {},
        (
            "humor_note",
            "custom_note",
        ),
    )

    assert first == second


def test_snapshot_rejects_answer_skip_overlap():
    with pytest.raises(
        ValueError,
        match="both answered and skipped",
    ):
        SectionInputSnapshot.capture(
            "personality",
            {
                "warmth": 4,
            },
            (
                "warmth",
            ),
        )


def test_snapshot_rejects_non_questionnaire_stage():
    with pytest.raises(
        ValueError,
        match="questionnaire stage",
    ):
        SectionInputSnapshot.capture(
            "review",
            {},
        )


def test_first_confirmation_creates_revision_one():
    revision = confirm_section_revision(
        snapshot()
    )

    assert isinstance(
        revision,
        SectionRevision,
    )

    assert revision.number == 1
    assert revision.stage_id == "personality"


def test_reconfirming_identical_input_keeps_revision():
    first = confirm_section_revision(
        snapshot()
    )

    second = confirm_section_revision(
        snapshot(),
        previous=first,
    )

    assert second is first
    assert second.number == 1


def test_changed_answer_creates_next_revision():
    first = confirm_section_revision(
        snapshot(
            warmth=4
        )
    )

    second = confirm_section_revision(
        snapshot(
            warmth=5
        ),
        previous=first,
    )

    assert second.number == 2

    assert (
        second.snapshot
        .answer_mapping()[
            "warmth"
        ]
        == 5
    )


def test_changed_skip_state_creates_next_revision():
    first = confirm_section_revision(
        snapshot()
    )

    second = confirm_section_revision(
        snapshot(
            skipped=(
                "custom_note",
            )
        ),
        previous=first,
    )

    assert second.number == 2


def test_revision_rejects_previous_from_other_section():
    previous = confirm_section_revision(
        SectionInputSnapshot.capture(
            "conversation",
            {
                "verbosity": 3,
            },
        )
    )

    with pytest.raises(
        ValueError,
        match="different section",
    ):
        confirm_section_revision(
            snapshot(),
            previous=previous,
        )


@pytest.mark.parametrize(
    "value",
    [
        True,
        3.5,
        ["private"],
        {"value": "private"},
        ("private", 3),
    ],
)
def test_snapshot_rejects_unsupported_answer_types(
    value,
):
    with pytest.raises(
        TypeError,
    ):
        SectionInputSnapshot.capture(
            "personality",
            {
                "answer": value,
            },
        )
