from pathlib import Path

import pytest

from app.companion import (
    load_active_companion,
    load_companion,
)


def create_test_companion(
    root: Path,
    companion_id: str = "rowan",
):
    companion = root / companion_id

    (
        companion
        / "avatars"
    ).mkdir(
        parents=True
    )

    (
        companion
        / "prompt.md"
    ).write_text(
        "Test prompt",
        encoding="utf-8",
    )

    (
        companion
        / "avatars"
        / "neutral.png"
    ).write_bytes(b"neutral")

    (
        companion
        / "avatars"
        / "mischievous.png"
    ).write_bytes(b"mischievous")

    (
        companion
        / "companion.toml"
    ).write_text(
        f'''id = "{companion_id}"
display_name = "Rowan"

[prompt]
file = "prompt.md"

[voice]
provider = "test-provider"
name = "rowan.wav"

[avatar]
default = "avatars/neutral.png"

[avatar.variants]
mischievous = "avatars/mischievous.png"
''',
        encoding="utf-8",
    )

    return companion


def test_arbitrary_companion_loads(
    tmp_path,
):
    definitions = (
        tmp_path
        / "definitions"
    )
    data_home = (
        tmp_path
        / "data"
    )

    create_test_companion(
        definitions
    )

    profile = load_companion(
        "rowan",
        definitions_dir=definitions,
        data_home=data_home,
    )

    assert profile.id == "rowan"
    assert profile.display_name == "Rowan"

    assert (
        profile.voice_provider
        == "test-provider"
    )

    assert (
        profile.voice_name
        == "rowan.wav"
    )

    assert profile.prompt_file == (
        definitions
        / "rowan"
        / "prompt.md"
    ).resolve()

    assert profile.data_dir == (
        data_home
        / "companions"
        / "rowan"
    )

    assert profile.memory_db_path == (
        data_home
        / "companions"
        / "rowan"
        / "memory.db"
    )


def test_avatar_states_are_not_closed_enum(
    tmp_path,
):
    definitions = (
        tmp_path
        / "definitions"
    )

    create_test_companion(
        definitions
    )

    profile = load_companion(
        "rowan",
        definitions_dir=definitions,
        data_home=tmp_path / "data",
    )

    assert profile.avatar_for(
        "mischievous"
    ) == (
        definitions
        / "rowan"
        / "avatars"
        / "mischievous.png"
    ).resolve()

    assert profile.avatar_for(
        "totally-unknown-state"
    ) == profile.default_avatar


def test_active_companion_comes_from_settings(
    tmp_path,
    monkeypatch,
):
    definitions = (
        tmp_path
        / "definitions"
    )

    create_test_companion(
        definitions
    )

    settings = (
        tmp_path
        / "settings.toml"
    )

    settings.write_text(
        'active_companion = "rowan"\n',
        encoding="utf-8",
    )

    # The suite bootstrap establishes an explicit active companion
    # before app.config is imported. Remove that override here so
    # this legacy-fallback test actually exercises settings_path.
    monkeypatch.delenv(
        "COMPANION_ACTIVE_ID",
        raising=False,
    )

    profile = load_active_companion(
        settings_path=settings,
        definitions_dir=definitions,
        data_home=tmp_path / "data",
    )

    assert profile.id == "rowan"


def test_environment_can_select_active_companion(
    tmp_path,
    monkeypatch,
):
    definitions = (
        tmp_path
        / "definitions"
    )

    create_test_companion(
        definitions,
        "ember",
    )

    monkeypatch.setenv(
        "COMPANION_ACTIVE_ID",
        "ember",
    )

    profile = load_active_companion(
        definitions_dir=definitions,
        data_home=tmp_path / "data",
    )

    assert profile.id == "ember"


def test_manifest_id_must_match_directory(
    tmp_path,
):
    definitions = (
        tmp_path
        / "definitions"
    )

    companion = (
        definitions
        / "rowan"
    )

    companion.mkdir(
        parents=True
    )

    (
        companion
        / "companion.toml"
    ).write_text(
        '''id = "different"
display_name = "Rowan"
''',
        encoding="utf-8",
    )

    with pytest.raises(
        ValueError,
        match="does not match",
    ):
        load_companion(
            "rowan",
            definitions_dir=definitions,
            data_home=tmp_path / "data",
        )


def test_companion_id_cannot_escape_directory(
    tmp_path,
):
    with pytest.raises(
        ValueError,
        match="Invalid companion id",
    ):
        load_companion(
            "../ava",
            definitions_dir=tmp_path,
            data_home=tmp_path / "data",
        )
