import json

import pytest

from app.application_settings import (
    ApplicationSettingsStore,
)


def test_missing_file_uses_safe_defaults(
    tmp_path,
):
    path = tmp_path / "settings.json"

    store = ApplicationSettingsStore(
        path
    )

    state = store.state()

    assert state.microphone_mode == "manual"
    assert state.microphone_device_id is None
    assert state.output_device_id is None

    assert (
        state.startup_companion_mode
        == "choose"
    )

    assert state.default_companion_id is None

    assert not path.exists()


def test_settings_persist_and_reload(
    tmp_path,
):
    path = tmp_path / "settings.json"

    store = ApplicationSettingsStore(
        path
    )

    state = store.update(
        microphone_mode="push_to_talk",
        microphone_device_id="mic-123",
        output_device_id="sink-456",
        startup_companion_mode="default",
        default_companion_id="ava",
    )

    assert (
        state.microphone_mode
        == "push_to_talk"
    )

    assert (
        state.default_companion_id
        == "ava"
    )

    reloaded = ApplicationSettingsStore(
        path
    ).state()

    assert reloaded == state


def test_choose_mode_has_no_default_companion(
    tmp_path,
):
    store = ApplicationSettingsStore(
        tmp_path / "settings.json"
    )

    with pytest.raises(
        ValueError,
        match="must be null",
    ):
        store.update(
            default_companion_id="ava"
        )


def test_default_mode_requires_companion(
    tmp_path,
):
    store = ApplicationSettingsStore(
        tmp_path / "settings.json"
    )

    with pytest.raises(
        ValueError,
        match="is required",
    ):
        store.update(
            startup_companion_mode="default"
        )


def test_default_can_be_set_atomically(
    tmp_path,
):
    store = ApplicationSettingsStore(
        tmp_path / "settings.json"
    )

    state = store.update(
        startup_companion_mode="default",
        default_companion_id="ava",
    )

    assert (
        state.startup_companion_mode
        == "default"
    )

    assert (
        state.default_companion_id
        == "ava"
    )


def test_default_can_be_cleared_atomically(
    tmp_path,
):
    store = ApplicationSettingsStore(
        tmp_path / "settings.json"
    )

    store.update(
        startup_companion_mode="default",
        default_companion_id="ava",
    )

    state = store.update(
        startup_companion_mode="choose",
        default_companion_id=None,
    )

    assert (
        state.startup_companion_mode
        == "choose"
    )

    assert state.default_companion_id is None


def test_invalid_microphone_mode_is_rejected(
    tmp_path,
):
    store = ApplicationSettingsStore(
        tmp_path / "settings.json"
    )

    with pytest.raises(
        ValueError,
        match="microphone_mode",
    ):
        store.update(
            microphone_mode="always_listening"
        )

    assert (
        store.state().microphone_mode
        == "manual"
    )


def test_unknown_setting_is_rejected(
    tmp_path,
):
    store = ApplicationSettingsStore(
        tmp_path / "settings.json"
    )

    with pytest.raises(
        ValueError,
        match="Unsupported",
    ):
        store.update(
            mystery_setting=True
        )


def test_invalid_file_fails_closed(
    tmp_path,
):
    path = tmp_path / "settings.json"

    path.write_text(
        "{ definitely not json",
        encoding="utf-8",
    )

    with pytest.raises(
        ValueError,
        match="could not be read",
    ):
        ApplicationSettingsStore(
            path
        )


def test_written_settings_are_private(
    tmp_path,
):
    path = tmp_path / "settings.json"

    store = ApplicationSettingsStore(
        path
    )

    store.update(
        microphone_mode="push_to_talk"
    )

    mode = path.stat().st_mode & 0o777

    assert mode == 0o600


def test_persisted_shape_is_plain_json(
    tmp_path,
):
    path = tmp_path / "settings.json"

    store = ApplicationSettingsStore(
        path
    )

    store.update(
        output_device_id="speaker-1"
    )

    payload = json.loads(
        path.read_text(
            encoding="utf-8"
        )
    )

    assert payload == {
        "default_companion_id": None,
        "microphone_device_id": None,
        "microphone_mode": "manual",
        "output_device_id": "speaker-1",
        "startup_companion_mode": "choose",
    }
