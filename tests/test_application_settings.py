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
    assert state.model_provider is None
    assert state.speech_provider is None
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


import os
import pytest
@pytest.mark.skipif(os.name == "nt", reason="POSIX chmod semantics are not enforced on NTFS")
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
        "chat_model": None,
        "context_max_history_exchanges": 12,
        "creator_compute_resource_id": None,
        "lan_access_enabled": False,
        "https_enabled": False,
        "fast_speech": False,
        "speech_prebuffer_seconds": 0.0,
        "creator_model": None,
        "default_companion_id": None,
        "deployment_profile": "auto",
        "image_enabled": False,
        "image_endpoint": "http://127.0.0.1:8189",
        "image_lora": "vlnry_v5b_ship.safetensors",
        "image_strength": 0.9,
        "last_companion_id": None,
        "model_provider": None,
        "remember_last_companion": False,
        "microphone_device_id": None,
        "microphone_mode": "manual",
        "output_device_id": "speaker-1",
        "retained_speech_cap": 100,
        "speech_provider": None,
        "startup_companion_mode": "choose",
    }



def test_model_selections_default_to_none(
    tmp_path,
):
    store = ApplicationSettingsStore(
        tmp_path / "settings.json"
    )

    state = store.state()

    assert state.creator_model is None
    assert state.chat_model is None


def test_creator_compute_resource_defaults_to_none(
    tmp_path,
):
    store = ApplicationSettingsStore(
        tmp_path / "settings.json"
    )

    assert (
        store
        .state()
        .creator_compute_resource_id
        is None
    )


def test_creator_compute_resource_can_be_saved_and_reloaded(
    tmp_path,
):
    store = ApplicationSettingsStore(
        tmp_path / "settings.json"
    )

    state = store.update(
        creator_compute_resource_id=(
            "  nvidia:GPU-creator  "
        )
    )

    assert (
        state.creator_compute_resource_id
        == "nvidia:GPU-creator"
    )

    reloaded = ApplicationSettingsStore(
        store.path
    ).state()

    assert (
        reloaded.creator_compute_resource_id
        == "nvidia:GPU-creator"
    )


def test_creator_compute_resource_rejects_blank_value(
    tmp_path,
):
    store = ApplicationSettingsStore(
        tmp_path / "settings.json"
    )

    with pytest.raises(
        ValueError,
        match="creator_compute_resource_id",
    ):
        store.update(
            creator_compute_resource_id="   "
        )

    assert (
        store
        .state()
        .creator_compute_resource_id
        is None
    )


def test_partial_update_preserves_creator_compute_resource(
    tmp_path,
):
    store = ApplicationSettingsStore(
        tmp_path / "settings.json"
    )

    store.update(
        creator_compute_resource_id=(
            "nvidia:GPU-creator"
        )
    )

    state = store.update(
        microphone_mode="push_to_talk"
    )

    assert (
        state.creator_compute_resource_id
        == "nvidia:GPU-creator"
    )


def test_creator_and_chat_models_can_be_the_same(
    tmp_path,
):
    store = ApplicationSettingsStore(
        tmp_path / "settings.json"
    )

    model = {
        "provider_id": "lmstudio",
        "endpoint_url": (
            "http://127.0.0.1:1234"
        ),
        "model_key": (
            "hermes-3-llama-3.1-8b"
        ),
        "instance_identifier": (
            "hermes-3-llama-3.1-8b"
        ),
        "load_config": {
            "gpu": {
                "ratio": 0.625,
            },
            "contextLength": 8192,
            "flashAttention": True,
        },
    }

    state = store.update(
        creator_model=model,
        chat_model=model,
    )

    assert (
        state.creator_model
        == state.chat_model
    )

    assert (
        state.chat_model.model_key
        == "hermes-3-llama-3.1-8b"
    )

    reloaded = ApplicationSettingsStore(
        store.path
    ).state()

    assert (
        reloaded.creator_model
        == reloaded.chat_model
    )

    assert (
        reloaded.chat_model.load_config[
            "contextLength"
        ]
        == 8192
    )


def test_creator_and_chat_models_can_differ(
    tmp_path,
):
    store = ApplicationSettingsStore(
        tmp_path / "settings.json"
    )

    state = store.update(
        creator_model={
            "provider_id": "lmstudio",
            "model_key": (
                "hermes-3-llama-3.1-8b"
            ),
        },
        chat_model={
            "provider_id": "lmstudio",
            "model_key": (
                "qwen/qwen3-8b"
            ),
        },
    )

    assert (
        state.creator_model.model_key
        == "hermes-3-llama-3.1-8b"
    )

    assert (
        state.chat_model.model_key
        == "qwen/qwen3-8b"
    )


