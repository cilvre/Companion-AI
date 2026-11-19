from pathlib import Path
from unittest.mock import patch

import pytest

import app.prompt as prompt_module
from app.companion import CompanionProfile


REQUIRED_MARKERS = """
{{COMPANION_MEMORY}}
{{COMPANION_HISTORICAL}}
{{SHARED_HISTORY}}
{{SHARED_CONTEXT}}
{{USER_MEMORY}}
""".strip()


def make_profile(
    tmp_path,
    prompt_text,
):
    definition_dir = (
        tmp_path
        / "companions"
        / "rowan"
    )

    definition_dir.mkdir(
        parents=True
    )

    prompt_file = (
        definition_dir
        / "prompt.md"
    )

    prompt_file.write_text(
        prompt_text,
        encoding="utf-8",
    )

    return CompanionProfile(
        id="rowan",
        display_name="Rowan",
        definition_dir=definition_dir,
        data_dir=tmp_path / "data",
        prompt_file=prompt_file,
    )


def test_prompt_is_loaded_from_active_companion(
    tmp_path,
):
    profile = make_profile(
        tmp_path,
        "ROWAN PROMPT\n\n"
        + REQUIRED_MARKERS,
    )

    with patch.object(
        prompt_module,
        "ACTIVE_COMPANION",
        profile,
    ):
        prompt = (
            prompt_module
            ._load_companion_prompt_template()
        )

    assert "ROWAN PROMPT" in prompt


def test_prompt_requires_runtime_markers(
    tmp_path,
):
    profile = make_profile(
        tmp_path,
        "Incomplete prompt.",
    )

    with patch.object(
        prompt_module,
        "ACTIVE_COMPANION",
        profile,
    ):
        with pytest.raises(
            ValueError,
            match="missing required runtime markers",
        ):
            (
                prompt_module
                ._load_companion_prompt_template()
            )


def test_companion_without_prompt_fails(
    tmp_path,
):
    profile = CompanionProfile(
        id="rowan",
        display_name="Rowan",
        definition_dir=tmp_path,
        data_dir=tmp_path / "data",
    )

    with patch.object(
        prompt_module,
        "ACTIVE_COMPANION",
        profile,
    ):
        with pytest.raises(
            RuntimeError,
            match="no prompt file",
        ):
            (
                prompt_module
                ._load_companion_prompt_template()
            )


def _photo_template():
    return (
        "HEAD\n"
        "{{PHOTO_CAPABILITY_BEGIN}}\n"
        "PHOTO SECTION TEXT\n"
        "{{PHOTO_CAPABILITY_END}}\n"
        "TAIL\n"
    )


def test_photo_section_kept_when_enabled():
    from app.prompt import _apply_photo_capability

    result = _apply_photo_capability(
        _photo_template(), image_enabled=True
    )
    assert "PHOTO SECTION TEXT" in result
    assert "PHOTO_CAPABILITY" not in result
    assert "HEAD" in result and "TAIL" in result


def test_photo_section_dropped_when_disabled():
    from app.prompt import _apply_photo_capability

    result = _apply_photo_capability(
        _photo_template(), image_enabled=False
    )
    assert "PHOTO SECTION TEXT" not in result
    assert "PHOTO_CAPABILITY" not in result
    assert "HEAD" in result and "TAIL" in result


def test_prompt_without_photo_markers_unchanged():
    from app.prompt import _apply_photo_capability

    template = "NO PHOTOS HERE\n"
    assert (
        _apply_photo_capability(template, image_enabled=False)
        == template
    )


def test_unpaired_photo_markers_raise():
    from app.prompt import _apply_photo_capability

    try:
        _apply_photo_capability(
            "A\n{{PHOTO_CAPABILITY_BEGIN}}\nB\n",
            image_enabled=True,
        )
    except ValueError as exc:
        assert "without" in str(exc)
    else:
        raise AssertionError("expected ValueError")
