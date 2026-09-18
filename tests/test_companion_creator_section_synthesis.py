import json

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
    SYNTHESIS_INPUT_PATHS,
    SynthesisOutput,
    binding_owner,
)
from app.creator.synthesis import (
    SectionSynthesisRequest,
    SectionSynthesisResult,
    build_section_synthesis_prompt,
)


def _valid_value(
    path,
):
    candidates = (
        PersonaLevel.BALANCED,
        (),
        "Example authored value",
        None,
    )

    for candidate in candidates:
        try:
            SemanticBinding(
                path,
                candidate,
            )
        except (
            TypeError,
            ValueError,
        ):
            continue

        return candidate

    raise AssertionError(
        f"No valid test value for {path!r}"
    )


def provenance_for(
    output,
    *,
    overrides=None,
    revision_number=1,
):
    overrides = dict(
        overrides
        or {}
    )

    paths = SYNTHESIS_INPUT_PATHS[
        output
    ]

    stage_ids = sorted({
        binding_owner(
            path
        )
        for path
        in paths
    })

    sources = []

    for stage_id in stage_ids:
        stage_paths = sorted(
            path
            for path
            in paths
            if binding_owner(
                path
            )
            == stage_id
        )

        sources.append(
            StageInputProjection(
                stage_id=stage_id,
                revision_number=(
                    revision_number
                ),
                bindings=tuple(
                    SemanticBinding(
                        path,
                        overrides.get(
                            path,
                            _valid_value(
                                path
                            ),
                        ),
                    )
                    for path
                    in stage_paths
                ),
            )
        )

    return OutputProvenance(
        output=output,
        sources=tuple(
            sources
        ),
    )


@pytest.mark.parametrize(
    "output",
    tuple(
        SynthesisOutput
    ),
)
def test_request_contains_only_authorized_output_fields(
    output,
):
    request = SectionSynthesisRequest(
        provenance_for(
            output
        )
    )

    payload = request.to_payload()

    expected_keys = {
        path.rsplit(
            ".",
            1,
        )[-1]
        for path
        in SYNTHESIS_INPUT_PATHS[
            output
        ]
    }

    assert payload[
        "schema_version"
    ] == 1

    assert payload[
        "output"
    ] == output.value

    assert set(
        payload[
            "inputs"
        ]
    ) == expected_keys

    serialized = json.dumps(
        payload
    )

    assert "revision_number" not in serialized
    assert "stage_id" not in serialized


def test_identity_request_cannot_see_personality_inputs():
    payload = (
        SectionSynthesisRequest(
            provenance_for(
                SynthesisOutput.IDENTITY
            )
        )
        .to_payload()
    )

    assert set(
        payload[
            "inputs"
        ]
    ) == {
        "display_name",
        "identity_summary",
        "identity_notes",
    }

    assert (
        "presence_traits"
        not in payload[
            "inputs"
        ]
    )


def test_personality_request_sees_presence_not_identity():
    payload = (
        SectionSynthesisRequest(
            provenance_for(
                SynthesisOutput.PERSONALITY
            )
        )
        .to_payload()
    )

    assert (
        "presence_traits"
        in payload[
            "inputs"
        ]
    )

    assert (
        "identity_notes"
        not in payload[
            "inputs"
        ]
    )

    assert (
        "identity_summary"
        not in payload[
            "inputs"
        ]
    )


def test_presentation_request_has_no_concrete_voice_selection():
    payload = (
        SectionSynthesisRequest(
            provenance_for(
                SynthesisOutput.PRESENTATION
            )
        )
        .to_payload()
    )

    assert (
        "voice_provider"
        not in payload[
            "inputs"
        ]
    )

    assert (
        "voice_name"
        not in payload[
            "inputs"
        ]
    )


def test_levels_serialize_as_plain_numbers():
    request = SectionSynthesisRequest(
        provenance_for(
            SynthesisOutput.PERSONALITY,
            overrides={
                "persona.temperament.warmth": (
                    PersonaLevel.HIGH
                ),
            },
        )
    )

    payload = request.to_payload()

    assert (
        payload[
            "inputs"
        ][
            "warmth"
        ]
        == int(
            PersonaLevel.HIGH
        )
    )


@pytest.mark.parametrize(
    "output",
    tuple(
        output
        for output
        in SynthesisOutput
        if output
        is not SynthesisOutput.INNER_LIFE
    ),
)
def test_required_section_result_accepts_exact_one_field(
    output,
):
    request = SectionSynthesisRequest(
        provenance_for(
            output
        )
    )

    result = (
        SectionSynthesisResult.from_mapping(
            request,
            {
                output.value: (
                    "\nDistinctive prose.  \n"
                ),
            },
        )
    )

    assert result.output is output
    assert (
        result.text
        == "Distinctive prose."
    )

    assert result.to_mapping() == {
        output.value: (
            "Distinctive prose."
        ),
    }


