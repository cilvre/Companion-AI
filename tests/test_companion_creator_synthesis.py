import json

import pytest

from app.creator.draft import (
    CompanionCreationDraft,
    PresentationBlueprint,
    StartingContextBlueprint,
)
from app.creator.persona import (
    InnerLifeProfile,
    PersonaBlueprint,
    PersonaLevel,
    TemperamentProfile,
)
from app.creator.synthesis import (
    PersonaSynthesisResult,
    RUNTIME_TEMPLATE_MARKERS,
    SYNTHESIS_RESULT_FIELDS,
)


def draft():
    return CompanionCreationDraft(
        display_name="Rowan",
        persona=PersonaBlueprint(
            identity_summary=(
                "A private but warm person with "
                "a fiercely independent streak."
            ),
            inner_life=InnerLifeProfile(
                values=(
                    "Autonomy",
                ),
                motivations=(
                    "Understand difficult things",
                ),
            ),
            temperament=TemperamentProfile(
                warmth=PersonaLevel.HIGH,
                emotional_expressiveness=(
                    PersonaLevel.LOW
                ),
                confidence=PersonaLevel.HIGH,
                assertiveness=PersonaLevel.HIGH,
                curiosity=PersonaLevel.VERY_HIGH,
                playfulness=PersonaLevel.BALANCED,
                optimism=PersonaLevel.LOW,
                patience=PersonaLevel.HIGH,
                spontaneity=PersonaLevel.LOW,
                independence=(
                    PersonaLevel.VERY_HIGH
                ),
                traits=(
                    "Private",
                    "Skeptical",
                    "Loyal",
                ),
                notes=(
                    "Becomes analytical under pressure.",
                ),
            ),
            identity_notes=(
                (
                    "Warm with people they trust, "
                    "but strongly protective of "
                    "their independence."
                ),
            ),
        ),
        presentation=PresentationBlueprint(
            vocal_presentation="feminine",
            voice_qualities=(
                "Warm",
                "Grounded",
                "Understated",
            ),
            vocal_energy=PersonaLevel.BALANCED,
            speaking_pace="Measured",
            accent_notes="Natural English",
            notes=(
                (
                    "Gets quieter when a subject "
                    "becomes serious."
                ),
            ),
            voice_provider="some-backend",
            voice_name="rowan.wav",
        ),
        context=StartingContextBlueprint(
            relationship_state="familiar",
            user_facts=(
                "PRIVATE USER FACT SHOULD NOT LEAK",
            ),
            companion_facts=(
                "PRIVATE BIOGRAPHY SHOULD NOT LEAK",
            ),
            shared_history=(
                "PRIVATE SHARED HISTORY SHOULD NOT LEAK",
            ),
            shared_context=(
                "PRIVATE CURRENT CONTEXT SHOULD NOT LEAK",
            ),
        ),
    )


def valid_result_mapping():
    return {
        "identity": (
            "Rowan is self-possessed and independent."
        ),
        "personality": (
            "They are warm without being immediately open."
        ),
        "conversation": (
            "Their conversational style is measured."
        ),
        "relationship": (
            "Closeness does not erase their autonomy."
        ),
        "inner_life": (
            "Curiosity gives their inner life momentum."
        ),
        "presentation": (
            "Their voice is warm, grounded, and understated."
        ),
    }
















def test_synthesis_result_accepts_exact_contract():
    result = PersonaSynthesisResult.from_mapping(
        valid_result_mapping()
    )

    assert (
        result.identity
        == "Rowan is self-possessed and independent."
    )

    assert (
        result.schema_version
        == 1
    )


def test_synthesis_result_preserves_internal_paragraphs():
    value = valid_result_mapping()

    value["personality"] = (
        "\n"
        "First paragraph.\n"
        "\n"
        "Second paragraph.\n"
    )

    result = PersonaSynthesisResult.from_mapping(
        value
    )

    assert result.personality == (
        "First paragraph.\n"
        "\n"
        "Second paragraph."
    )


def test_synthesis_result_rejects_missing_field():
    value = valid_result_mapping()

    value.pop(
        "inner_life"
    )

    with pytest.raises(
        ValueError,
        match="missing field",
    ):
        PersonaSynthesisResult.from_mapping(
            value
        )


def test_synthesis_result_rejects_extra_field():
    value = valid_result_mapping()

    value[
        "invented_biography"
    ] = "No."

    with pytest.raises(
        ValueError,
        match="unknown field",
    ):
        PersonaSynthesisResult.from_mapping(
            value
        )


def test_synthesis_result_rejects_runtime_markers():
    for marker in RUNTIME_TEMPLATE_MARKERS:
        value = valid_result_mapping()

        value["identity"] = (
            f"Injected marker: {marker}"
        )

        with pytest.raises(
            ValueError,
            match="reserved runtime marker",
        ):
            PersonaSynthesisResult.from_mapping(
                value
            )


def test_synthesis_result_parses_strict_json():
    encoded = json.dumps(
        valid_result_mapping()
    )

    result = PersonaSynthesisResult.from_json(
        encoded
    )

    assert (
        result.to_mapping()
        == valid_result_mapping()
    )


def test_synthesis_result_rejects_markdown_fenced_json():
    encoded = (
        "```json\n"
        + json.dumps(
            valid_result_mapping()
        )
        + "\n```"
    )

    with pytest.raises(
        ValueError,
        match="not valid JSON",
    ):
        PersonaSynthesisResult.from_json(
            encoded
        )


def test_legacy_pending_marker_remains_reserved_for_synthesis():
    value = valid_result_mapping()

    value["identity"] = (
        "Injected {{COMPANION_PENDING}} marker."
    )

    with pytest.raises(
        ValueError,
        match="reserved runtime marker",
    ):
        PersonaSynthesisResult.from_mapping(
            value
        )


def test_synthesis_result_rejects_null_inner_life():
    value = valid_result_mapping()

    value["inner_life"] = None

    with pytest.raises(
        TypeError,
        match="inner_life",
    ):
        PersonaSynthesisResult.from_mapping(
            value
        )


def test_synthesis_result_rejects_null_inner_life_from_json():
    value = valid_result_mapping()

    value["inner_life"] = None

    with pytest.raises(
        TypeError,
        match="inner_life",
    ):
        PersonaSynthesisResult.from_json(
            json.dumps(
                value
            )
        )


def test_synthesis_result_rejects_blank_inner_life():
    value = valid_result_mapping()

    value["inner_life"] = "   "

    with pytest.raises(
        ValueError,
        match="inner_life is required",
    ):
        PersonaSynthesisResult.from_mapping(
            value
        )


def test_required_synthesis_fields_still_reject_none():
    for field_name in (
        "identity",
        "personality",
        "conversation",
        "relationship",
        "presentation",
    ):
        value = valid_result_mapping()

        value[field_name] = None

        with pytest.raises(
            TypeError,
            match=(
                f"{field_name} must be a string"
            ),
        ):
            PersonaSynthesisResult.from_mapping(
                value
            )
