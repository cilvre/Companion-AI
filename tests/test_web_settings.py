import http.client
import json
from threading import Thread

import pytest

from app.application_settings import (
    ApplicationSettingsStore,
)
from app.companion import CompanionProfile
import app.web_server as web_server
from tests.chat_support import make_chat_server


def request_json(
    server,
    method,
    path,
    payload=None,
):
    body = None
    headers = {}

    if payload is not None:
        body = json.dumps(
            payload
        ).encode("utf-8")

        headers["Content-Type"] = (
            "application/json"
        )

    connection = http.client.HTTPConnection(
        "127.0.0.1",
        server.server_port,
        timeout=3,
    )

    try:
        connection.request(
            method,
            path,
            body=body,
            headers=headers,
        )

        response = connection.getresponse()

        raw = response.read()

        data = json.loads(
            raw.decode("utf-8")
        )

        return response.status, data

    finally:
        connection.close()


@pytest.fixture
def settings_server(
    tmp_path,
    monkeypatch,
):
    store = ApplicationSettingsStore(
        tmp_path / "settings.json"
    )

    monkeypatch.setattr(
        web_server,
        "APPLICATION_SETTINGS",
        store,
    )

    companion = CompanionProfile(
        id="ava",
        display_name="Ava",
        definition_dir=(
            tmp_path
            / "definitions"
            / "ava"
        ),
        data_dir=(
            tmp_path
            / "data"
            / "ava"
        ),
    )

    monkeypatch.setattr(
        web_server,
        "discover_companions",
        lambda: [companion],
    )

    # FastAPI chat adapter; the stdlib server was deleted. The app
    # reads app.web_server attributes at request time, so the
    # monkeypatched doubles above still steer every response.
    server = make_chat_server()

    try:
        yield server, store

    finally:
        server.shutdown()
        server.server_close()


def test_get_settings_returns_safe_defaults(
    settings_server,
):
    server, _ = settings_server

    status, payload = request_json(
        server,
        "GET",
        "/api/settings",
    )

    assert status == 200

    assert payload["settings"] == {
        "microphone_mode": "manual",
        "microphone_device_id": None,
        "output_device_id": None,
        "startup_companion_mode": "choose",
        "default_companion_id": None,
        "image_enabled": False,
        "image_endpoint": "http://192.168.1.92:8189",
        "image_lora": "vlnry_v5b_ship.safetensors",
        "image_strength": 0.9,
        "retained_speech_cap": 100,
        "context_max_history_exchanges": 12,
    }


def test_settings_can_be_updated(
    settings_server,
):
    server, store = settings_server

    status, payload = request_json(
        server,
        "POST",
        "/api/settings",
        {
            "microphone_mode": (
                "push_to_talk"
            ),
            "microphone_device_id": (
                "browser-mic-1"
            ),
            "output_device_id": (
                "pipewire-sink-1"
            ),
            "startup_companion_mode": (
                "default"
            ),
            "default_companion_id": (
                "ava"
            ),
        },
    )

    assert status == 200

    settings = payload["settings"]

    assert (
        settings["microphone_mode"]
        == "push_to_talk"
    )

    assert (
        settings["default_companion_id"]
        == "ava"
    )

    reloaded = ApplicationSettingsStore(
        store.path
    ).state()

    assert (
        reloaded.microphone_mode
        == "push_to_talk"
    )

    assert (
        reloaded.output_device_id
        == "pipewire-sink-1"
    )

    assert (
        reloaded.default_companion_id
        == "ava"
    )


def test_invalid_update_does_not_mutate_settings(
    settings_server,
):
    server, store = settings_server

    status, payload = request_json(
        server,
        "POST",
        "/api/settings",
        {
            "startup_companion_mode": (
                "default"
            ),
        },
    )

    assert status == 400

    assert "error" in payload

    state = store.state()

    assert (
        state.startup_companion_mode
        == "choose"
    )

    assert state.default_companion_id is None


def test_unknown_setting_is_rejected(
    settings_server,
):
    server, store = settings_server

    status, payload = request_json(
        server,
        "POST",
        "/api/settings",
        {
            "mystery_setting": True,
        },
    )

    assert status == 400
    assert "error" in payload

    assert (
        store.state().microphone_mode
        == "manual"
    )


def test_state_includes_application_settings(
    settings_server,
):
    server, _ = settings_server

    status, payload = request_json(
        server,
        "GET",
        "/api/state",
    )

    assert status == 200

    assert payload["settings"] == {
        "microphone_mode": "manual",
        "microphone_device_id": None,
        "output_device_id": None,
        "startup_companion_mode": "choose",
        "default_companion_id": None,
        "image_enabled": False,
        "image_endpoint": "http://192.168.1.92:8189",
        "image_lora": "vlnry_v5b_ship.safetensors",
        "image_strength": 0.9,
        "retained_speech_cap": 100,
        "context_max_history_exchanges": 12,
    }


