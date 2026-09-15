from pathlib import Path
from unittest.mock import patch

import pytest

import app.prompt as prompt_module
from app.companion import CompanionProfile


REQUIRED_MARKERS = """
{{COMPANION_MEMORY}}
{{COMPANION_HISTORICAL}}
{{COMPANION_PENDING}}
{{SHARED_HISTORY}}
{{USER_MEMORY}}
{{MODE_INSTRUCTION}}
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
