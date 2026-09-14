from pathlib import Path

import pytest

from harness.config import HarnessConfig


GEMMA = "lmstudio/google/gemma-4-31b-qat"
QWEN = "lmstudio/qwen/qwen3-coder-30b"

MODEL_ENV_VARS = (
    "COMPANION_OPENCODE_MODEL",
    "COMPANION_ORCHESTRATOR_MODEL",
    "COMPANION_CODER_MODEL",
    "COMPANION_REVIEWER_MODEL",
    "COMPANION_REPAIR_CODER_MODEL",
    "AVA_OPENCODE_MODEL",
    "AVA_ORCHESTRATOR_MODEL",
    "AVA_CODER_MODEL",
    "AVA_REVIEWER_MODEL",
    "AVA_REPAIR_CODER_MODEL",
)


def clear_model_environment(monkeypatch):
    for variable in MODEL_ENV_VARS:
        monkeypatch.delenv(variable, raising=False)


def test_all_roles_fall_back_to_global_model(tmp_path):
    config = HarnessConfig(
        root=tmp_path,
        opencode_model=GEMMA,
    )

    assert config.model_for_role("ORCHESTRATOR") == GEMMA
    assert config.model_for_role("CODER") == GEMMA
    assert config.model_for_role("REVIEWER") == GEMMA
    assert config.model_for_role("REPAIR_CODER") == GEMMA


def test_role_specific_models_override_global_model(tmp_path):
    config = HarnessConfig(
        root=tmp_path,
        opencode_model=GEMMA,
        orchestrator_model=GEMMA,
        coder_model=QWEN,
        reviewer_model=GEMMA,
        repair_coder_model=QWEN,
    )

    assert config.model_for_role("ORCHESTRATOR") == GEMMA
    assert config.model_for_role("CODER") == QWEN
    assert config.model_for_role("REVIEWER") == GEMMA
    assert config.model_for_role("REPAIR_CODER") == QWEN


def test_companion_environment_role_models_override_global(
    tmp_path,
    monkeypatch,
):
    clear_model_environment(monkeypatch)

    monkeypatch.setenv(
        "COMPANION_OPENCODE_MODEL",
        GEMMA,
    )
    monkeypatch.setenv(
        "COMPANION_CODER_MODEL",
        QWEN,
    )
    monkeypatch.setenv(
        "COMPANION_REPAIR_CODER_MODEL",
        QWEN,
    )

    config = HarnessConfig.from_environment(
        root=tmp_path,
    )

    assert config.opencode_model == GEMMA
    assert config.orchestrator_model is None
    assert config.coder_model == QWEN
    assert config.reviewer_model is None
    assert config.repair_coder_model == QWEN

    assert config.model_for_role("ORCHESTRATOR") == GEMMA
    assert config.model_for_role("CODER") == QWEN
    assert config.model_for_role("REVIEWER") == GEMMA
    assert config.model_for_role("REPAIR_CODER") == QWEN


def test_ava_environment_role_models_remain_compatible(
    tmp_path,
    monkeypatch,
):
    clear_model_environment(monkeypatch)

    monkeypatch.setenv(
        "AVA_OPENCODE_MODEL",
        GEMMA,
    )
    monkeypatch.setenv(
        "AVA_CODER_MODEL",
        QWEN,
    )
    monkeypatch.setenv(
        "AVA_REPAIR_CODER_MODEL",
        QWEN,
    )

    config = HarnessConfig.from_environment(
        root=tmp_path,
    )

    assert config.opencode_model == GEMMA
    assert config.coder_model == QWEN
    assert config.repair_coder_model == QWEN


def test_companion_environment_takes_precedence_over_ava_alias(
    tmp_path,
    monkeypatch,
):
    clear_model_environment(monkeypatch)

    monkeypatch.setenv(
        "AVA_OPENCODE_MODEL",
        QWEN,
    )
    monkeypatch.setenv(
        "COMPANION_OPENCODE_MODEL",
        GEMMA,
    )

    monkeypatch.setenv(
        "AVA_CODER_MODEL",
        GEMMA,
    )
    monkeypatch.setenv(
        "COMPANION_CODER_MODEL",
        QWEN,
    )

    config = HarnessConfig.from_environment(
        root=tmp_path,
    )

    assert config.opencode_model == GEMMA
    assert config.coder_model == QWEN


def test_unknown_role_is_rejected(tmp_path):
    config = HarnessConfig(
        root=tmp_path,
    )

    with pytest.raises(
        ValueError,
        match="Unsupported harness role",
    ):
        config.model_for_role("UNKNOWN")
