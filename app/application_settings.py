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
from app.qwen_voice_design_installation import (
    QwenVoiceDesignInstallationSettings,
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

SETTING_FIELDS = frozenset(
    {
        "microphone_mode",
        "microphone_device_id",
        "output_device_id",
        "startup_companion_mode",
        "default_companion_id",
        "model_provider",
        "creator_model",
        "creator_compute_resource_id",
        "chat_model",
        "speech_provider",
        "qwen_voice_design_installation",
    }
)


@dataclass(frozen=True)
class ApplicationSettings:
    microphone_mode: str = "manual"
    microphone_device_id: str | None = None
    output_device_id: str | None = None
    startup_companion_mode: str = "choose"
    default_companion_id: str | None = None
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
    qwen_voice_design_installation: (
        QwenVoiceDesignInstallationSettings
        | None
    ) = None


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

    unknown = set(values) - SETTING_FIELDS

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

    qwen_voice_design_installation = (
        QwenVoiceDesignInstallationSettings
        .from_value(
            values.get(
                "qwen_voice_design_installation"
            ),
            field_name=(
                "qwen_voice_design_installation"
            ),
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

    return ApplicationSettings(
        microphone_mode=microphone_mode,
        microphone_device_id=(
            microphone_device_id
        ),
        output_device_id=output_device_id,
        startup_companion_mode=startup_mode,
        default_companion_id=(
            default_companion_id
        ),
        model_provider=model_provider,
        creator_model=creator_model,
        creator_compute_resource_id=(
            creator_compute_resource_id
        ),
        chat_model=chat_model,
        speech_provider=speech_provider,
        qwen_voice_design_installation=(
            qwen_voice_design_installation
        ),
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
        unknown = set(updates) - SETTING_FIELDS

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
            values = asdict(
                self._settings
            )

            values.update(updates)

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