def test_partial_setting_update_preserves_model_selections(
    tmp_path,
):
    store = ApplicationSettingsStore(
        tmp_path / "settings.json"
    )

    store.update(
        creator_model={
            "provider_id": "lmstudio",
            "model_key": "model-a",
        },
        chat_model={
            "provider_id": "lmstudio",
            "model_key": "model-b",
        },
    )

    state = store.update(
        microphone_mode="push_to_talk"
    )

    assert (
        state.creator_model.model_key
        == "model-a"
    )

    assert (
        state.chat_model.model_key
        == "model-b"
    )


def test_invalid_model_setting_does_not_mutate_state(
    tmp_path,
):
    store = ApplicationSettingsStore(
        tmp_path / "settings.json"
    )

    with pytest.raises(
        ValueError,
        match="Unsupported chat_model field",
    ):
        store.update(
            chat_model={
                "provider_id": "lmstudio",
                "model_key": "model-a",
                "display_name": (
                    "Display names are discovered"
                ),
            }
        )

    assert store.state().chat_model is None



def test_model_load_config_cannot_mutate_store_through_state_snapshot(
    tmp_path,
):
    store = ApplicationSettingsStore(
        tmp_path / "settings.json"
    )

    store.update(
        chat_model={
            "provider_id": "lmstudio",
            "model_key": "model-a",
            "load_config": {
                "gpu": {
                    "ratio": 0.625,
                },
                "contextLength": 8192,
            },
        }
    )

    snapshot = store.state()

    snapshot.chat_model.load_config[
        "gpu"
    ]["ratio"] = 0.1

    snapshot.chat_model.load_config[
        "contextLength"
    ] = 4096

    authoritative = store.state()

    assert (
        authoritative.chat_model.load_config[
            "gpu"
        ]["ratio"]
        == 0.625
    )

    assert (
        authoritative.chat_model.load_config[
            "contextLength"
        ]
        == 8192
    )


def test_model_load_config_cannot_mutate_store_through_update_result(
    tmp_path,
):
    store = ApplicationSettingsStore(
        tmp_path / "settings.json"
    )

    result = store.update(
        creator_model={
            "provider_id": "lmstudio",
            "model_key": "model-a",
            "load_config": {
                "flashAttention": True,
            },
        }
    )

    result.creator_model.load_config[
        "flashAttention"
    ] = False

    assert (
        store
        .state()
        .creator_model
        .load_config[
            "flashAttention"
        ]
        is True
    )



def test_model_selection_input_cannot_mutate_store(
    tmp_path,
):
    from app.model_selection import (
        ModelSelection,
    )

    store = ApplicationSettingsStore(
        tmp_path / "settings.json"
    )

    supplied = ModelSelection(
        provider_id="lmstudio",
        model_key="model-a",
        load_config={
            "gpu": {
                "ratio": 0.625,
            },
            "contextLength": 8192,
        },
    )

    store.update(
        chat_model=supplied
    )

    supplied.load_config[
        "gpu"
    ]["ratio"] = 0.1

    supplied.load_config[
        "contextLength"
    ] = 4096

    authoritative = store.state()

    assert (
        authoritative.chat_model.load_config[
            "gpu"
        ]["ratio"]
        == 0.625
    )

    assert (
        authoritative.chat_model.load_config[
            "contextLength"
        ]
        == 8192
    )


def test_speech_provider_can_be_saved_and_reloaded(
    tmp_path,
):
    store = ApplicationSettingsStore(
        tmp_path / "settings.json"
    )

    state = store.update(
        speech_provider={
            "provider_id": "qwen",
            "endpoint_url": (
                "http://127.0.0.1:9000"
            ),
            "config": {
                "runtime": {
                    "model": (
                        "qwen3-tts-runtime"
                    ),
                },
                "voice_design": {
                    "model": (
                        "qwen3-tts-voice-design"
                    ),
                },
            },
        }
    )

    assert (
        state.speech_provider.provider_id
        == "qwen"
    )

    assert (
        state.speech_provider.endpoint_url
        == "http://127.0.0.1:9000"
    )

    assert (
        state.speech_provider.config[
            "runtime"
        ]["model"]
        == "qwen3-tts-runtime"
    )

    reloaded = ApplicationSettingsStore(
        store.path
    ).state()

    assert (
        reloaded.speech_provider
        == state.speech_provider
    )


