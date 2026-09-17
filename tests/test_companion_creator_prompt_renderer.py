import pytest

from app.companion_creation import (
    CompanionSeed,
    _validate_creation_seed,
)
from app.creator.prompt_renderer import (
    render_runtime_prompt,
)
from app.creator.synthesis import (
    PersonaSynthesisResult,
    RUNTIME_TEMPLATE_MARKERS,
)


def synthesis():
    return PersonaSynthesisResult(
        identity=(
            "Rowan is a self-possessed and "
            "independent person."
        ),
        personality=(
            "They are warm without being "
            "immediately open, skeptical without "
            "being reflexively contrary, and deeply "
            "curious."
        ),
        conversation=(
            "Their conversational style is measured "
            "and precise, with questions arising from "
            "genuine curiosity rather than a need to "
            "fill silence."
        ),
        relationship=(
            "They allow closeness to develop without "
            "giving up their independent judgment."
        ),
        inner_life=(
            "Their curiosity gives them a rich inner "
            "life, and they are strongly drawn toward "
            "understanding difficult things."
        ),
        presentation=(
            "Their spoken presence is warm, grounded, "
            "and understated."
        ),
    )


def test_renderer_includes_synthesized_persona_sections():
    prompt = render_runtime_prompt(
        "Rowan",
        synthesis(),
    )

    assert (
        "IDENTITY"
        in prompt
    )

    assert (
        synthesis().identity
        in prompt
    )

    assert (
        synthesis().personality
        in prompt
    )

    assert (
        synthesis().conversation
        in prompt
    )

    assert (
        synthesis().relationship
        in prompt
    )

    assert (
        synthesis().inner_life
        in prompt
    )

    assert (
        synthesis().presentation
        in prompt
    )


def test_renderer_normalizes_display_name():
    prompt = render_runtime_prompt(
        "  Rowan   Vale ",
        synthesis(),
    )

    assert prompt.startswith(
        "You are Rowan Vale."
    )


def test_renderer_contains_each_runtime_marker_once():
    prompt = render_runtime_prompt(
        "Rowan",
        synthesis(),
    )

    for marker in RUNTIME_TEMPLATE_MARKERS:
        assert (
            prompt.count(
                marker
            )
            == 1
        )


def test_renderer_passes_authoritative_creation_validator():
    prompt = render_runtime_prompt(
        "Rowan",
        synthesis(),
    )

    seed = CompanionSeed(
        id="rowan",
        display_name="Rowan",
        prompt_template=prompt,
    )

    _validate_creation_seed(
        seed
    )


def test_relationship_guidance_is_not_shared_history_evidence():
    prompt = render_runtime_prompt(
        "Rowan",
        synthesis(),
    )

    assert (
        "Relationship guidance describes how "
        "you tend to approach closeness"
        in prompt
    )

    assert (
        "It is not evidence that any "
        "particular shared event occurred."
        in prompt
    )


def test_renderer_forbids_invented_shared_experiences():
    prompt = render_runtime_prompt(
        "Rowan",
        synthesis(),
    )

    assert (
        "Do not invent shared experiences."
        in prompt
    )

    assert (
        "Keep established facts separate from "
        "conversational improvisation."
        in prompt
    )


def test_renderer_excludes_pending_memory_context():
    prompt = render_runtime_prompt(
        "Rowan",
        synthesis(),
    )

    assert (
        "{{COMPANION_PENDING}}"
        not in prompt
    )

    assert (
        "Proposed facts awaiting approval"
        not in prompt
    )

    assert (
        "Proposed facts are not established canon."
        not in prompt
    )


def test_presentation_does_not_encourage_stage_directions():
    prompt = render_runtime_prompt(
        "Rowan",
        synthesis(),
    )

    assert (
        "Do not narrate or announce these qualities"
        in prompt
    )

    assert (
        "do not insert stage directions"
        in prompt
    )


def test_renderer_does_not_contain_starting_context_placeholders():
    prompt = render_runtime_prompt(
        "Rowan",
        synthesis(),
    )

    assert (
        "context.user_facts"
        not in prompt
    )

    assert (
        "context.companion_facts"
        not in prompt
    )

    assert (
        "context.shared_context"
        not in prompt
    )


def test_renderer_rejects_unstructured_synthesis():
    with pytest.raises(
        TypeError,
        match="PersonaSynthesisResult",
    ):
        render_runtime_prompt(
            "Rowan",
            {},
        )


def test_renderer_requires_display_name():
    with pytest.raises(
        ValueError,
        match="display_name is required",
    ):
        render_runtime_prompt(
            "   ",
            synthesis(),
        )


def test_renderer_omits_absent_inner_life_section():
    value = synthesis().to_mapping()

    value["inner_life"] = None

    without_inner_life = (
        PersonaSynthesisResult
        .from_mapping(
            value
        )
    )

    prompt = render_runtime_prompt(
        "Rowan",
        without_inner_life,
    )

    assert "INNER LIFE" not in prompt

    assert (
        "Curiosity gives them a rich inner life"
        not in prompt
    )

    assert "VOICE & PRESENTATION" in prompt
    assert "RELATIONSHIP GUIDANCE" in prompt

    for marker in RUNTIME_TEMPLATE_MARKERS:
        assert (
            prompt.count(
                marker
            )
            == 1
        )


def test_renderer_still_includes_authored_inner_life():
    prompt = render_runtime_prompt(
        "Rowan",
        synthesis(),
    )

    assert "INNER LIFE" in prompt

    assert (
        synthesis().inner_life
        in prompt
    )
