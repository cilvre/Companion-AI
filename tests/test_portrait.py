"""Starter portrait uploads: storage rules and validation."""

from pathlib import Path

import pytest

from app.companion import CompanionProfile
from app.portrait import (
    PortraitError,
    delete_emotion_variant,
    delete_portrait,
    find_emotion_variant,
    find_portrait,
    list_emotion_variants,
    save_emotion_variant,
    save_portrait,
    sniff_image_format,
    validate_portrait,
)


PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 32
JPEG = b"\xff\xd8\xff\xe0" + b"0" * 32
WEBP = b"RIFF" + b"\x00\x00\x00\x00" + b"WEBP" + b"0" * 32


def test_sniff_recognizes_supported_formats():
    assert sniff_image_format(PNG) == "png"
    assert sniff_image_format(JPEG) == "jpeg"
    assert sniff_image_format(WEBP) == "webp"


def test_sniff_rejects_other_formats():
    assert sniff_image_format(b"GIF89a....") is None
    assert sniff_image_format(b"") is None
    assert sniff_image_format(b"BMP" * 4) is None


def test_validate_rejects_empty_and_oversized():
    with pytest.raises(PortraitError, match="empty"):
        validate_portrait(b"")

    with pytest.raises(PortraitError, match="too large"):
        validate_portrait(PNG + b"0" * (8 * 1024 * 1024))

    with pytest.raises(PortraitError, match="PNG, JPEG"):
        validate_portrait(b"GIF89a....")


def test_save_stores_by_detected_format(tmp_path):
    saved = save_portrait(tmp_path, JPEG)

    assert saved.name == "portrait.jpeg"
    assert saved.read_bytes() == JPEG
    assert find_portrait(tmp_path) == saved


def test_save_replaces_previous_format(tmp_path):
    first = save_portrait(tmp_path, PNG)
    second = save_portrait(tmp_path, WEBP)

    assert not first.exists()
    assert second.name == "portrait.webp"
    assert find_portrait(tmp_path) == second


def test_delete_reports_whether_one_existed(tmp_path):
    assert delete_portrait(tmp_path) is False

    save_portrait(tmp_path, PNG)

    assert delete_portrait(tmp_path) is True
    assert find_portrait(tmp_path) is None
    assert delete_portrait(tmp_path) is False


def test_uploaded_portrait_overrides_default_avatar(tmp_path):
    definition = tmp_path / "definition"
    definition.mkdir()
    data_dir = tmp_path / "data"
    data_dir.mkdir()

    default = definition / "default.png"
    default.write_bytes(PNG)

    profile = CompanionProfile(
        id="rowan",
        display_name="Rowan",
        definition_dir=definition,
        data_dir=data_dir,
        default_avatar=default,
    )

    assert profile.avatar_for() == default

    portrait = save_portrait(data_dir, JPEG)

    assert profile.avatar_for() == portrait


def test_state_variants_still_win_over_portrait(tmp_path):
    definition = tmp_path / "definition"
    definition.mkdir()
    data_dir = tmp_path / "data"
    data_dir.mkdir()

    default = definition / "default.png"
    default.write_bytes(PNG)
    variant = definition / "thinking.png"
    variant.write_bytes(PNG)

    profile = CompanionProfile(
        id="rowan",
        display_name="Rowan",
        definition_dir=definition,
        data_dir=data_dir,
        default_avatar=default,
        avatar_variants={"thinking": variant},
    )

    portrait = save_portrait(data_dir, JPEG)

    assert profile.avatar_for("thinking") == variant
    assert profile.avatar_for() == portrait


def test_creator_portrait_route_requires_created_companion(tmp_path):
    from fastapi.testclient import TestClient

    from app.webapp.chooser import create_chooser_app
    from tests import contract_support as cs

    container = cs.build_chooser_container_for_contract(tmp_path)
    client = TestClient(create_chooser_app(container))

    response = client.post(
        "/api/creator/portrait",
        content=PNG,
        headers={"Content-Type": "application/octet-stream"},
    )
    assert response.status_code == 409


# T6: emotion-keyed portrait variants.


def test_emotion_variant_save_find_roundtrip(tmp_path):
    assert find_emotion_variant(tmp_path, "playful") is None

    saved = save_emotion_variant(tmp_path, "playful", PNG)
    assert saved.name == "portrait.playful.png"
    assert saved.read_bytes() == PNG

    found = find_emotion_variant(tmp_path, "playful")
    assert found == saved


def test_emotion_variant_replaces_previous_format(tmp_path):
    save_emotion_variant(tmp_path, "sad", PNG)
    save_emotion_variant(tmp_path, "sad", JPEG)

    assert find_emotion_variant(tmp_path, "sad").name == "portrait.sad.jpeg"
    assert not (tmp_path / "portrait.sad.png").exists()


def test_emotion_variant_rejects_unknown_label(tmp_path):
    with pytest.raises(PortraitError, match="emotion"):
        save_emotion_variant(tmp_path, "enjoyment", PNG)

    # Path-ish labels can never escape the data directory.
    with pytest.raises(PortraitError, match="emotion"):
        save_emotion_variant(tmp_path, "../evil", PNG)

    assert find_emotion_variant(tmp_path, "../evil") is None


def test_emotion_variant_rejects_non_image(tmp_path):
    with pytest.raises(PortraitError):
        save_emotion_variant(tmp_path, "warm", b"GIF89a" + b"x" * 32)


def test_list_emotion_variants_skips_unrelated_files(tmp_path):
    save_emotion_variant(tmp_path, "warm", PNG)
    save_emotion_variant(tmp_path, "teasing", WEBP)
    save_portrait(tmp_path, PNG)
    (tmp_path / "portrait.not-an-emotion.png").write_bytes(PNG)

    assert list_emotion_variants(tmp_path) == {
        "warm": "png",
        "teasing": "webp",
    }


def test_delete_emotion_variant(tmp_path):
    assert delete_emotion_variant(tmp_path, "warm") is False

    save_emotion_variant(tmp_path, "warm", PNG)
    assert delete_emotion_variant(tmp_path, "warm") is True
    assert find_emotion_variant(tmp_path, "warm") is None


def test_delete_portrait_sweeps_emotion_variants(tmp_path):
    save_portrait(tmp_path, PNG)
    save_emotion_variant(tmp_path, "warm", JPEG)

    assert delete_portrait(tmp_path) is True

    assert find_portrait(tmp_path) is None
    assert find_emotion_variant(tmp_path, "warm") is None
