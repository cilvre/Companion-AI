from pathlib import Path

import pytest

from app.companion_creation import (
    CompanionCreationConflict,
    normalize_companion_id,
    normalize_display_name,
    validate_new_companion_identity,
)


def write_companion(
    definitions_dir,
    companion_id,
    display_name,
):
    directory = (
        definitions_dir
        / companion_id
    )

    directory.mkdir(
        parents=True
    )

    (
        directory
        / "companion.toml"
    ).write_text(
        (
            f'id = "{companion_id}"\n'
            f'display_name = "{display_name}"\n'
        ),
        encoding="utf-8",
    )


def test_companion_id_is_case_normalized():
    assert (
        normalize_companion_id("Rowan")
        == "rowan"
    )


def test_display_name_normalizes_case_and_spacing():
    assert (
        normalize_display_name(
            "  Rowan   Vale  "
        )
        == "rowan vale"
    )


def test_new_identity_returns_normalized_paths(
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

    identity = validate_new_companion_identity(
        "Rowan",
        "  Rowan Vale  ",
        definitions_dir=definitions,
        data_home=data_home,
    )

    assert identity.id == "rowan"
    assert identity.display_name == "Rowan Vale"

    assert identity.definition_dir == (
        definitions
        / "rowan"
    )

    assert identity.data_dir == (
        data_home
        / "companions"
        / "rowan"
    )

    # Preflight must not create anything.
    assert not definitions.exists()
    assert not data_home.exists()


def test_existing_definition_id_halts(
    tmp_path,
):
    definitions = (
        tmp_path
        / "definitions"
    )

    write_companion(
        definitions,
        "rowan",
        "Rowan",
    )

    with pytest.raises(
        CompanionCreationConflict,
        match="definition already exists",
    ):
        validate_new_companion_identity(
            "rowan",
            "Different Name",
            definitions_dir=definitions,
            data_home=tmp_path / "data",
        )


def test_case_normalized_id_collision_halts(
    tmp_path,
):
    definitions = (
        tmp_path
        / "definitions"
    )

    write_companion(
        definitions,
        "rowan",
        "Rowan",
    )

    with pytest.raises(
        CompanionCreationConflict,
        match="definition already exists",
    ):
        validate_new_companion_identity(
            "ROWAN",
            "Different Name",
            definitions_dir=definitions,
            data_home=tmp_path / "data",
        )


def test_existing_data_directory_halts(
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

    data_dir = (
        data_home
        / "companions"
        / "rowan"
    )

    data_dir.mkdir(
        parents=True
    )

    with pytest.raises(
        CompanionCreationConflict,
        match="data directory already exists",
    ):
        validate_new_companion_identity(
            "rowan",
            "Rowan",
            definitions_dir=definitions,
            data_home=data_home,
        )


def test_normalized_display_name_collision_halts(
    tmp_path,
):
    definitions = (
        tmp_path
        / "definitions"
    )

    write_companion(
        definitions,
        "rowan",
        "Rowan Vale",
    )

    with pytest.raises(
        CompanionCreationConflict,
        match="display name already exists",
    ):
        validate_new_companion_identity(
            "juniper",
            "  ROWAN   VALE ",
            definitions_dir=definitions,
            data_home=tmp_path / "data",
        )


def test_preflight_conflict_creates_no_new_paths(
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

    write_companion(
        definitions,
        "rowan",
        "Rowan",
    )

    expected_definition = (
        definitions
        / "juniper"
    )

    expected_data = (
        data_home
        / "companions"
        / "juniper"
    )

    with pytest.raises(
        CompanionCreationConflict,
    ):
        validate_new_companion_identity(
            "juniper",
            "ROWAN",
            definitions_dir=definitions,
            data_home=data_home,
        )

    assert not expected_definition.exists()
    assert not expected_data.exists()