def test_section_result_rejects_missing_field():
    request = SectionSynthesisRequest(
        provenance_for(
            SynthesisOutput.IDENTITY
        )
    )

    with pytest.raises(
        ValueError,
        match="missing field",
    ):
        SectionSynthesisResult.from_mapping(
            request,
            {},
        )


def test_section_result_rejects_extra_field():
    request = SectionSynthesisRequest(
        provenance_for(
            SynthesisOutput.IDENTITY
        )
    )

    with pytest.raises(
        ValueError,
        match="unknown field",
    ):
        SectionSynthesisResult.from_mapping(
            request,
            {
                "identity": "Identity.",
                "personality": (
                    "Should not be here."
                ),
            },
        )


def test_section_result_parses_strict_json():
    request = SectionSynthesisRequest(
        provenance_for(
            SynthesisOutput.CONVERSATION
        )
    )

    result = (
        SectionSynthesisResult.from_json(
            request,
            (
                '{"conversation":'
                '"Dry, concise, and curious."}'
            ),
        )
    )

    assert (
        result.text
        == "Dry, concise, and curious."
    )


def test_section_result_rejects_markdown_fenced_json():
    request = SectionSynthesisRequest(
        provenance_for(
            SynthesisOutput.IDENTITY
        )
    )

    with pytest.raises(
        ValueError,
        match="not valid JSON",
    ):
        SectionSynthesisResult.from_json(
            request,
            (
                '```json\n'
                '{"identity":"Identity."}\n'
                '```'
            ),
        )


def test_section_result_rejects_runtime_marker():
    request = SectionSynthesisRequest(
        provenance_for(
            SynthesisOutput.IDENTITY
        )
    )

    with pytest.raises(
        ValueError,
        match="reserved runtime marker",
    ):
        SectionSynthesisResult.from_mapping(
            request,
            {
                "identity": (
                    "Identity {{USER_MEMORY}}"
                ),
            },
        )


def test_empty_inner_life_requires_null():
    request = SectionSynthesisRequest(
        provenance_for(
            SynthesisOutput.INNER_LIFE
        )
    )

    assert request.empty_inputs

    result = (
        SectionSynthesisResult.from_mapping(
            request,
            {
                "inner_life": None,
            },
        )
    )

    assert result.text is None

    with pytest.raises(
        ValueError,
        match="must return null",
    ):
        SectionSynthesisResult.from_mapping(
            request,
            {
                "inner_life": (
                    "Invented inner life."
                ),
            },
        )


def test_authored_inner_life_requires_text():
    request = SectionSynthesisRequest(
        provenance_for(
            SynthesisOutput.INNER_LIFE,
            overrides={
                "persona.inner_life.values": (
                    "Autonomy",
                ),
            },
        )
    )

    assert not request.empty_inputs

    with pytest.raises(
        ValueError,
        match="must return text",
    ):
        SectionSynthesisResult.from_mapping(
            request,
            {
                "inner_life": None,
            },
        )

    result = (
        SectionSynthesisResult.from_mapping(
            request,
            {
                "inner_life": (
                    "Values autonomy."
                ),
            },
        )
    )

    assert (
        result.text
        == "Values autonomy."
    )


def test_non_inner_life_result_rejects_null():
    request = SectionSynthesisRequest(
        provenance_for(
            SynthesisOutput.IDENTITY
        )
    )

    with pytest.raises(
        TypeError,
        match="must be a string",
    ):
        SectionSynthesisResult.from_mapping(
            request,
            {
                "identity": None,
            },
        )


@pytest.mark.parametrize(
    "output",
    tuple(
        output
        for output
        in SynthesisOutput
        if output
        is not SynthesisOutput.INNER_LIFE
    ),
)
def test_prompt_requests_only_one_result_field(
    output,
):
    request = SectionSynthesisRequest(
        provenance_for(
            output
        )
    )

    prompt = build_section_synthesis_prompt(
        request
    )

    assert (
        '"output": '
        f'"{output.value}"'
        in prompt
    )

    assert "exactly one field" in prompt

    for other in SynthesisOutput:
        if other is output:
            continue

        assert (
            f'"{other.value}":'
            not in prompt
        )


def test_empty_inner_life_prompt_requires_exact_null():
    request = SectionSynthesisRequest(
        provenance_for(
            SynthesisOutput.INNER_LIFE
        )
    )

    prompt = build_section_synthesis_prompt(
        request
    )

    assert (
        '{"inner_life":null}'
        in prompt
    )


def test_relationship_prompt_keeps_style_separate_from_history():
    request = SectionSynthesisRequest(
        provenance_for(
            SynthesisOutput.RELATIONSHIP
        )
    )

    prompt = build_section_synthesis_prompt(
        request
    )

    assert (
        "not evidence that any relationship "
        "event or shared history occurred"
        in prompt
    )


def test_presentation_prompt_forbids_backend_details():
    request = SectionSynthesisRequest(
        provenance_for(
            SynthesisOutput.PRESENTATION
        )
    )

    prompt = build_section_synthesis_prompt(
        request
    )

    assert "provider names" in prompt
    assert "voice IDs" in prompt
