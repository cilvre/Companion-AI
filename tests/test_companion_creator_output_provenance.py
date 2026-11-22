import pytest

from app.creator.output_provenance import (
    OutputProvenance,
    SemanticBinding,
    StageInputProjection,
)
from app.creator.persona import (
    PersonaLevel,
)
from app.creator.section_ownership import (
    SynthesisOutput,
)


def identity_provenance(
    *,
    revision_number=1,
    display_name="Mara",
    identity_summary="Quiet and self-possessed.",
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
                        identity_summary,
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
                        display_name,
                    ),
                ),
            ),
        ),
    )


def personality_provenance(
    *,
    basics_revision=1,
    personality_revision=1,
    presence_traits=("Quiet",),
    warmth=PersonaLevel.BALANCED,
):
    return OutputProvenance(
        output=SynthesisOutput.PERSONALITY,
        sources=(
            StageInputProjection(
                stage_id="basics",
                revision_number=basics_revision,
                bindings=(
                    SemanticBinding(
                        (
                            "persona.temperament."
                            "presence_traits"
                        ),
                        presence_traits,
                    ),
                ),
            ),
            StageInputProjection(
                stage_id="personality",
                revision_number=(
                    personality_revision
                ),
                bindings=(
                    SemanticBinding(
                        (
                            "persona.temperament."
                            "assertiveness"
                        ),
                        PersonaLevel.BALANCED,
                    ),
                    SemanticBinding(
                        (
                            "persona.temperament."
                            "confidence"
                        ),
                        PersonaLevel.BALANCED,
                    ),
                    SemanticBinding(
                        (
                            "persona.temperament."
                            "curiosity"
                        ),
                        PersonaLevel.BALANCED,
                    ),
                    SemanticBinding(
                        (
                            "persona.temperament."
                            "emotional_expressiveness"
                        ),
                        PersonaLevel.BALANCED,
                    ),
                    SemanticBinding(
                        (
                            "persona.temperament."
                            "independence"
                        ),
                        PersonaLevel.BALANCED,
                    ),
                    SemanticBinding(
                        "persona.temperament.notes",
                        (),
                    ),
                    SemanticBinding(
                        (
                            "persona.temperament."
                            "optimism"
                        ),
                        PersonaLevel.BALANCED,
                    ),
                    SemanticBinding(
                        (
                            "persona.temperament."
                            "patience"
                        ),
                        PersonaLevel.BALANCED,
                    ),
                    SemanticBinding(
                        (
                            "persona.temperament."
                            "playfulness"
                        ),
                        PersonaLevel.BALANCED,
                    ),
                    SemanticBinding(
                        (
                            "persona.temperament."
                            "spontaneity"
                        ),
                        PersonaLevel.BALANCED,
                    ),
                    SemanticBinding(
                        "persona.temperament.traits",
                        (),
                    ),
                    SemanticBinding(
                        "persona.temperament.warmth",
                        warmth,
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
    paths = {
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
                    in paths.items()
                ),
            ),
        ),
    )


def test_identity_provenance_contains_only_identity_inputs():
    provenance = identity_provenance()

    paths = {
        binding.path
        for source
        in provenance.sources
        for binding
        in source.bindings
    }

    assert paths == {
        "identity.display_name",
        "persona.identity_summary",
        "persona.identity_notes",
    }

    assert (
        "persona.temperament.presence_traits"
        not in paths
    )


def test_personality_provenance_has_two_source_stages():
    provenance = personality_provenance()

    assert {
        source.stage_id
        for source
        in provenance.sources
    } == {
        "basics",
        "personality",
    }


def test_revision_number_does_not_change_semantic_inputs():
    first = personality_provenance(
        basics_revision=3,
    )

    second = personality_provenance(
        basics_revision=4,
    )

    assert first != second
    assert first.same_inputs(
        second
    )


def test_presence_change_changes_personality_inputs():
    first = personality_provenance(
        presence_traits=(
            "Quiet",
        ),
    )

    second = personality_provenance(
        presence_traits=(
            "Energetic",
        ),
    )

    assert not first.same_inputs(
        second
    )


def test_identity_note_change_changes_identity_inputs():
    first = identity_provenance(
        identity_notes=(
            "Protective of autonomy.",
        ),
    )

    second = identity_provenance(
        identity_notes=(
            "Strongly duty-oriented.",
        ),
    )

    assert not first.same_inputs(
        second
    )


def test_foreign_stage_binding_is_rejected():
    with pytest.raises(
        ValueError,
        match="belongs to stage",
    ):
        StageInputProjection(
            stage_id="basics",
            revision_number=1,
            bindings=(
                SemanticBinding(
                    (
                        "persona.conversation."
                        "teasing"
                    ),
                    PersonaLevel.BALANCED,
                ),
            ),
        )


def test_output_requires_complete_input_paths():
    with pytest.raises(
        ValueError,
        match="missing required synthesis inputs",
    ):
        OutputProvenance(
            output=SynthesisOutput.IDENTITY,
            sources=(
                StageInputProjection(
                    stage_id="basics",
                    revision_number=1,
                    bindings=(
                        SemanticBinding(
                            "persona.identity_summary",
                            "Quiet and self-possessed.",
                        ),
                    ),
                ),
                StageInputProjection(
                    stage_id="naming",
                    revision_number=1,
                    bindings=(
                        SemanticBinding(
                            "identity.display_name",
                            "Mara",
                        ),
                    ),
                ),
            ),
        )


@pytest.mark.parametrize(
    "value",
    [
        True,
        3,
        3.5,
        ["Quiet"],
        {"value": "Quiet"},
    ],
)
def test_semantic_binding_rejects_mutable_or_raw_values(
    value,
):
    with pytest.raises(
        (
            TypeError,
            ValueError,
        )
    ):
        SemanticBinding(
            "persona.temperament.warmth",
            value,
        )


def test_empty_inner_life_projection_is_explicit():
    provenance = inner_life_provenance()

    assert provenance.is_empty


def test_authored_inner_life_projection_is_not_empty():
    provenance = inner_life_provenance(
        values=(
            "Autonomy",
        ),
    )

    assert not provenance.is_empty


def test_semantic_binding_validates_value_against_path():
    with pytest.raises(
        TypeError,
        match="PersonaLevel",
    ):
        SemanticBinding(
            "persona.temperament.warmth",
            "high",
        )

    with pytest.raises(
        TypeError,
        match="tuple",
    ):
        SemanticBinding(
            "persona.identity_notes",
            "A note",
        )

    with pytest.raises(
        TypeError,
        match="nonblank text",
    ):
        SemanticBinding(
            "identity.display_name",
            None,
        )
