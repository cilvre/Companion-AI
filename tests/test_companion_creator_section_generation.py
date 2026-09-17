import pytest

from app.creator.section_generation import (
    SectionGeneration,
    SectionGenerationStatus,
    begin_section_generation,
    complete_section_generation,
    fail_section_generation,
    mark_section_generation_stale,
)
from app.creator.section_revision import (
    SectionInputSnapshot,
    confirm_section_revision,
)


def revision(
    *,
    stage_id="personality",
    warmth=4,
    previous=None,
):
    snapshot = (
        SectionInputSnapshot.capture(
            stage_id,
            {
                "warmth": warmth,
            },
        )
    )

    return confirm_section_revision(
        snapshot,
        previous=previous,
    )


def test_section_generation_starts_absent():
    generation = (
        SectionGeneration.absent(
            "personality"
        )
    )

    assert (
        generation.status
        is SectionGenerationStatus.ABSENT
    )

    assert generation.revision_number is None
    assert generation.text is None
    assert not generation.authoritative


def test_start_generation_is_tied_to_revision():
    current = revision()

    generation = (
        begin_section_generation(
            current
        )
    )

    assert (
        generation.status
        is SectionGenerationStatus
        .SYNTHESIZING
    )

    assert generation.stage_id == "personality"
    assert generation.revision_number == 1
    assert not generation.authoritative


def test_successful_generation_becomes_authoritative():
    current = revision()

    generation = (
        begin_section_generation(
            current
        )
    )

    generation = (
        complete_section_generation(
            generation,
            current,
            "  Warm and independent.  ",
        )
    )

    assert (
        generation.status
        is SectionGenerationStatus.READY
    )

    assert (
        generation.text
        == "Warm and independent."
    )

    assert generation.authoritative


def test_failed_generation_records_failure():
    current = revision()

    generation = (
        begin_section_generation(
            current
        )
    )

    generation = (
        fail_section_generation(
            generation,
            current,
            "  connection   refused  ",
        )
    )

    assert (
        generation.status
        is SectionGenerationStatus.FAILED
    )

    assert (
        generation.error_message
        == "connection refused"
    )

    assert not generation.authoritative


def test_ready_generation_becomes_stale_after_edit():
    current = revision()

    generation = (
        complete_section_generation(
            begin_section_generation(
                current
            ),
            current,
            "Warm and independent.",
        )
    )

    stale = (
        mark_section_generation_stale(
            generation
        )
    )

    assert (
        stale.status
        is SectionGenerationStatus.STALE
    )

    assert (
        stale.text
        == "Warm and independent."
    )

    assert not stale.authoritative


def test_in_flight_generation_can_be_invalidated():
    current = revision()

    generation = (
        begin_section_generation(
            current
        )
    )

    stale = (
        mark_section_generation_stale(
            generation
        )
    )

    assert (
        stale.status
        is SectionGenerationStatus.STALE
    )

    assert stale.text is None


def test_late_result_cannot_replace_stale_generation():
    current = revision()

    generation = (
        begin_section_generation(
            current
        )
    )

    generation = (
        mark_section_generation_stale(
            generation
        )
    )

    with pytest.raises(
        ValueError,
        match="not currently synthesizing",
    ):
        complete_section_generation(
            generation,
            current,
            "Late old result.",
        )


def test_result_for_old_revision_is_rejected():
    first = revision()

    second = revision(
        warmth=5,
        previous=first,
    )

    generation = (
        begin_section_generation(
            second
        )
    )

    with pytest.raises(
        ValueError,
        match="active section revision",
    ):
        complete_section_generation(
            generation,
            first,
            "Old result.",
        )


def test_new_revision_can_start_after_stale_result():
    first = revision()

    old_generation = (
        complete_section_generation(
            begin_section_generation(
                first
            ),
            first,
            "Original personality.",
        )
    )

    old_generation = (
        mark_section_generation_stale(
            old_generation
        )
    )

    second = revision(
        warmth=5,
        previous=first,
    )

    new_generation = (
        begin_section_generation(
            second
        )
    )

    assert (
        old_generation.status
        is SectionGenerationStatus.STALE
    )

    assert (
        new_generation.status
        is SectionGenerationStatus
        .SYNTHESIZING
    )

    assert new_generation.revision_number == 2


def test_starting_context_is_not_a_synthesized_section():
    context_revision = (
        confirm_section_revision(
            SectionInputSnapshot.capture(
                "starting_context",
                {
                    "context_note": (
                        "They are meeting for "
                        "the first time."
                    ),
                },
            )
        )
    )

    with pytest.raises(
        ValueError,
        match="synthesized section",
    ):
        begin_section_generation(
            context_revision
        )


def test_stale_operation_is_idempotent():
    current = revision()

    generation = (
        complete_section_generation(
            begin_section_generation(
                current
            ),
            current,
            "Generated text.",
        )
    )

    stale = (
        mark_section_generation_stale(
            generation
        )
    )

    assert (
        mark_section_generation_stale(
            stale
        )
        is stale
    )


def test_absent_stale_operation_is_noop():
    generation = (
        SectionGeneration.absent(
            "personality"
        )
    )

    assert (
        mark_section_generation_stale(
            generation
        )
        is generation
    )


@pytest.mark.parametrize(
    "stage_id",
    [
        "starting_context",
        "persona_synthesis",
        "review",
        "creation",
    ],
)
def test_absent_rejects_non_synthesized_stages(
    stage_id,
):
    with pytest.raises(
        ValueError,
        match="synthesized creator section",
    ):
        SectionGeneration.absent(
            stage_id
        )
