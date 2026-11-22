import pytest

from app.creator.output_provenance import (
    OutputProvenance,
    SemanticBinding,
    StageInputProjection,
)
from app.creator.section_generation import (
    SectionGeneration,
    SectionGenerationStatus,
    begin_section_generation,
    complete_section_generation,
    fail_section_generation,
    mark_section_generation_stale,
)
from app.creator.section_ownership import (
    SynthesisOutput,
)


def identity_provenance(
    *,
    revision_number=1,
    identity_notes=(),
):
    return OutputProvenance(
        output=SynthesisOutput.IDENTITY,
        sources=(
            StageInputProjection(
                stage_id="basics",
                revision_number=revision_number,
                bindings=(
                    SemanticBinding(
                        "persona.identity_summary",
                        (
                            "Quiet and "
                            "self-possessed."
                        ),
                    ),
                    SemanticBinding(
                        "persona.identity_notes",
                        identity_notes,
                    ),
                ),
            ),
            StageInputProjection(
                stage_id="naming",
                revision_number=revision_number,
                bindings=(
                    SemanticBinding(
                        "identity.display_name",
                        "Mara",
                    ),
                ),
            ),
        ),
    )


def inner_life_provenance(
    *,
    revision_number=1,
    values=(),
):
    values_by_path = {
        "persona.inner_life.interest_themes": (),
        "persona.inner_life.motivations": (),
        "persona.inner_life.notes": (),
        "persona.inner_life.preferences": (),
        "persona.inner_life.quirks": (),
        "persona.inner_life.values": values,
    }

    return OutputProvenance(
        output=SynthesisOutput.INNER_LIFE,
        sources=(
            StageInputProjection(
                stage_id="own_life",
                revision_number=revision_number,
                bindings=tuple(
                    SemanticBinding(
                        path,
                        value,
                    )
                    for path, value
                    in values_by_path.items()
                ),
            ),
        ),
    )


def start_identity(
    *,
    generation=None,
    provenance=None,
):
    if generation is None:
        generation = (
            SectionGeneration.absent(
                SynthesisOutput.IDENTITY
            )
        )

    if provenance is None:
        provenance = identity_provenance()

    return begin_section_generation(
        generation,
        provenance,
    )


def test_generation_starts_absent_by_output():
    generation = (
        SectionGeneration.absent(
            SynthesisOutput.IDENTITY
        )
    )

    assert (
        generation.output
        is SynthesisOutput.IDENTITY
    )

    assert (
        generation.status
        is SectionGenerationStatus.ABSENT
    )

    assert generation.attempt_number == 0
    assert generation.provenance is None
    assert generation.text is None
    assert not generation.authoritative


def test_begin_creates_attempt_identity():
    started = start_identity()

    assert (
        started.generation.status
        is SectionGenerationStatus
        .SYNTHESIZING
    )

    assert (
        started.generation.attempt_number
        == 1
    )

    assert (
        started.attempt.attempt_number
        == 1
    )

    assert (
        started.attempt.provenance
        == started.generation.provenance
    )


def test_retry_gets_new_attempt_number():
    first = start_identity()

    second = begin_section_generation(
        first.generation,
        first.generation.provenance,
    )

    assert (
        second.attempt.attempt_number
        == 2
    )


def test_successful_generation_becomes_authoritative():
    started = start_identity()

    generation = (
        complete_section_generation(
            started.generation,
            started.attempt,
            identity_provenance(),
            "  Quiet and independent.  ",
        )
    )

    assert (
        generation.status
        is SectionGenerationStatus.READY
    )

    assert (
        generation.text
        == "Quiet and independent."
    )

    assert generation.authoritative