def test_partial_setting_update_preserves_speech_provider(
    tmp_path,
):
    store = ApplicationSettingsStore(
        tmp_path / "settings.json"
    )

    store.update(
        speech_provider={
            "provider_id": "qwen",
            "config": {
                "runtime": {
                    "model": "runtime-a",
                }
            },
        }
    )

    state = store.update(
        microphone_mode="push_to_talk"
    )

    assert (
        state.speech_provider.provider_id
        == "qwen"
    )

    assert (
        state.speech_provider.config[
            "runtime"
        ]["model"]
        == "runtime-a"
    )


def test_speech_provider_input_cannot_mutate_store(
    tmp_path,
):
    store = ApplicationSettingsStore(
        tmp_path / "settings.json"
    )

    supplied = {
        "provider_id": "qwen",
        "config": {
            "runtime": {
                "model": "runtime-a",
            }
        },
    }

    store.update(
        speech_provider=supplied
    )

    supplied["config"][
        "runtime"
    ]["model"] = "mutated"

    authoritative = store.state()

    assert (
        authoritative
        .speech_provider
        .config[
            "runtime"
        ]["model"]
        == "runtime-a"
    )

def test_model_provider_can_be_saved_and_reloaded(
    tmp_path,
):
    store = ApplicationSettingsStore(
        tmp_path / "settings.json"
    )

    state = store.update(
        model_provider={
            "provider_id": "lmstudio",
            "endpoint_url": (
                "http://models.test:5678"
            ),
            "config": {
                "discovery": {
                    "timeout_seconds": 5,
                }
            },
        }
    )

    assert (
        state.model_provider.provider_id
        == "lmstudio"
    )

    assert (
        state.model_provider.endpoint_url
        == "http://models.test:5678"
    )

    assert (
        state.model_provider.config[
            "discovery"
        ][
            "timeout_seconds"
        ]
        == 5
    )

    reloaded = ApplicationSettingsStore(
        store.path
    ).state()

    assert (
        reloaded.model_provider
        == state.model_provider
    )


def test_partial_setting_update_preserves_model_provider(
    tmp_path,
):
    store = ApplicationSettingsStore(
        tmp_path / "settings.json"
    )

    store.update(
        model_provider={
            "provider_id": "lmstudio",
            "endpoint_url": (
                "http://models.test:5678"
            ),
        }
    )

    state = store.update(
        microphone_mode="push_to_talk"
    )

    assert (
        state.model_provider.provider_id
        == "lmstudio"
    )

    assert (
        state.model_provider.endpoint_url
        == "http://models.test:5678"
    )


def test_model_provider_input_cannot_mutate_store(
    tmp_path,
):
    store = ApplicationSettingsStore(
        tmp_path / "settings.json"
    )

    supplied = {
        "provider_id": "lmstudio",
        "endpoint_url": (
            "http://models.test:5678"
        ),
        "config": {
            "discovery": {
                "timeout_seconds": 5,
            }
        },
    }

    store.update(
        model_provider=supplied
    )

    supplied[
        "config"
    ][
        "discovery"
    ][
        "timeout_seconds"
    ] = 99

    authoritative = store.state()

    assert (
        authoritative
        .model_provider
        .config[
            "discovery"
        ][
            "timeout_seconds"
        ]
        == 5
    )


def test_provider_deployment_topology_is_durable(
    tmp_path,
):
    store = ApplicationSettingsStore(
        tmp_path / "settings.json"
    )

    state = store.update(
        model_provider={
            "provider_id": "lmstudio",
            "deployment": "remote",
            "endpoint_url": (
                "http://models.test:1234"
            ),
        },
        speech_provider={
            "provider_id": "qwen",
            "deployment": "local",
            "endpoint_url": (
                "http://127.0.0.1:9000/"
                "api/synthesize"
            ),
            "config": {
                "runtime": {
                    "model": "runtime-a",
                },
            },
        },
    )

    assert (
        state.model_provider.deployment
        == "remote"
    )

    assert (
        state.speech_provider.deployment
        == "local"
    )

    reloaded = ApplicationSettingsStore(
        store.path
    ).state()

    assert (
        reloaded.model_provider.deployment
        == "remote"
    )

    assert (
        reloaded.speech_provider.deployment
        == "local"
    )


