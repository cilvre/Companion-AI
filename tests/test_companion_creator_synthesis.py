import json

import pytest

from app.creator.draft import (
    CompanionCreationDraft,
    PresentationBlueprint,
    StartingContextBlueprint,
)
from app.creator.persona import (
    PersonaBlueprint,
    PersonaLevel,
    TemperamentProfile,
)
from app.creator.synthesis import (
    PersonaSynthesisRequest,
    PersonaSynthesisResult,
    RUNTIME_TEMPLATE_MARKERS,
    SYNTHESIS_RESULT_FIELDS,
    build_synthesis_prompt,
)


def draft():
    return CompanionCreationDraft(
        display_name="Rowan",
        persona=PersonaBlueprint(
            identity_summary=(
                "A private but warm person with "
                "a fiercely independent streak."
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


def test_request_from_draft_excludes_starting_context():
    request = PersonaSynthesisRequest.from_draft(
        draft()
    )

    payload = request.to_payload()

    serialized = json.dumps(
        payload
    )

    assert "PRIVATE USER FACT" not in serialized
    assert "PRIVATE BIOGRAPHY" not in serialized
    assert "PRIVATE SHARED HISTORY" not in serialized
    assert "PRIVATE CURRENT CONTEXT" not in serialized

    assert "context" not in payload


def test_request_excludes_concrete_voice_backend_selection():
    request = PersonaSynthesisRequest.from_draft(
        draft()
    )

    payload = request.to_payload()

    serialized = json.dumps(
        payload
    )

    assert "some-backend" not in serialized
    assert "rowan.wav" not in serialized

    assert (
        "voice_provider"
        not in payload["presentation"]
    )

    assert (
        "voice_name"
        not in payload["presentation"]
    )


def test_request_serializes_levels_as_plain_numbers():
    request = PersonaSynthesisRequest.from_draft(
        draft()
    )

    payload = request.to_payload()

    assert (
        payload["temperament"]["warmth"]
        == 4
    )

    assert (
        payload["temperament"]["independence"]
        == 5
    )

    assert isinstance(
        payload["temperament"]["warmth"],
        int,
    )


def test_request_preserves_distinctive_trait_combinations():
    request = PersonaSynthesisRequest.from_draft(
        draft()
    )

    payload = request.to_payload()

    assert (
        payload["temperament"]["traits"]
        == [
            "Private",
            "Skeptical",
            "Loyal",
        ]
    )

    assert (
        payload["identity_notes"]
        == [
            (
                "Warm with people they trust, "
                "but strongly protective of "
                "their independence."
            )
        ]
    )


def test_canonical_prompt_excludes_starting_context():
    request = PersonaSynthesisRequest.from_draft(
        draft()
    )

    prompt = build_synthesis_prompt(
        request
    )

    assert "PRIVATE USER FACT" not in prompt
    assert "PRIVATE BIOGRAPHY" not in prompt
    assert "PRIVATE SHARED HISTORY" not in prompt
    assert "PRIVATE CURRENT CONTEXT" not in prompt


def test_canonical_prompt_forbids_invented_history():
    prompt = build_synthesis_prompt(
        PersonaSynthesisRequest.from_draft(
            draft()
        )
    )

    assert (
        "Do not invent biography"
        in prompt
    )

    assert (
        "Do not infer factual history"
        in prompt
    )

    assert (
        "Do not smooth the person into "
        "a generic agreeable"
        in prompt
    )


def test_canonical_prompt_requires_exact_json_shape():
    prompt = build_synthesis_prompt(
        PersonaSynthesisRequest.from_draft(
            draft()
        )
    )

    assert "Return JSON only" in prompt

    for field_name in (
        SYNTHESIS_RESULT_FIELDS
    ):
        assert field_name in prompt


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


def test_synthesis_result_allows_absent_inner_life():
    value = valid_result_mapping()

    value["inner_life"] = None

    result = (
        PersonaSynthesisResult
        .from_mapping(
            value
        )
    )

    assert result.inner_life is None

    assert (
        result.to_mapping()
        == value
    )


def test_synthesis_result_parses_null_inner_life_from_json():
    value = valid_result_mapping()

    value["inner_life"] = None

    result = (
        PersonaSynthesisResult
        .from_json(
            json.dumps(
                value
            )
        )
    )

    assert result.inner_life is None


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


def test_canonical_prompt_enforces_domain_boundaries():
    prompt = build_synthesis_prompt(
        PersonaSynthesisRequest.from_draft(
            draft()
        )
    )

    assert (
        "structured input domains as source boundaries"
        in prompt
    )

    assert (
        "Do not fill a missing or empty domain "
        "by borrowing, extrapolating, or inventing "
        "content from another domain."
        in prompt
    )

    assert (
        "Identity may summarize the identity summary "
        "and the overall authored design"
        in prompt
    )


def test_canonical_prompt_requires_null_for_empty_inner_life():
    from dataclasses import replace

    from app.creator.persona import (
        InnerLifeProfile,
    )

    request = (
        PersonaSynthesisRequest.from_draft(
            draft()
        )
    )

    empty_persona = replace(
        request.persona,
        inner_life=InnerLifeProfile(),
    )

    request = replace(
        request,
        persona=empty_persona,
    )

    assert request.to_payload()[
        "inner_life"
    ] == {
        "values": [],
        "motivations": [],
        "interest_themes": [],
        "preferences": [],
        "quirks": [],
        "notes": [],
    }

    prompt = build_synthesis_prompt(
        request
    )

    assert (
        '"inner_life": null'
        in prompt
    )

    assert (
        "Do not infer or invent inner-life content "
        "from identity, temperament, conversation "
        "style, relationship style, identity notes, "
        "or presentation."
        in prompt
    )


def test_canonical_prompt_requires_string_for_authored_inner_life():
    from dataclasses import replace

    from app.creator.persona import (
        InnerLifeProfile,
    )

    request = (
        PersonaSynthesisRequest.from_draft(
            draft()
        )
    )

    authored_persona = replace(
        request.persona,
        inner_life=InnerLifeProfile(
            values=(
                "Autonomy",
            ),
            motivations=(
                "Understand difficult things",
            ),
        ),
    )

    request = replace(
        request,
        persona=authored_persona,
    )

    payload = request.to_payload()

    assert any(
        payload[
            "inner_life"
        ].values()
    )

    prompt = build_synthesis_prompt(
        request
    )

    assert (
        "Return inner_life as a JSON string "
        "synthesized only from those inner_life fields."
        in prompt
    )

    assert (
        "Do not add values, motivations, interests, "
        "preferences, quirks, beliefs, or internal "
        "drives that are not represented there."
        in prompt
    )


def test_canonical_prompt_documents_nullable_inner_life():
    prompt = build_synthesis_prompt(
        PersonaSynthesisRequest.from_draft(
            draft()
        )
    )

    assert (
        "inner_life: string or null "
        "according to the inner-life rule above"
        in prompt
    )

    assert (
        "Return exactly these six string fields"
        not in prompt
    )


def test_request_serializes_owned_fields_without_global_notes():
    from dataclasses import replace

    value = draft()
    value = replace(value, persona=replace(
        value.persona,
        temperament=replace(value.persona.temperament, presence_traits=("Quiet",)),
    ))
    payload = PersonaSynthesisRequest.from_draft(value).to_payload()
    assert payload["schema_version"] == 2
    assert "custom_notes" not in payload
    assert payload["identity_notes"] == list(value.persona.identity_notes)
    assert payload["temperament"]["presence_traits"] == ["Quiet"]
    assert payload["temperament"]["traits"] == list(value.persona.temperament.traits)
