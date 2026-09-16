from pathlib import Path

import pytest

from app.companion import discover_companions


def write_manifest(
    definitions_dir,
    companion_id,
    display_name,
    *,
    manifest_id=None,
):
    definition_dir = (
        definitions_dir
        / companion_id
    )

    definition_dir.mkdir(
        parents=True,
        exist_ok=True,
    )

    manifest_id = (
        companion_id
        if manifest_id is None
        else manifest_id
    )

    (
        definition_dir
        / "companion.toml"
    ).write_text(
        (
            f'id = "{manifest_id}"\n'
            f'display_name = "{display_name}"\n'
        ),
        encoding="utf-8",
    )

    return definition_dir


def test_discover_companions_returns_empty_when_missing(
    tmp_path,
):
    definitions_dir = (
        tmp_path
        / "companions"
    )

    assert discover_companions(
        definitions_dir=definitions_dir,
        data_home=tmp_path / "data",
    ) == []


def test_discover_companions_loads_manifest_directories(
    tmp_path,
):
    definitions_dir = (
        tmp_path
        / "companions"
    )

    write_manifest(
        definitions_dir,
        "zoe",
        "Zoe",
    )

    write_manifest(
        definitions_dir,
        "alice",
        "Alice",
    )

    profiles = discover_companions(
        definitions_dir=definitions_dir,
        data_home=tmp_path / "data",
    )

    assert [
        profile.id
        for profile in profiles
    ] == [
        "alice",
        "zoe",
    ]

    assert [
        profile.display_name
        for profile in profiles
    ] == [
        "Alice",
        "Zoe",
    ]


def test_discover_companions_ignores_non_definitions(
    tmp_path,
):
    definitions_dir = (
        tmp_path
        / "companions"
    )

    definitions_dir.mkdir()

    (
        definitions_dir
        / "README.txt"
    ).write_text(
        "Not a companion.",
        encoding="utf-8",
    )

    (
        definitions_dir
        / "draft"
    ).mkdir()

    write_manifest(
        definitions_dir,
        "valid",
        "Valid Companion",
    )

    profiles = discover_companions(
        definitions_dir=definitions_dir,
        data_home=tmp_path / "data",
    )

    assert [
        profile.id
        for profile in profiles
    ] == [
        "valid",
    ]


def test_discover_companions_fails_closed_on_bad_manifest(
    tmp_path,
):
    definitions_dir = (
        tmp_path
        / "companions"
    )

    write_manifest(
        definitions_dir,
        "alice",
        "Alice",
        manifest_id="wrong-id",
    )

    with pytest.raises(
        ValueError,
        match="does not match its directory",
    ):
        discover_companions(
            definitions_dir=definitions_dir,
            data_home=tmp_path / "data",
        )


def test_discover_companions_rejects_file_as_root(
    tmp_path,
):
    definitions_path = (
        tmp_path
        / "companions"
    )

    definitions_path.write_text(
        "not a directory",
        encoding="utf-8",
    )

    with pytest.raises(
        NotADirectoryError,
    ):
        discover_companions(
            definitions_dir=definitions_path,
            data_home=tmp_path / "data",
        )