def test_legacy_provider_settings_load_with_unspecified_deployment(
    tmp_path,
):
    path = tmp_path / "settings.json"

    path.write_text(
        json.dumps(
            {
                "microphone_mode": "manual",
                "microphone_device_id": None,
                "output_device_id": None,
                "startup_companion_mode": (
                    "choose"
                ),
                "default_companion_id": None,
                "model_provider": {
                    "provider_id": "lmstudio",
                    "endpoint_url": (
                        "http://127.0.0.1:1234"
                    ),
                    "config": None,
                },
                "creator_model": None,
                "chat_model": None,
                "speech_provider": {
                    "provider_id": "qwen",
                    "endpoint_url": (
                        "http://127.0.0.1:9000/"
                        "api/synthesize"
                    ),
                    "config": {
                        "runtime": {
                            "model": "runtime-a",
                        },
                    },
                },
            }
        )
        + "\n",
        encoding="utf-8",
    )

    state = (
        ApplicationSettingsStore(
            path
        )
        .state()
    )

    assert (
        state.model_provider.deployment
        is None
    )

    assert (
        state.speech_provider.deployment
        is None
    )


def test_retired_qwen_voice_design_installation_key_is_rejected(
    tmp_path,
):
    """The ignore-key tolerance was removed 2026-12-12 after every
    fleet settings file (3090box, Dell, MacBook) was verified free of
    the key. A settings file that still carries it must fail loudly."""

    path = tmp_path / "settings.json"

    path.write_text(
        json.dumps(
            {
                "microphone_mode": "manual",
                "qwen_voice_design_installation": {
                    "python_executable": (
                        "/opt/qwen/bin/python"
                    ),
                },
            }
        )
        + "\n",
        encoding="utf-8",
    )

    with pytest.raises(
        ValueError,
        match="Unsupported application setting",
    ):
        ApplicationSettingsStore(
            path
        ).state()


def test_retired_qwen_installation_update_is_rejected(
    tmp_path,
):
    path = tmp_path / "settings.json"

    store = ApplicationSettingsStore(
        path
    )

    with pytest.raises(
        ValueError,
        match="Unsupported application setting",
    ):
        store.update(
            qwen_voice_design_installation={
                "python_executable": "",
            }
        )


def test_context_max_history_exchanges_round_trip(tmp_path):
    """The history cap is a runtime-tunable setting (per-model tuning
    is a bakeoff deliverable), so it must persist and reload."""
    path = tmp_path / "settings.json"
    store = ApplicationSettingsStore(path)

    state = store.update(
        context_max_history_exchanges=20
    )

    assert state.context_max_history_exchanges == 20
    assert (
        ApplicationSettingsStore(path)
        .state()
        .context_max_history_exchanges
        == 20
    )


def test_context_max_history_exchanges_rejects_bad_values(tmp_path):
    store = ApplicationSettingsStore(
        tmp_path / "settings.json"
    )

    for bad in (-1, "ten", 3.5, True):
        with pytest.raises(ValueError):
            store.update(
                context_max_history_exchanges=bad
            )


def test_lan_access_enabled_round_trip(tmp_path):
    store = ApplicationSettingsStore(
        tmp_path / "application-settings.json"
    )

    assert store.state().lan_access_enabled is False

    state = store.update(lan_access_enabled=True)
    assert state.lan_access_enabled is True

    # Survives a reload (persisted through the mapping builder).
    store.reload()
    assert store.state().lan_access_enabled is True

    store.update(lan_access_enabled=False)
    store.reload()
    assert store.state().lan_access_enabled is False


def test_lan_access_enabled_rejects_non_booleans(tmp_path):
    store = ApplicationSettingsStore(
        tmp_path / "application-settings.json"
    )

    for bad in ("yes", 1, None):
        with pytest.raises(TypeError):
            store.update(lan_access_enabled=bad)


def test_speech_prebuffer_seconds_round_trip(tmp_path):
    store = ApplicationSettingsStore(tmp_path / "settings.json")
    assert store.state().speech_prebuffer_seconds == 0.0

    state = store.update(speech_prebuffer_seconds=2.0)
    assert state.speech_prebuffer_seconds == 2.0

    store = ApplicationSettingsStore(tmp_path / "settings.json")
    assert store.state().speech_prebuffer_seconds == 2.0

    for bad in ("2", True, -0.1, 10.1):
        try:
            store.update(speech_prebuffer_seconds=bad)
        except (TypeError, ValueError):
            continue
        raise AssertionError(f"expected rejection for {bad!r}")


def test_fast_speech_round_trip(tmp_path):
    store = ApplicationSettingsStore(
        tmp_path / "application-settings.json"
    )

    assert store.state().fast_speech is False

    state = store.update(fast_speech=True)
    assert state.fast_speech is True

    store.reload()
    assert store.state().fast_speech is True

    store.update(fast_speech=False)
    store.reload()
    assert store.state().fast_speech is False


def test_fast_speech_rejects_non_booleans(tmp_path):
    store = ApplicationSettingsStore(
        tmp_path / "application-settings.json"
    )

    for bad in ("yes", 1, None):
        with pytest.raises(TypeError):
            store.update(fast_speech=bad)
