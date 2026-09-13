import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

import harness.cli as cli
from harness.config import HarnessConfig
from harness.runner import Harness


def validator(
    allow_harness_changes: bool = False,
) -> Harness:
    harness = Harness.__new__(Harness)
    harness.config = HarnessConfig(
        root=Path("."),
        allow_harness_changes=allow_harness_changes,
    )
    return harness


def test_coder_cannot_modify_harness_by_default():
    harness = validator()

    with pytest.raises(
        RuntimeError,
        match="CODER modified unauthorized paths",
    ):
        harness._validate_role_changes(
            "CODER",
            {
                "harness/runner.py",
                ".orchestrator/implementation.md",
            },
        )


def test_coder_can_modify_harness_in_maintenance_mode():
    harness = validator(True)

    harness._validate_role_changes(
        "CODER",
        {
            "harness/runner.py",
            ".orchestrator/implementation.md",
        },
    )


def test_repair_coder_can_modify_harness_in_maintenance_mode():
    harness = validator(True)

    harness._validate_role_changes(
        "REPAIR_CODER",
        {
            "harness/config.py",
            ".orchestrator/implementation.md",
        },
    )


@pytest.mark.parametrize(
    "protected",
    [
        ".orchestrator/task.md",
        ".orchestrator/plan.md",
        ".orchestrator/review.md",
    ],
)
def test_maintenance_mode_does_not_unlock_role_artifacts(
    protected: str,
):
    harness = validator(True)

    with pytest.raises(
        RuntimeError,
        match="modified unauthorized paths",
    ):
        harness._validate_role_changes(
            "CODER",
            {
                protected,
                ".orchestrator/implementation.md",
            },
        )


def test_maintenance_coder_still_requires_implementation_report():
    harness = validator(True)

    with pytest.raises(
        RuntimeError,
        match="did not update required artifact",
    ):
        harness._validate_role_changes(
            "CODER",
            {"harness/runner.py"},
        )


def test_maintenance_mode_does_not_expand_orchestrator_permissions():
    harness = validator(True)

    with pytest.raises(
        RuntimeError,
        match="ORCHESTRATOR modified unauthorized paths",
    ):
        harness._validate_role_changes(
            "ORCHESTRATOR",
            {
                ".orchestrator/plan.md",
                "harness/runner.py",
            },
        )


def test_maintenance_mode_does_not_expand_reviewer_permissions():
    harness = validator(True)

    with pytest.raises(
        RuntimeError,
        match="REVIEWER modified unauthorized paths",
    ):
        harness._validate_role_changes(
            "REVIEWER",
            {
                ".orchestrator/review.md",
                "harness/runner.py",
            },
        )


def test_compact_status_shows_maintenance_mode_when_enabled():
    state = {
        "stage": "CODER",
        "stage_state": "running",
        "repair_iterations": 0,
        "result": "RUNNING",
        "allow_harness_changes": True,
        "stages": {},
        "last_output": "Hello",
    }
    status = cli._compact_status(state)
    assert "RESULT=RUNNING | MAINT=ON" in status


def test_compact_status_hides_maintenance_mode_when_disabled():
    state = {
        "stage": "CODER",
        "stage_state": "running",
        "repair_iterations": 0,
        "result": "RUNNING",
        "allow_harness_changes": False,
        "stages": {},
        "last_output": "Hello",
    }
    status = cli._compact_status(state)
    assert "MAINT=ON" not in status


def test_compact_status_hides_maintenance_mode_when_missing():
    state = {
        "stage": "CODER",
        "stage_state": "running",
        "repair_iterations": 0,
        "result": "RUNNING",
        "stages": {},
        "last_output": "Hello",
    }
    status = cli._compact_status(state)
    assert "MAINT=ON" not in status


def test_status_records_maintenance_mode(
    tmp_path: Path,
    monkeypatch,
):
    monkeypatch.setattr(
        "harness.runner.status",
        lambda root: "",
    )
    monkeypatch.setattr(
        "harness.runner.baseline",
        lambda root: "abc123",
    )

    config = HarnessConfig(
        root=tmp_path,
        allow_harness_changes=True,
    )

    harness = Harness(config)

    assert harness.state["allow_harness_changes"] is True


def test_cli_flag_flows_into_config(monkeypatch):
    seen = {}

    class FakeConfigFactory:
        @classmethod
        def from_environment(
            cls,
            root=None,
            allow_harness_changes=False,
        ):
            seen["allow_harness_changes"] = (
                allow_harness_changes
            )

            return SimpleNamespace(
                root=Path("."),
                task_path=Path(".orchestrator/task.md"),
                max_repair_iterations=2,
                stage_timeout_seconds=7200,
                stall_timeout_seconds=300,
            )

    class FakeHarness:
        def __init__(self, config):
            self.config = config

        def run(self):
            return 0

    monkeypatch.setattr(
        cli,
        "HarnessConfig",
        FakeConfigFactory,
    )
    monkeypatch.setattr(
        cli,
        "Harness",
        FakeHarness,
    )
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "harness.cli",
            "--allow-harness-changes",
        ],
    )

    assert cli.main() == 0
    assert seen["allow_harness_changes"] is True
