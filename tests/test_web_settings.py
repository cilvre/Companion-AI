import http.client
import json
from threading import Thread

import pytest

from app.application_settings import (
    ApplicationSettingsStore,
)
from app.companion import CompanionProfile
import app.web_server as web_server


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

    server = web_server.create_server(
        host="127.0.0.1",
        port=0,
    )

    thread = Thread(
        target=server.serve_forever,
        daemon=True,
    )

    thread.start()

    try:
        yield server, store

    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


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
        "creator_model": None,
        "chat_model": None,
        "speech_provider": None,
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
        "creator_model": None,
        "chat_model": None,
        "speech_provider": None,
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



def test_model_selections_can_be_saved_through_settings_api(
    settings_server,
):
    server, store = settings_server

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

    status, payload = request_json(
        server,
        "POST",
        "/api/settings",
        {
            "creator_model": model,
            "chat_model": model,
        },
    )

    assert status == 200

    assert (
        payload[
            "settings"
        ]["creator_model"]
        == model
    )

    assert (
        payload[
            "settings"
        ]["chat_model"]
        == model
    )

    reloaded = ApplicationSettingsStore(
        store.path
    ).state()

    assert (
        reloaded.creator_model
        == reloaded.chat_model
    )


def test_model_settings_api_rejects_display_name_as_identity(
    settings_server,
):
    server, store = settings_server

    status, payload = request_json(
        server,
        "POST",
        "/api/settings",
        {
            "chat_model": {
                "provider_id": "lmstudio",
                "model_key": "model-a",
                "display_name": (
                    "Friendly label"
                ),
            },
        },
    )

    assert status == 400
    assert "error" in payload

    assert (
        store.state().chat_model
        is None
    )



def test_model_catalog_endpoint_exposes_models(
    settings_server,
):
    from app.model_catalog import (
        AvailableModel,
    )

    server, _store = settings_server

    class FakeCatalog:
        def list_models(
            self,
        ):
            return (
                AvailableModel(
                    provider_id="lmstudio",
                    endpoint_url=(
                        "http://127.0.0.1:1234"
                    ),
                    model_key="model-a",
                    display_name="Model A",
                    params_string="8B",
                    architecture="llama",
                    max_context_length=131072,
                    loaded=True,
                    loaded_instance_count=1,
                    loaded_instance_identifier=(
                        "runtime-a"
                    ),
                    loaded_load_config={
                        "contextLength": 8192,
                    },
                ),
            )

    server.model_catalog = (
        FakeCatalog()
    )

    status, payload = request_json(
        server,
        "GET",
        "/api/models",
    )

    assert status == 200

    assert (
        payload["models"][0]["model_key"]
        == "model-a"
    )

    assert (
        payload["models"][0][
            "loaded_instance_identifier"
        ]
        == "runtime-a"
    )

    assert (
        payload["models"][0][
            "loaded_load_config"
        ]["contextLength"]
        == 8192
    )


def test_model_catalog_endpoint_fails_closed_when_unconfigured(
    settings_server,
):
    server, _store = settings_server

    server.model_catalog = None

    status, payload = request_json(
        server,
        "GET",
        "/api/models",
    )

    assert status == 503
    assert "error" in payload


def test_speech_provider_can_be_saved_through_settings_api(
    settings_server,
):
    server, store = settings_server

    selection = {
        "provider_id": "qwen",
        "endpoint_url": (
            "http://127.0.0.1:9000"
        ),
        "config": {
            "runtime": {
                "model": "runtime-a",
            },
            "provisioning": {
                "model": "provisioning-a",
            },
        },
    }

    status, payload = request_json(
        server,
        "POST",
        "/api/settings",
        {
            "speech_provider": (
                selection
            ),
        },
    )

    assert status == 200

    assert (
        payload["settings"][
            "speech_provider"
        ]
        == selection
    )

    reloaded = ApplicationSettingsStore(
        store.path
    ).state()

    assert (
        reloaded.speech_provider.provider_id
        == "qwen"
    )

    assert (
        reloaded.speech_provider.config[
            "runtime"
        ]["model"]
        == "runtime-a"
    )


def test_speech_provider_api_rejects_generic_model_identity(
    settings_server,
):
    server, store = settings_server

    status, payload = request_json(
        server,
        "POST",
        "/api/settings",
        {
            "speech_provider": {
                "provider_id": "qwen",
                "model_key": (
                    "generic-model-field"
                ),
            },
        },
    )

    assert status == 400
    assert "error" in payload

    assert (
        store.state().speech_provider
        is None
    )


def test_speech_provider_catalog_endpoint_exposes_providers(
    settings_server,
):
    from app.speech_provider_catalog import (
        AvailableSpeechProvider,
    )
    from app.speech_provider_selection import (
        SpeechProviderSelection,
    )

    server, _store = settings_server

    class FakeCatalog:
        def list_providers(
            self,
        ):
            return (
                AvailableSpeechProvider(
                    provider_id="alltalk",
                    display_name="AllTalk",
                    description=(
                        "Local speech server."
                    ),
                    endpoint_required=True,
                    default_selection=(
                        SpeechProviderSelection(
                            provider_id="alltalk",
                            endpoint_url=(
                                "http://speech.test/"
                                "api/tts-generate"
                            ),
                            config={
                                "host_output_dir": (
                                    "/srv/alltalk/"
                                    "outputs"
                                ),
                                "language": "en",
                                "timeout_seconds": 90,
                            },
                        )
                    ),
                ),
            )

    server.speech_provider_catalog = (
        FakeCatalog()
    )

    status, payload = request_json(
        server,
        "GET",
        "/api/speech/providers",
    )

    assert status == 200

    assert payload == {
        "providers": [
            {
                "provider_id": "alltalk",
                "display_name": "AllTalk",
                "description": (
                    "Local speech server."
                ),
                "endpoint_required": True,
                "default_selection": {
                    "provider_id": "alltalk",
                    "endpoint_url": (
                        "http://speech.test/"
                        "api/tts-generate"
                    ),
                    "config": {
                        "host_output_dir": (
                            "/srv/alltalk/outputs"
                        ),
                        "language": "en",
                        "timeout_seconds": 90,
                    },
                },
            },
        ],
    }


def test_speech_provider_catalog_endpoint_fails_closed_when_unconfigured(
    settings_server,
):
    server, _store = settings_server

    server.speech_provider_catalog = None

    status, payload = request_json(
        server,
        "GET",
        "/api/speech/providers",
    )

    assert status == 503
    assert "error" in payload
