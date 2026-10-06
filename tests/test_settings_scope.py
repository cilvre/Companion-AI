from app.application_settings import (
    ApplicationSettings,
)
from app.model_provider_selection import (
    ModelProviderSelection,
)
from app.model_selection import (
    ModelSelection,
)
from app.settings_scope import (
    PREFLIGHT_ONLY_APPLICATION_SETTINGS,
    blocked_runtime_application_settings,
    preflight_application_settings_payload,
    runtime_application_settings_payload,
)
from app.speech_provider_selection import (
    SpeechProviderSelection,
)


def configured_settings():
    return ApplicationSettings(
        microphone_mode="push_to_talk",
        microphone_device_id="mic-1",
        output_device_id="sink-1",
        startup_companion_mode="choose",
        model_provider=(
            ModelProviderSelection(
                provider_id="lmstudio",
                endpoint_url=(
                    "http://models.test:1234"
                ),
            )
        ),
        creator_model=(
            ModelSelection(
                provider_id="lmstudio",
                endpoint_url=(
                    "http://models.test:1234"
                ),
                model_key="creator-model",
            )
        ),
        creator_compute_resource_id=(
            "nvidia:GPU-creator"
        ),
        chat_model=(
            ModelSelection(
                provider_id="lmstudio",
                endpoint_url=(
                    "http://models.test:1234"
                ),
                model_key="chat-model",
            )
        ),
        speech_provider=(
            SpeechProviderSelection(
                provider_id="alltalk",
                endpoint_url=(
                    "http://speech.test/"
                    "api/tts-generate"
                ),
                config={
                    "host_output_dir": (
                        "/srv/alltalk/outputs"
                    ),
                },
            )
        ),
    )


def test_runtime_payload_hides_preflight_infrastructure():
    payload = (
        runtime_application_settings_payload(
            configured_settings()
        )
    )

    assert payload == {
        "microphone_mode": "push_to_talk",
        "microphone_device_id": "mic-1",
        "output_device_id": "sink-1",
        "startup_companion_mode": "choose",
        "default_companion_id": None,
    }

    assert (
        set(payload)
        .isdisjoint(
            PREFLIGHT_ONLY_APPLICATION_SETTINGS
        )
    )


def test_preflight_payload_contains_only_infrastructure():
    payload = (
        preflight_application_settings_payload(
            configured_settings()
        )
    )

    assert set(payload) == (
        PREFLIGHT_ONLY_APPLICATION_SETTINGS
    )

    assert (
        payload[
            "model_provider"
        ][
            "provider_id"
        ]
        == "lmstudio"
    )

    assert (
        payload[
            "creator_model"
        ][
            "model_key"
        ]
        == "creator-model"
    )

    assert (
        payload[
            "creator_compute_resource_id"
        ]
        == "nvidia:GPU-creator"
    )

    assert (
        payload[
            "chat_model"
        ][
            "model_key"
        ]
        == "chat-model"
    )

    assert (
        payload[
            "speech_provider"
        ][
            "provider_id"
        ]
        == "alltalk"
    )


def test_runtime_blocking_detects_only_preflight_fields():
    blocked = (
        blocked_runtime_application_settings(
            {
                "output_device_id": "sink-2",
                "chat_model": {},
                "creator_compute_resource_id": (
                    "nvidia:GPU-creator"
                ),
                "speech_provider": {},
                "model_provider": {},
            }
        )
    )

    assert blocked == (
        "chat_model",
        "creator_compute_resource_id",
        "model_provider",
        "speech_provider",
    )


def test_runtime_safe_settings_are_not_blocked():
    blocked = (
        blocked_runtime_application_settings(
            {
                "microphone_mode": "manual",
                "microphone_device_id": None,
                "output_device_id": None,
                "startup_companion_mode": (
                    "choose"
                ),
                "default_companion_id": None,
            }
        )
    )

    assert blocked == ()


