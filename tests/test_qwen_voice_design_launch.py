from pathlib import Path

import pytest

from app.qwen_voice_design_launch import (
    QwenVoiceDesignLocalInstallation,
    build_qwen_voice_design_launch_plan,
)


MODEL_ID = (
    "Qwen/"
    "Qwen3-TTS-12Hz-1.7B-VoiceDesign"
)


def installation(
    tmp_path,
):
    python = (
        tmp_path
        / "qwen-env"
        / "bin"
        / "python"
    )

    python.parent.mkdir(
        parents=True
    )

    python.write_text(
        "",
        encoding="utf-8",
    )

    model_path = (
        tmp_path
        / "models"
        / "voice-design"
    )

    model_path.mkdir(
        parents=True
    )

    return (
        QwenVoiceDesignLocalInstallation(
            python_executable=python,
            model_path=model_path,
        )
    )


def config(
    *,
    execution_target,
    resource_id=None,
    endpoint_url=(
        "http://127.0.0.1:9001/"
        "api/voice-design"
    ),
):
    return {
        "deployment": "local",
        "execution_target": (
            execution_target
        ),
        "resource_id": resource_id,
        "endpoint_url": endpoint_url,
        "model": MODEL_ID,
        "attention": "sdpa",
        "generation": {},
    }


def test_cpu_launch_plan_uses_explicit_cpu(
    tmp_path,
):
    value = (
        build_qwen_voice_design_launch_plan(
            config(
                execution_target="cpu"
            ),
            installation(
                tmp_path
            ),
            project_root=tmp_path,
        )
    )

    assert value.command == (
        str(
            (
                tmp_path
                / "qwen-env"
                / "bin"
                / "python"
            ).resolve()
        ),
        "-m",
        (
            "services."
            "qwen_voice_design_service"
        ),
        "--model-id",
        MODEL_ID,
        "--model-path",
        str(
            (
                tmp_path
                / "models"
                / "voice-design"
            ).resolve()
        ),
        "--attention",
        "sdpa",
        "--host",
        "127.0.0.1",
        "--port",
        "9001",
        "--device",
        "cpu",
    )

    assert value.working_directory == (
        tmp_path.resolve()
    )

    assert value.health_url == (
        "http://127.0.0.1:9001/health"
    )


def test_accelerator_launch_uses_stable_resource_identity(
    tmp_path,
):
    value = (
        build_qwen_voice_design_launch_plan(
            config(
                execution_target=(
                    "accelerator"
                ),
                resource_id=(
                    "nvidia:GPU-selected"
                ),
            ),
            installation(
                tmp_path
            ),
            project_root=tmp_path,
        )
    )

    assert value.command[-2:] == (
        "--resource-id",
        "nvidia:GPU-selected",
    )

    assert "cuda:0" not in value.command
    assert "--device" not in value.command


def test_launch_plan_keeps_model_identity_separate_from_model_path(
    tmp_path,
):
    local_installation = (
        installation(
            tmp_path
        )
    )

    value = (
        build_qwen_voice_design_launch_plan(
            config(
                execution_target="cpu"
            ),
            local_installation,
            project_root=tmp_path,
        )
    )

    model_id_index = (
        value.command.index(
            "--model-id"
        )
    )

    model_path_index = (
        value.command.index(
            "--model-path"
        )
    )

    assert (
        value.command[
            model_id_index + 1
        ]
        == MODEL_ID
    )

    assert (
        value.command[
            model_path_index + 1
        ]
        == str(
            local_installation
            .model_path
        )
    )

    assert (
        value.command[
            model_id_index + 1
        ]
        != value.command[
            model_path_index + 1
        ]
    )


