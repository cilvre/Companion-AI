from copy import deepcopy
from dataclasses import dataclass


_INSTALLATION_FIELDS = frozenset(
    {
        "python_executable",
        "model_path",
    }
)


def _required_text(
    value,
    *,
    field_name,
):
    if not isinstance(
        value,
        str,
    ):
        raise TypeError(
            f"{field_name} must be a string"
        )

    value = value.strip()

    if not value:
        raise ValueError(
            f"{field_name} must not be blank"
        )

    return value


@dataclass(frozen=True)
class QwenVoiceDesignInstallationSettings:
    """
    Durable machine-local coordinates for a Qwen VoiceDesign installation.

    These settings record what the operator configured on this Companion AI
    host. They deliberately do not verify that either path currently exists.

    Launch-time materialization is responsible for resolving and validating
    the configured Python executable and model directory before Companion AI
    attempts to own a local VoiceDesign process.
    """

    python_executable: str
    model_path: str

    def __post_init__(
        self,
    ):
        object.__setattr__(
            self,
            "python_executable",
            _required_text(
                self.python_executable,
                field_name=(
                    "python_executable"
                ),
            ),
        )

        object.__setattr__(
            self,
            "model_path",
            _required_text(
                self.model_path,
                field_name="model_path",
            ),
        )

    @classmethod
    def from_value(
        cls,
        value,
        *,
        field_name=(
            "qwen_voice_design_installation"
        ),
    ):
        if value is None:
            return None

        if isinstance(
            value,
            cls,
        ):
            return deepcopy(
                value
            )

        if not isinstance(
            value,
            dict,
        ):
            raise TypeError(
                f"{field_name} must be an "
                "object or null"
            )

        unknown = (
            set(value)
            - _INSTALLATION_FIELDS
        )

        if unknown:
            raise ValueError(
                f"Unsupported {field_name} field: "
                + ", ".join(
                    sorted(
                        unknown
                    )
                )
            )

        missing = (
            _INSTALLATION_FIELDS
            - set(value)
        )

        if missing:
            raise ValueError(
                f"{field_name} is missing: "
                + ", ".join(
                    sorted(
                        missing
                    )
                )
            )

        return cls(
            python_executable=value[
                "python_executable"
            ],
            model_path=value[
                "model_path"
            ],
        )
