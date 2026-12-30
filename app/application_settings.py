from copy import deepcopy
from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path
import tempfile
from threading import RLock

from app.model_provider_selection import (
    ModelProviderSelection,
)
from app.model_selection import (
    ModelSelection,
)
from app.speech_provider_selection import (
    SpeechProviderSelection,
)
from app.paths import application_settings_path


VALID_MICROPHONE_MODES = frozenset(
    {
        "manual",
        "push_to_talk",
    }
)

VALID_STARTUP_COMPANION_MODES = frozenset(
    {
        "choose",
        "default",
    }
)

# Fallback only: the configured image_endpoint setting is the source of
# truth for the ComfyUI address (user decision, 2026-12-05). Site IPs
# must never be baked into code; this default applies only when nothing
# has ever been configured, and ComfyUI is expected local to the
# services host.
DEFAULT_IMAGE_ENDPOINT = "http://127.0.0.1:8189"

from app.capability_probe import VALID_DEPLOYMENT_PROFILES


SETTING_FIELDS = frozenset(
    {
        "microphone_mode",
        "microphone_device_id",
        "output_device_id",
        "startup_companion_mode",
        "default_companion_id",
        "remember_last_companion",
        "last_companion_id",
        "model_provider",
        "creator_model",
        "creator_compute_resource_id",
        "chat_model",
        "speech_provider",
        "deployment_profile",
        "image_enabled",
        "image_endpoint",
        "image_lora",
        "image_strength",
        "retained_speech_cap",
        "context_max_history_exchanges",
        "lan_access_enabled",
        "https_enabled",
        "fast_speech",
        "speech_prebuffer_seconds",
    }
)

@dataclass(frozen=True)
class ApplicationSettings:
    microphone_mode: str = "manual"
    microphone_device_id: str | None = None
    output_device_id: str | None = None
    startup_companion_mode: str = "choose"
    default_companion_id: str | None = None
    remember_last_companion: bool = False
    last_companion_id: str | None = None
    model_provider: (
        ModelProviderSelection
        | None
    ) = None
    creator_model: ModelSelection | None = None
    creator_compute_resource_id: str | None = None
    chat_model: ModelSelection | None = None
    speech_provider: (
        SpeechProviderSelection
        | None
    ) = None
    deployment_profile: str = "auto"
    image_enabled: bool = False
    image_endpoint: str = DEFAULT_IMAGE_ENDPOINT
    image_lora: str = "vlnry_v5b_ship.safetensors"
    image_strength: float = 0.9
    retained_speech_cap: int = 100
    context_max_history_exchanges: int = 12
    lan_access_enabled: bool = False
    https_enabled: bool = False
    fast_speech: bool = False
    speech_prebuffer_seconds: float = 0.0


def _validate_optional_string(
    value,
    *,
    field_name,
):
    if value is None:
        return None

    if not isinstance(value, str):
        raise TypeError(
            f"{field_name} must be a string or null"
        )

    if not value.strip():
        raise ValueError(
            f"{field_name} must not be blank"
        )

    return value


