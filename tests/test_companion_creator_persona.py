from dataclasses import fields

import pytest

from app.creator.persona import (
    ConversationProfile,
    InnerLifeProfile,
    PersonaBlueprint,
    PersonaLevel,
    RelationshipProfile,
    TemperamentProfile,
)


def test_persona_defaults_are_balanced():
    persona = PersonaBlueprint(
        identity_summary=(
            "A thoughtful independent companion."
        )
    )

    assert (
        persona.temperament.warmth
        is PersonaLevel.BALANCED
    )

    assert (
        persona.conversation.directness
        is PersonaLevel.BALANCED
    )

    assert (
        persona.relationship.autonomy
        is PersonaLevel.BALANCED
    )


def test_numeric_levels_are_coerced_to_enum():
    temperament = TemperamentProfile(
        warmth=5,
        confidence=4,
        spontaneity=2,
    )

    assert (
        temperament.warmth
        is PersonaLevel.VERY_HIGH
    )

    assert (
        temperament.confidence
        is PersonaLevel.HIGH
    )

    assert (
        temperament.spontaneity
        is PersonaLevel.LOW
    )


def test_out_of_range_level_is_rejected():
    with pytest.raises(
        ValueError,
        match="between 1 and 5",
    ):
        TemperamentProfile(
            warmth=6
        )


def test_boolean_is_not_accepted_as_level():
    with pytest.raises(
        TypeError,
        match="PersonaLevel",
    ):
        ConversationProfile(
            directness=True
        )


def test_identity_summary_is_normalized():
    persona = PersonaBlueprint(
        identity_summary=(
            "  Curious   and   self-directed.  "
        )
    )

    assert (
        persona.identity_summary
        == "Curious and self-directed."
    )


def test_identity_summary_is_required():
    with pytest.raises(
        ValueError,
        match="identity_summary is required",
    ):
        PersonaBlueprint(
            identity_summary="   "
        )


def test_persona_text_items_are_normalized():
    persona = PersonaBlueprint(
        identity_summary="Independent companion.",
        temperament=TemperamentProfile(
            traits=[
                " dry   sense of humor ",
                " quietly confident ",
            ],
        ),
        inner_life=InnerLifeProfile(
            values=[
                " curiosity ",
                " personal   autonomy ",
            ],
        ),
    )

    assert persona.temperament.traits == (
        "dry sense of humor",
        "quietly confident",
    )

    assert persona.inner_life.values == (
        "curiosity",
        "personal autonomy",
    )


def test_blank_persona_item_is_rejected():
    with pytest.raises(
        ValueError,
        match="blank entries",
    ):
        RelationshipProfile(
            boundaries=[
                "respect personal space",
                "   ",
            ]
        )


def test_relationship_dimensions_can_be_independent():
    relationship = RelationshipProfile(
        closeness=5,
        affection=5,
        challenge=4,
        autonomy=5,
    )

    assert (
        relationship.closeness
        is PersonaLevel.VERY_HIGH
    )

    assert (
        relationship.affection
        is PersonaLevel.VERY_HIGH
    )

    assert (
        relationship.challenge
        is PersonaLevel.HIGH
    )

    assert (
        relationship.autonomy
        is PersonaLevel.VERY_HIGH
    )


def test_persona_schema_does_not_store_memory_domains():
    persona_fields = {
        item.name
        for item in fields(
            PersonaBlueprint
        )
    }

    assert "user_memories" not in persona_fields
    assert "companion_memories" not in persona_fields
    assert "shared_memories" not in persona_fields


def test_persona_schema_version_is_stable():
    persona = PersonaBlueprint(
        identity_summary="A companion."
    )

    assert persona.schema_version == 1


def test_identity_notes_and_presence_traits_are_normalized():
    persona = PersonaBlueprint(
        identity_summary="A companion.",
        identity_notes=["  Fundamentally   independent. "],
        temperament=TemperamentProfile(presence_traits=[" quietly   intense "]),
    )
    assert persona.identity_notes == ("Fundamentally independent.",)
    assert persona.temperament.presence_traits == ("quietly intense",)
    assert "custom_notes" not in {item.name for item in fields(PersonaBlueprint)}
    with pytest.raises(TypeError):
        PersonaBlueprint(identity_summary="A companion.", custom_notes=("Old input",))


@pytest.mark.parametrize("value", ["not a collection", ("",), (42,)])
def test_new_owned_collections_reject_invalid_values(value):
    with pytest.raises((TypeError, ValueError)):
        PersonaBlueprint(identity_summary="A companion.", identity_notes=value)
    with pytest.raises((TypeError, ValueError)):
        TemperamentProfile(presence_traits=value)
