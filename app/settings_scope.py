from dataclasses import asdict


PREFLIGHT_ONLY_APPLICATION_SETTINGS = (
    frozenset(
        {
            "model_provider",
            "creator_model",
            "creator_compute_resource_id",
            "chat_model",
            "speech_provider",
            "deployment_profile",
            "remember_last_companion",
            "last_companion_id",
        }
    )
)

LEGACY_PREFLIGHT_ONLY_APPLICATION_SETTINGS = (
    frozenset(
        {
            "qwen_voice_design_installation",
        }
    )
)


def runtime_application_settings_payload(
    settings,
):
    """
    Serialize only settings that are safe to
    expose while a companion is active.

    Infrastructure configuration is intentionally
    absent from the active companion server.
    """

    payload = asdict(
        settings
    )

    return {
        key: value
        for key, value
        in payload.items()
        if (
            key
            not in
            PREFLIGHT_ONLY_APPLICATION_SETTINGS
        )
    }


def preflight_application_settings_payload(
    settings,
):
    """
    Serialize application infrastructure that
    belongs to preflight/main-menu configuration.

    This deliberately contains no companion
    memory or canon state.
    """

    payload = asdict(
        settings
    )

    return {
        key: payload[key]
        for key
        in sorted(
            PREFLIGHT_ONLY_APPLICATION_SETTINGS
        )
    }


def blocked_runtime_application_settings(
    updates,
):
    """
    Return infrastructure fields that a running
    companion is not allowed to mutate.
    """

    return tuple(
        sorted(
            set(updates)
            & (
                PREFLIGHT_ONLY_APPLICATION_SETTINGS
                | LEGACY_PREFLIGHT_ONLY_APPLICATION_SETTINGS
            )
        )
    )


RUNTIME_APPLICATION_SETTINGS = (
    "microphone_mode",
    "microphone_device_id",
    "output_device_id",
    "startup_companion_mode",
    "default_companion_id",
)


def blocked_preflight_application_settings(
    payload,
):
    """
    Return known runtime-only fields submitted to the preflight server.

    Unknown fields are deliberately left to ApplicationSettingsStore so its
    normal validation continues to reject them as unsupported settings.
    """

    if not isinstance(
        payload,
        dict,
    ):
        return ()

    return tuple(
        sorted(
            set(payload)
            & set(
                RUNTIME_APPLICATION_SETTINGS
            )
        )
    )