def _settings_from_mapping(
    values,
) -> ApplicationSettings:
    if not isinstance(values, dict):
        raise TypeError(
            "application settings must be an object"
        )

    unknown = (
        set(values)
        - SETTING_FIELDS
    )

    if unknown:
        raise ValueError(
            "Unsupported application setting: "
            + ", ".join(sorted(unknown))
        )

    microphone_mode = values.get(
        "microphone_mode",
        "manual",
    )

    if not isinstance(
        microphone_mode,
        str,
    ):
        raise TypeError(
            "microphone_mode must be a string"
        )

    if microphone_mode not in VALID_MICROPHONE_MODES:
        raise ValueError(
            "microphone_mode must be one of: "
            + ", ".join(
                sorted(VALID_MICROPHONE_MODES)
            )
        )

    microphone_device_id = (
        _validate_optional_string(
            values.get(
                "microphone_device_id"
            ),
            field_name="microphone_device_id",
        )
    )

    output_device_id = (
        _validate_optional_string(
            values.get(
                "output_device_id"
            ),
            field_name="output_device_id",
        )
    )

    startup_mode = values.get(
        "startup_companion_mode",
        "choose",
    )

    if not isinstance(startup_mode, str):
        raise TypeError(
            "startup_companion_mode must be a string"
        )

    if (
        startup_mode
        not in VALID_STARTUP_COMPANION_MODES
    ):
        raise ValueError(
            "startup_companion_mode must be one of: "
            + ", ".join(
                sorted(
                    VALID_STARTUP_COMPANION_MODES
                )
            )
        )

    default_companion_id = (
        _validate_optional_string(
            values.get(
                "default_companion_id"
            ),
            field_name="default_companion_id",
        )
    )

    model_provider = (
        ModelProviderSelection.from_value(
            values.get(
                "model_provider"
            ),
            field_name="model_provider",
        )
    )

    creator_model = (
        ModelSelection.from_value(
            values.get(
                "creator_model"
            ),
            field_name="creator_model",
        )
    )

    creator_compute_resource_id = (
        _validate_optional_string(
            values.get(
                "creator_compute_resource_id"
            ),
            field_name=(
                "creator_compute_resource_id"
            ),
        )
    )

    if creator_compute_resource_id is not None:
        creator_compute_resource_id = (
            creator_compute_resource_id.strip()
        )

    chat_model = (
        ModelSelection.from_value(
            values.get(
                "chat_model"
            ),
            field_name="chat_model",
        )
    )

    speech_provider = (
        SpeechProviderSelection.from_value(
            values.get(
                "speech_provider"
            ),
            field_name="speech_provider",
        )
    )

    if (
        startup_mode == "default"
        and default_companion_id is None
    ):
        raise ValueError(
            "default_companion_id is required "
            "when startup_companion_mode is default"
        )

    if (
        startup_mode == "choose"
        and default_companion_id is not None
    ):
        raise ValueError(
            "default_companion_id must be null "
            "when startup_companion_mode is choose"
        )

    deployment_profile = values.get(
        "deployment_profile",
        "auto",
    )
    if not isinstance(deployment_profile, str):
        raise TypeError("deployment_profile must be a string")
    deployment_profile = deployment_profile.strip()
    if deployment_profile not in VALID_DEPLOYMENT_PROFILES:
        raise ValueError(
            "deployment_profile must be one of: "
            + ", ".join(sorted(VALID_DEPLOYMENT_PROFILES))
        )

    image_enabled = values.get("image_enabled", False)
    if not isinstance(image_enabled, bool):
        raise TypeError("image_enabled must be a boolean")

    image_endpoint = values.get(
        "image_endpoint",
        DEFAULT_IMAGE_ENDPOINT,
    )
    if not isinstance(image_endpoint, str) or not image_endpoint.strip():
        raise ValueError("image_endpoint must be a non-empty string")
    image_endpoint = image_endpoint.strip()
    if not image_endpoint.startswith(("http://", "https://")):
        raise ValueError("image_endpoint must be an http(s) URL")

    image_lora = values.get(
        "image_lora",
        "vlnry_v5b_ship.safetensors",
    )
    if not isinstance(image_lora, str) or not image_lora.strip():
        raise ValueError("image_lora must be a non-empty string")
    image_lora = image_lora.strip()

    image_strength = values.get("image_strength", 0.9)
    if (
        isinstance(image_strength, bool)
        or not isinstance(image_strength, (int, float))
        or not 0.0 <= float(image_strength) <= 2.0
    ):
        raise ValueError(
            "image_strength must be a number between 0.0 and 2.0"
        )
    image_strength = float(image_strength)

    retained_speech_cap = values.get("retained_speech_cap", 100)
    if (
        isinstance(retained_speech_cap, bool)
        or not isinstance(retained_speech_cap, int)
        or retained_speech_cap < 0
    ):
        raise ValueError(
            "retained_speech_cap must be a non-negative integer"
        )

    context_max_history_exchanges = values.get(
        "context_max_history_exchanges",
        12,
    )
    if (
        isinstance(context_max_history_exchanges, bool)
        or not isinstance(context_max_history_exchanges, int)
        or context_max_history_exchanges < 0
    ):
        raise ValueError(
            "context_max_history_exchanges must be a "
            "non-negative integer"
        )

    remember_last_companion = values.get(
        "remember_last_companion",
        False,
    )
    if not isinstance(remember_last_companion, bool):
        raise TypeError("remember_last_companion must be a boolean")

    last_companion_id = _validate_optional_string(
        values.get("last_companion_id"),
        field_name="last_companion_id",
    )

    lan_access_enabled = values.get(
        "lan_access_enabled",
        False,
    )
    if not isinstance(lan_access_enabled, bool):
        raise TypeError("lan_access_enabled must be a boolean")

    https_enabled = values.get(
        "https_enabled",
        False,
    )
    if not isinstance(https_enabled, bool):
        raise TypeError("https_enabled must be a boolean")

    fast_speech = values.get(
        "fast_speech",
        False,
    )
    if not isinstance(fast_speech, bool):
        raise TypeError("fast_speech must be a boolean")

    speech_prebuffer_seconds = values.get(
        "speech_prebuffer_seconds",
        0.0,
    )
    if isinstance(speech_prebuffer_seconds, bool) or not isinstance(
        speech_prebuffer_seconds, (int, float)
    ):
        raise TypeError("speech_prebuffer_seconds must be a number")
    speech_prebuffer_seconds = float(speech_prebuffer_seconds)
    if not 0.0 <= speech_prebuffer_seconds <= 10.0:
        raise ValueError(
            "speech_prebuffer_seconds must be between 0 and 10"
        )

    return ApplicationSettings(
        deployment_profile=deployment_profile,
        microphone_mode=microphone_mode,
        microphone_device_id=(
            microphone_device_id
        ),
        output_device_id=output_device_id,
        startup_companion_mode=startup_mode,
        default_companion_id=(
            default_companion_id
        ),
        remember_last_companion=remember_last_companion,
        last_companion_id=last_companion_id,
        model_provider=model_provider,
        creator_model=creator_model,
        creator_compute_resource_id=(
            creator_compute_resource_id
        ),
        chat_model=chat_model,
        speech_provider=speech_provider,
        image_enabled=image_enabled,
        image_endpoint=image_endpoint,
        image_lora=image_lora,
        image_strength=image_strength,
        retained_speech_cap=retained_speech_cap,
        context_max_history_exchanges=(
            context_max_history_exchanges
        ),
        lan_access_enabled=lan_access_enabled,
        https_enabled=https_enabled,
        fast_speech=fast_speech,
        speech_prebuffer_seconds=speech_prebuffer_seconds,
    )


