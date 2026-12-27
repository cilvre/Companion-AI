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
from app.emotion import EMOTION_LABELS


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


def test_renderer_always_renders_inner_life_section():
    value = synthesis()

    prompt = render_runtime_prompt(
        "Rowan",
        value,
    )

    assert "INNER LIFE" in prompt

    assert (
        value.inner_life
        in prompt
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


def test_renderer_includes_emotion_declaration_contract():
    prompt = render_runtime_prompt(
        "Rowan",
        synthesis(),
    )

    assert "EMOTION DECLARATION" in prompt

    assert "[emotion:label]" in prompt

    # Every parseable label must be offered to the model, and
    # nothing outside the closed vocabulary may appear.
    label_line = next(
        line
        for line in prompt.splitlines()
        if line.startswith("neutral,")
    )
    listed = [
        token.strip()
        for token in label_line.split(",")
    ]
    assert listed == list(EMOTION_LABELS)

    # The contract must stay person-agnostic so one block serves
    # every companion: no addressee is named.
    declaration = prompt.split(
        "EMOTION DECLARATION"
    )[-1].split("-" * 60)[1]
    assert "Alex" not in declaration
    assert "user" not in declaration.lower()

    assert (
        "automatically removes the tag"
        in prompt
    )


class TestPhotoCapabilitySection:
    """Milestone-12 punch: creator-built companions shipped with no
    photo-marker guidance, so the model never learned the [photo:]
    mechanism (Ava's hand-written template has it; the creator
    renderer did not)."""

    def test_renderer_emits_photo_section_between_markers(self):
        prompt = render_runtime_prompt(
            "Rowan",
            synthesis(),
        )
        assert "{{PHOTO_CAPABILITY_BEGIN}}" in prompt
        assert "{{PHOTO_CAPABILITY_END}}" in prompt
        begin = prompt.index("{{PHOTO_CAPABILITY_BEGIN}}")
        end = prompt.index("{{PHOTO_CAPABILITY_END}}")
        assert begin < end
        section = prompt[begin:end]
        assert "[photo:" in section
        assert "PHOTOS OF YOURSELF" in section

    def test_photo_section_markers_appear_once_each(self):
        prompt = render_runtime_prompt(
            "Rowan",
            synthesis(),
        )
        assert prompt.count("{{PHOTO_CAPABILITY_BEGIN}}") == 1
        assert prompt.count("{{PHOTO_CAPABILITY_END}}") == 1

    def test_runtime_gate_drops_section_when_images_disabled(self):
        """The renderer always emits; the runtime gate decides."""
        from app.prompt import _apply_photo_capability

        prompt = render_runtime_prompt(
            "Rowan",
            synthesis(),
        )
        kept = _apply_photo_capability(
            prompt, image_enabled=True
        )
        assert "[photo:" in kept
        assert "{{PHOTO_CAPABILITY_BEGIN}}" not in kept
        dropped = _apply_photo_capability(
            prompt, image_enabled=False
        )
        assert "[photo:" not in dropped
        assert "{{PHOTO_CAPABILITY" not in dropped

def test_renderer_always_renders_generic_behavior_rules():
    """The generic anti-slop, emotional-proportionality, and
    pronoun-discipline rules are fixed renderer boilerplate: every
    generated prompt must carry them regardless of persona."""
    prompt = render_runtime_prompt(
        "Rowan",
        synthesis(),
    )

    assert "EMOTIONAL BEHAVIOR" in prompt
    assert "ADDRESS & SELF-REFERENCE" in prompt

    assert "How can I help?" in prompt
    assert "interviewer" in prompt
    assert "unsolicited advice" in prompt

    assert "second person" in prompt
    assert "Rowan is becoming" in prompt
    assert "Do not diagnose" in prompt
    assert "force flirting or romance" in prompt