def test_failed_generation_records_failure():
    started = start_identity()

    generation = (
        fail_section_generation(
            started.generation,
            started.attempt,
            identity_provenance(),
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


def test_ready_generation_can_be_marked_stale():
    started = start_identity()

    ready = (
        complete_section_generation(
            started.generation,
            started.attempt,
            identity_provenance(),
            "Generated identity.",
        )
    )

    stale = (
        mark_section_generation_stale(
            ready
        )
    )

    assert (
        stale.status
        is SectionGenerationStatus.STALE
    )

    assert (
        stale.text
        == "Generated identity."
    )

    assert not stale.authoritative


def test_late_result_cannot_replace_stale_generation():
    started = start_identity()

    stale = (
        mark_section_generation_stale(
            started.generation
        )
    )

    with pytest.raises(
        ValueError,
        match="not currently synthesizing",
    ):
        complete_section_generation(
            stale,
            started.attempt,
            identity_provenance(),
            "Late result.",
        )


def test_irrelevant_revision_change_can_complete():
    original = identity_provenance(
        revision_number=3,
    )

    started = start_identity(
        provenance=original,
    )

    current = identity_provenance(
        revision_number=4,
    )

    generation = (
        complete_section_generation(
            started.generation,
            started.attempt,
            current,
            "Still valid.",
        )
    )

    assert generation.authoritative


def test_relevant_semantic_change_rejects_completion():
    original = identity_provenance(
        identity_notes=(
            "Protective of autonomy.",
        ),
    )

    started = start_identity(
        provenance=original,
    )

    current = identity_provenance(
        revision_number=2,
        identity_notes=(
            "Strongly duty-oriented.",
        ),
    )

    with pytest.raises(
        ValueError,
        match="inputs are no longer current",
    ):
        complete_section_generation(
            started.generation,
            started.attempt,
            current,
            "Obsolete result.",
        )


def test_late_failure_is_rejected_after_input_change():
    original = identity_provenance()

    started = start_identity(
        provenance=original,
    )

    current = identity_provenance(
        revision_number=2,
        identity_notes=(
            "Changed.",
        ),
    )

    with pytest.raises(
        ValueError,
        match="inputs are no longer current",
    ):
        fail_section_generation(
            started.generation,
            started.attempt,
            current,
            "Old request failed.",
        )


def test_old_attempt_is_rejected_after_retry():
    first = start_identity()

    second = begin_section_generation(
        first.generation,
        first.generation.provenance,
    )

    with pytest.raises(
        ValueError,
        match="superseded attempt",
    ):
        complete_section_generation(
            second.generation,
            first.attempt,
            second.generation.provenance,
            "Old result.",
        )


def test_a_b_a_does_not_revive_old_attempt():
    a = identity_provenance(
        identity_notes=(
            "State A",
        ),
    )

    first = start_identity(
        provenance=a,
    )

    b = identity_provenance(
        revision_number=2,
        identity_notes=(
            "State B",
        ),
    )

    second = begin_section_generation(
        first.generation,
        b,
    )

    a_again = identity_provenance(
        revision_number=3,
        identity_notes=(
            "State A",
        ),
    )

    third = begin_section_generation(
        second.generation,
        a_again,
    )

    with pytest.raises(
        ValueError,
        match="superseded attempt",
    ):
        complete_section_generation(
            third.generation,
            first.attempt,
            a_again,
            "Very old State A result.",
        )


def test_ready_generation_checks_current_inputs():
    started = start_identity()

    ready = (
        complete_section_generation(
            started.generation,
            started.attempt,
            identity_provenance(),
            "Generated identity.",
        )
    )

    assert ready.is_current(
        identity_provenance(
            revision_number=8,
        )
    )

    assert not ready.is_current(
        identity_provenance(
            revision_number=9,
            identity_notes=(
                "Changed.",
            ),
        )
    )


def test_empty_inner_life_cannot_be_ready_without_text():
    provenance = inner_life_provenance()

    started = begin_section_generation(
        SectionGeneration.absent(
            SynthesisOutput.INNER_LIFE
        ),
        provenance,
    )

    with pytest.raises(
        TypeError,
        match="generated section text",
    ):
        complete_section_generation(
            started.generation,
            started.attempt,
            provenance,
            None,
        )


def test_authored_inner_life_cannot_be_ready_with_none():
    provenance = inner_life_provenance(
        values=(
            "Autonomy",
        ),
    )

    started = begin_section_generation(
        SectionGeneration.absent(
            SynthesisOutput.INNER_LIFE
        ),
        provenance,
    )

    with pytest.raises(
        TypeError,
        match="generated section text",
    ):
        complete_section_generation(
            started.generation,
            started.attempt,
            provenance,
            None,
        )


def test_non_inner_life_ready_none_is_rejected():
    started = start_identity()

    with pytest.raises(
        TypeError,
        match="generated section text",
    ):
        complete_section_generation(
            started.generation,
            started.attempt,
            identity_provenance(),
            None,
        )


def test_starting_context_is_not_a_synthesis_output():
    with pytest.raises(
        ValueError,
        match="unsupported synthesis output",
    ):
        SectionGeneration.absent(
            "starting_context"
        )


def test_stale_operation_is_idempotent():
    started = start_identity()

    stale = (
        mark_section_generation_stale(
            started.generation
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
            SynthesisOutput.IDENTITY
        )
    )

    assert (
        mark_section_generation_stale(
            generation
        )
        is generation
    )