class ApplicationSettingsStore:
    """
    Persistent application-level preferences.

    These settings belong to Companion AI itself, not to any individual
    companion or relationship.
    """

    def __init__(
        self,
        path=None,
    ):
        self._lock = RLock()

        self._path = Path(
            path
            if path is not None
            else application_settings_path()
        )

        self._settings = self._load()

    @property
    def path(self) -> Path:
        return self._path

    def state(self) -> ApplicationSettings:
        with self._lock:
            return deepcopy(
                self._settings
            )

    def _load(self) -> ApplicationSettings:
        if not self._path.exists():
            return ApplicationSettings()

        try:
            payload = json.loads(
                self._path.read_text(
                    encoding="utf-8"
                )
            )
        except (
            OSError,
            UnicodeDecodeError,
            json.JSONDecodeError,
        ) as exc:
            raise ValueError(
                "Application settings file "
                "could not be read"
            ) from exc

        return _settings_from_mapping(
            payload
        )

    def reload(self) -> ApplicationSettings:
        with self._lock:
            self._settings = self._load()

            return deepcopy(
                self._settings
            )

    def update(
        self,
        **updates,
    ) -> ApplicationSettings:
        unknown = (
            set(updates)
            - SETTING_FIELDS
        )

        if unknown:
            raise ValueError(
                "Unsupported application setting: "
                + ", ".join(sorted(unknown))
            )

        if not updates:
            raise ValueError(
                "No application setting was provided"
            )

        with self._lock:
            active_updates = {
                key: value
                for key, value
                in updates.items()
                if key in SETTING_FIELDS
            }

            values = asdict(
                self._settings
            )

            values.update(
                active_updates
            )

            candidate = _settings_from_mapping(
                values
            )

            self._write(candidate)
            self._settings = candidate

            return deepcopy(
                self._settings
            )

    def _write(
        self,
        settings,
    ):
        parent = self._path.parent
        parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        descriptor, temporary_name = (
            tempfile.mkstemp(
                prefix=f".{self._path.name}.",
                suffix=".tmp",
                dir=parent,
            )
        )

        temporary_path = Path(
            temporary_name
        )

        try:
            with os.fdopen(
                descriptor,
                "w",
                encoding="utf-8",
            ) as handle:
                json.dump(
                    asdict(settings),
                    handle,
                    indent=2,
                    sort_keys=True,
                )
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())

            os.chmod(
                temporary_path,
                0o600,
            )

            os.replace(
                temporary_path,
                self._path,
            )

        finally:
            temporary_path.unlink(
                missing_ok=True
            )


APPLICATION_SETTINGS = ApplicationSettingsStore()