def test_preflight_payload_exposes_only_infrastructure_settings():
    from app.application_settings import (
        ApplicationSettings,
    )
    from app.model_provider_selection import (
        ModelProviderSelection,
    )
    from app.model_selection import (
        ModelSelection,
    )
    from app.settings_scope import (
        preflight_application_settings_payload,
    )
    from app.speech_provider_selection import (
        SpeechProviderSelection,
    )

    settings = ApplicationSettings(
        microphone_mode="push_to_talk",
        microphone_device_id="mic-1",
        output_device_id="speaker-1",
        startup_companion_mode="choose",
        model_provider=(
            ModelProviderSelection(
                provider_id="lmstudio",
                endpoint_url=(
                    "http://models.test:1234"
                ),
            )
        ),
        creator_model=(
            ModelSelection(
                provider_id="lmstudio",
                endpoint_url=(
                    "http://models.test:1234"
                ),
                model_key="creator-model",
            )
        ),
        creator_compute_resource_id=(
            "nvidia:GPU-creator"
        ),
        chat_model=(
            ModelSelection(
                provider_id="lmstudio",
                endpoint_url=(
                    "http://models.test:1234"
                ),
                model_key="chat-model",
            )
        ),
        speech_provider=(
            SpeechProviderSelection(
                provider_id="alltalk",
                endpoint_url=(
                    "http://speech.test/"
                    "api/tts-generate"
                ),
                config={
                    "host_output_dir": (
                        "/srv/alltalk/outputs"
                    ),
                },
            )
        ),
    )

    payload = (
        preflight_application_settings_payload(
            settings
        )
    )

    assert set(payload) == {
        "model_provider",
        "creator_model",
        "creator_compute_resource_id",
        "chat_model",
        "speech_provider",
        "qwen_voice_design_installation",
    }

    assert (
        payload["model_provider"]
        ["provider_id"]
        == "lmstudio"
    )

    assert (
        payload["creator_model"]
        ["model_key"]
        == "creator-model"
    )

    assert (
        payload[
            "creator_compute_resource_id"
        ]
        == "nvidia:GPU-creator"
    )

    assert (
        payload["chat_model"]
        ["model_key"]
        == "chat-model"
    )

    assert (
        payload["speech_provider"]
        ["provider_id"]
        == "alltalk"
    )

    for field_name in (
        "microphone_mode",
        "microphone_device_id",
        "output_device_id",
        "startup_companion_mode",
        "default_companion_id",
    ):
        assert field_name not in payload


def test_preflight_scope_blocks_runtime_settings_only():
    from app.settings_scope import (
        blocked_preflight_application_settings,
    )

    blocked = (
        blocked_preflight_application_settings(
            {
                "microphone_mode": "manual",
                "output_device_id": "speaker-1",
                "startup_companion_mode": "choose",
                "model_provider": {
                    "provider_id": "lmstudio",
                },
                "speech_provider": None,
                "unknown_setting": True,
            }
        )
    )

    assert blocked == (
        "microphone_mode",
        "output_device_id",
        "startup_companion_mode",
    )

    assert (
        blocked_preflight_application_settings(
            {
                "model_provider": None,
                "creator_model": None,
                "creator_compute_resource_id": None,
                "chat_model": None,
                "speech_provider": None,
            }
        )
        == ()
    )


def test_preflight_payload_exposes_provider_deployment_topology():
    settings = ApplicationSettings(
        model_provider=(
            ModelProviderSelection(
                provider_id="lmstudio",
                deployment="remote",
                endpoint_url=(
                    "http://models.test:1234"
                ),
            )
        ),
        speech_provider=(
            SpeechProviderSelection(
                provider_id="qwen",
                deployment="local",
                endpoint_url=(
                    "http://127.0.0.1:9000/"
                    "api/synthesize"
                ),
                config={
                    "runtime": {
                        "model": "runtime-a",
                    },
                },
            )
        ),
    )

    payload = (
        preflight_application_settings_payload(
            settings
        )
    )

    assert (
        payload[
            "model_provider"
        ][
            "deployment"
        ]
        == "remote"
    )

    assert (
        payload[
            "speech_provider"
        ][
            "deployment"
        ]
        == "local"
    )


def test_runtime_payload_still_hides_provider_deployment_topology():
    settings = ApplicationSettings(
        model_provider=(
            ModelProviderSelection(
                provider_id="lmstudio",
                deployment="local",
                endpoint_url=(
                    "http://127.0.0.1:1234"
                ),
            )
        ),
        speech_provider=(
            SpeechProviderSelection(
                provider_id="qwen",
                deployment="local",
                endpoint_url=(
                    "http://127.0.0.1:9000/"
                    "api/synthesize"
                ),
            )
        ),
    )

    payload = (
        runtime_application_settings_payload(
            settings
        )
    )

    assert "model_provider" not in payload
    assert "creator_compute_resource_id" not in payload
    assert "speech_provider" not in payload
    assert (
        "qwen_voice_design_installation"
        not in payload
    )
    assert "deployment" not in payload



def test_preflight_payload_exposes_qwen_voice_design_installation():
    from app.qwen_voice_design_installation import (
        QwenVoiceDesignInstallationSettings,
    )

    settings = ApplicationSettings(
        qwen_voice_design_installation=(
            QwenVoiceDesignInstallationSettings(
                python_executable=(
                    "/opt/qwen/bin/python"
                ),
                model_path=(
                    "/srv/models/qwen-voice-design"
                ),
            )
        )
    )

    payload = (
        preflight_application_settings_payload(
            settings
        )
    )

    assert (
        payload[
            "qwen_voice_design_installation"
        ]
        == {
            "python_executable": (
                "/opt/qwen/bin/python"
            ),
            "model_path": (
                "/srv/models/qwen-voice-design"
            ),
        }
    )


def test_runtime_blocking_treats_qwen_installation_as_preflight_only():
    blocked = (
        blocked_runtime_application_settings(
            {
                "qwen_voice_design_installation": {
                    "python_executable": (
                        "/opt/qwen/bin/python"
                    ),
                    "model_path": (
                        "/srv/models/qwen"
                    ),
                },
            }
        )
    )

    assert blocked == (
        "qwen_voice_design_installation",
    )