def test_available_companions_are_exposed(
    settings_server,
):
    server, _ = settings_server

    status, payload = request_json(
        server,
        "GET",
        "/api/companions",
    )

    assert status == 200

    assert payload == {
        "companions": [
            {
                "id": "ava",
                "display_name": "Ava",
            },
        ],
    }


def test_unavailable_default_companion_is_rejected(
    settings_server,
):
    server, store = settings_server

    status, payload = request_json(
        server,
        "POST",
        "/api/settings",
        {
            "startup_companion_mode": (
                "default"
            ),
            "default_companion_id": (
                "missing-companion"
            ),
        },
    )

    assert status == 400
    assert "error" in payload

    state = store.state()

    assert (
        state.startup_companion_mode
        == "choose"
    )

    assert state.default_companion_id is None











@pytest.mark.parametrize(
    "field_name,value",
    [
        (
            "model_provider",
            {
                "provider_id": "lmstudio",
                "endpoint_url": (
                    "http://models.test:5678"
                ),
            },
        ),
        (
            "creator_model",
            {
                "provider_id": "lmstudio",
                "endpoint_url": (
                    "http://models.test:5678"
                ),
                "model_key": "creator-model",
            },
        ),
        (
            "chat_model",
            {
                "provider_id": "lmstudio",
                "endpoint_url": (
                    "http://models.test:5678"
                ),
                "model_key": "chat-model",
            },
        ),
        (
            "creator_compute_resource_id",
            "nvidia:GPU-creator",
        ),
        (
            "speech_provider",
            {
                "provider_id": "alltalk",
                "endpoint_url": (
                    "http://speech.test/"
                    "api/tts-generate"
                ),
                "config": {
                    "host_output_dir": (
                        "/srv/alltalk/outputs"
                    ),
                },
            },
        ),
    ],
)
def test_active_companion_rejects_preflight_setting_updates(
    settings_server,
    field_name,
    value,
):
    server, store = settings_server

    status, payload = request_json(
        server,
        "POST",
        "/api/settings",
        {
            field_name: value,
        },
    )

    assert status == 409

    assert (
        "Preflight-only"
        in payload["error"]
    )

    assert (
        field_name
        in payload["error"]
    )

    assert (
        getattr(
            store.state(),
            field_name,
        )
        is None
    )


def test_runtime_settings_api_does_not_expose_preflight_fields(
    settings_server,
):
    server, store = settings_server

    store.update(
        model_provider={
            "provider_id": "lmstudio",
            "endpoint_url": (
                "http://models.test:5678"
            ),
        },
        creator_model={
            "provider_id": "lmstudio",
            "endpoint_url": (
                "http://models.test:5678"
            ),
            "model_key": "creator-model",
        },
        creator_compute_resource_id=(
            "nvidia:GPU-creator"
        ),
        chat_model={
            "provider_id": "lmstudio",
            "endpoint_url": (
                "http://models.test:5678"
            ),
            "model_key": "chat-model",
        },
        speech_provider={
            "provider_id": "alltalk",
            "endpoint_url": (
                "http://speech.test/"
                "api/tts-generate"
            ),
            "config": {
                "host_output_dir": (
                    "/srv/alltalk/outputs"
                ),
            },
        },
    )

    status, payload = request_json(
        server,
        "GET",
        "/api/settings",
    )

    assert status == 200

    settings = payload["settings"]

    assert settings == {
        "microphone_mode": "manual",
        "microphone_device_id": None,
        "output_device_id": None,
        "startup_companion_mode": "choose",
        "default_companion_id": None,
        "image_enabled": False,
        "image_endpoint": "http://192.168.1.92:8189",
        "image_lora": "vlnry_v5b_ship.safetensors",
        "image_strength": 0.9,
        "retained_speech_cap": 100,
        "context_max_history_exchanges": 12,
    }

    for field_name in (
        "model_provider",
        "creator_model",
        "creator_compute_resource_id",
        "chat_model",
        "speech_provider",
    ):
        assert (
            field_name
            not in settings
        )


def test_runtime_state_does_not_expose_preflight_fields(
    settings_server,
):
    server, store = settings_server

    store.update(
        chat_model={
            "provider_id": "lmstudio",
            "endpoint_url": (
                "http://models.test:5678"
            ),
            "model_key": "chat-model",
        },
    )

    status, payload = request_json(
        server,
        "GET",
        "/api/state",
    )

    assert status == 200

    for field_name in (
        "model_provider",
        "creator_model",
        "creator_compute_resource_id",
        "chat_model",
        "speech_provider",
    ):
        assert (
            field_name
            not in payload["settings"]
        )