def test_launch_plan_honors_explicit_endpoint_port(
    tmp_path,
):
    value = (
        build_qwen_voice_design_launch_plan(
            config(
                execution_target="cpu",
                endpoint_url=(
                    "http://localhost:9123/"
                    "api/voice-design"
                ),
            ),
            installation(
                tmp_path
            ),
            project_root=tmp_path,
        )
    )

    host_index = (
        value.command.index(
            "--host"
        )
    )

    port_index = (
        value.command.index(
            "--port"
        )
    )

    assert (
        value.command[
            host_index + 1
        ]
        == "localhost"
    )

    assert (
        value.command[
            port_index + 1
        ]
        == "9123"
    )

    assert value.health_url == (
        "http://localhost:9123/health"
    )


def test_remote_deployment_does_not_produce_local_launch_plan(
    tmp_path,
):
    value = config(
        execution_target="cpu"
    )

    value[
        "deployment"
    ] = "remote"

    with pytest.raises(
        ValueError,
        match="requires local deployment",
    ):
        build_qwen_voice_design_launch_plan(
            value,
            installation(
                tmp_path
            ),
            project_root=tmp_path,
        )


def test_legacy_local_target_does_not_guess_device(
    tmp_path,
):
    with pytest.raises(
        ValueError,
        match="explicit execution_target",
    ):
        build_qwen_voice_design_launch_plan(
            config(
                execution_target=None
            ),
            installation(
                tmp_path
            ),
            project_root=tmp_path,
        )


def test_cpu_launch_rejects_accelerator_identity(
    tmp_path,
):
    with pytest.raises(
        ValueError,
        match=(
            "CPU Qwen VoiceDesign launch "
            "cannot declare resource_id"
        ),
    ):
        build_qwen_voice_design_launch_plan(
            config(
                execution_target="cpu",
                resource_id=(
                    "nvidia:GPU-example"
                ),
            ),
            installation(
                tmp_path
            ),
            project_root=tmp_path,
        )


@pytest.mark.parametrize(
    "resource_id",
    (
        "",
        "GPU-example",
        "nvidia:",
        "amd:GPU-example",
    ),
)
def test_accelerator_launch_requires_stable_nvidia_identity(
    tmp_path,
    resource_id,
):
    with pytest.raises(
        (
            TypeError,
            ValueError,
        ),
        match=(
            "resource_id|stable NVIDIA"
        ),
    ):
        build_qwen_voice_design_launch_plan(
            config(
                execution_target=(
                    "accelerator"
                ),
                resource_id=resource_id,
            ),
            installation(
                tmp_path
            ),
            project_root=tmp_path,
        )


@pytest.mark.parametrize(
    "endpoint_url",
    (
        (
            "https://127.0.0.1:9001/"
            "api/voice-design"
        ),
        "http://127.0.0.1:9001/wrong",
        (
            "http://user:secret@127.0.0.1:9001/"
            "api/voice-design"
        ),
        (
            "http://127.0.0.1:9001/"
            "api/voice-design?mode=test"
        ),
    ),
)
def test_local_launch_rejects_endpoint_shapes_service_cannot_own(
    tmp_path,
    endpoint_url,
):
    with pytest.raises(
        ValueError,
    ):
        build_qwen_voice_design_launch_plan(
            config(
                execution_target="cpu",
                endpoint_url=(
                    endpoint_url
                ),
            ),
            installation(
                tmp_path
            ),
            project_root=tmp_path,
        )


def test_installation_requires_existing_python_executable(
    tmp_path,
):
    model_path = (
        tmp_path
        / "model"
    )

    model_path.mkdir()

    with pytest.raises(
        FileNotFoundError,
        match="python_executable",
    ):
        QwenVoiceDesignLocalInstallation(
            python_executable=(
                tmp_path
                / "missing-python"
            ),
            model_path=model_path,
        )


def test_installation_requires_existing_model_directory(
    tmp_path,
):
    python = (
        tmp_path
        / "python"
    )

    python.write_text(
        "",
        encoding="utf-8",
    )

    with pytest.raises(
        FileNotFoundError,
        match="model_path",
    ):
        QwenVoiceDesignLocalInstallation(
            python_executable=python,
            model_path=(
                tmp_path
                / "missing-model"
            ),
        )
