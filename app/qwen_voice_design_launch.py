from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from app.paths import (
    PROJECT_ROOT,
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


def _existing_file(
    value,
    *,
    field_name,
):
    try:
        path = (
            Path(value)
            .expanduser()
            .resolve()
        )
    except (
        TypeError,
        ValueError,
    ) as exc:
        raise TypeError(
            f"{field_name} must be a path"
        ) from exc

    if not path.is_file():
        raise FileNotFoundError(
            f"{field_name} not found: {path}"
        )

    return path


def _existing_directory(
    value,
    *,
    field_name,
):
    try:
        path = (
            Path(value)
            .expanduser()
            .resolve()
        )
    except (
        TypeError,
        ValueError,
    ) as exc:
        raise TypeError(
            f"{field_name} must be a path"
        ) from exc

    if not path.is_dir():
        raise FileNotFoundError(
            f"{field_name} not found: {path}"
        )

    return path


@dataclass(frozen=True)
class QwenVoiceDesignLocalInstallation:
    """
    Machine-local artifacts required to launch Qwen VoiceDesign.

    These values are deliberately separate from SpeechProviderSelection.
    They describe how this Companion AI host has Qwen installed, not the
    portable provider/model/deployment choice.

    python_executable points at a Python environment containing qwen_tts,
    PyTorch, FastAPI/Uvicorn, and the VoiceDesign service dependencies.

    model_path is the local directory containing the selected VoiceDesign
    model artifact. It is distinct from the logical model identity carried
    in provider configuration and generation requests.
    """

    python_executable: Path
    model_path: Path

    def __post_init__(
        self,
    ):
        object.__setattr__(
            self,
            "python_executable",
            _existing_file(
                self.python_executable,
                field_name=(
                    "python_executable"
                ),
            ),
        )

        object.__setattr__(
            self,
            "model_path",
            _existing_directory(
                self.model_path,
                field_name="model_path",
            ),
        )


@dataclass(frozen=True)
class QwenVoiceDesignLaunchPlan:
    """
    Exact local process invocation for one configured VoiceDesign service.

    This object is planning only. Constructing it never starts, stops,
    probes, or otherwise owns a process.
    """

    command: tuple[
        str,
        ...,
    ]
    working_directory: Path
    health_url: str


def _local_service_endpoint(
    endpoint_url,
):
    endpoint_url = _required_text(
        endpoint_url,
        field_name=(
            "voice_design.endpoint_url"
        ),
    )

    try:
        parsed = urlsplit(
            endpoint_url
        )
    except ValueError as exc:
        raise ValueError(
            "voice_design.endpoint_url "
            "must be a valid HTTP URL"
        ) from exc

    if parsed.scheme != "http":
        raise ValueError(
            "local Qwen VoiceDesign endpoint "
            "must use http"
        )

    if not parsed.hostname:
        raise ValueError(
            "local Qwen VoiceDesign endpoint "
            "must include a host"
        )

    if (
        parsed.username is not None
        or parsed.password is not None
    ):
        raise ValueError(
            "local Qwen VoiceDesign endpoint "
            "must not contain credentials"
        )

    if parsed.query or parsed.fragment:
        raise ValueError(
            "local Qwen VoiceDesign endpoint "
            "must not contain query or fragment"
        )

    if (
        parsed.path.rstrip("/")
        != "/api/voice-design"
    ):
        raise ValueError(
            "local Qwen VoiceDesign endpoint "
            "must use /api/voice-design"
        )

    try:
        port = (
            parsed.port
            if parsed.port is not None
            else 80
        )
    except ValueError as exc:
        raise ValueError(
            "local Qwen VoiceDesign endpoint "
            "contains an invalid port"
        ) from exc

    health = parsed._replace(
        path="/health",
        query="",
        fragment="",
    )

    return (
        parsed.hostname,
        port,
        health.geturl(),
    )


def build_qwen_voice_design_launch_plan(
    voice_design_config,
    installation,
    *,
    project_root=PROJECT_ROOT,
):
    """
    Convert explicit VoiceDesign placement plus local installation facts into
    the exact external-service command Companion AI would need to launch.

    Deployment authority comes from durable provider configuration. Local
    installation paths come from a separate machine-local source.

    No implicit device choice is permitted:
    - cpu emits ``--device cpu``;
    - accelerator emits the stable ``--resource-id nvidia:GPU-...``;
    - legacy/unset execution targets cannot produce a launch plan.
    """

    if not isinstance(
        voice_design_config,
        dict,
    ):
        raise TypeError(
            "voice_design_config must be an object"
        )

    if not isinstance(
        installation,
        QwenVoiceDesignLocalInstallation,
    ):
        raise TypeError(
            "installation must be a "
            "QwenVoiceDesignLocalInstallation"
        )

    if (
        voice_design_config.get(
            "deployment"
        )
        != "local"
    ):
        raise ValueError(
            "Qwen VoiceDesign launch planning "
            "requires local deployment"
        )

    execution_target = (
        voice_design_config.get(
            "execution_target"
        )
    )

    if execution_target not in {
        "cpu",
        "accelerator",
    }:
        raise ValueError(
            "local Qwen VoiceDesign launch "
            "requires an explicit execution_target"
        )

    model = _required_text(
        voice_design_config.get(
            "model"
        ),
        field_name=(
            "voice_design.model"
        ),
    )

    attention = (
        voice_design_config.get(
            "attention"
        )
    )

    if attention is not None:
        attention = _required_text(
            attention,
            field_name=(
                "voice_design.attention"
            ),
        )

    (
        host,
        port,
        health_url,
    ) = _local_service_endpoint(
        voice_design_config.get(
            "endpoint_url"
        )
    )

    try:
        working_directory = (
            Path(project_root)
            .expanduser()
            .resolve()
        )
    except (
        TypeError,
        ValueError,
    ) as exc:
        raise TypeError(
            "project_root must be a path"
        ) from exc

    if not working_directory.is_dir():
        raise FileNotFoundError(
            "project_root not found: "
            f"{working_directory}"
        )

    command = [
        str(
            installation
            .python_executable
        ),
        "-m",
        (
            "services."
            "qwen_voice_design_service"
        ),
        "--model-id",
        model,
        "--model-path",
        str(
            installation.model_path
        ),
    ]

    if attention is not None:
        command.extend(
            [
                "--attention",
                attention,
            ]
        )

    command.extend(
        [
            "--host",
            host,
            "--port",
            str(port),
        ]
    )

    resource_id = (
        voice_design_config.get(
            "resource_id"
        )
    )

    if execution_target == "cpu":
        if resource_id is not None:
            raise ValueError(
                "CPU Qwen VoiceDesign launch "
                "cannot declare resource_id"
            )

        command.extend(
            [
                "--device",
                "cpu",
            ]
        )

    else:
        resource_id = _required_text(
            resource_id,
            field_name=(
                "voice_design.resource_id"
            ),
        )

        if (
            not resource_id.startswith(
                "nvidia:GPU-"
            )
            or resource_id
            == "nvidia:GPU-"
        ):
            raise ValueError(
                "accelerator Qwen VoiceDesign "
                "requires a stable NVIDIA "
                "resource identity"
            )

        command.extend(
            [
                "--resource-id",
                resource_id,
            ]
        )

    return QwenVoiceDesignLaunchPlan(
        command=tuple(
            command
        ),
        working_directory=(
            working_directory
        ),
        health_url=health_url,
    )
