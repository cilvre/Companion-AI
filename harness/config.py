from dataclasses import dataclass
from pathlib import Path
import os


@dataclass(frozen=True)
class HarnessConfig:
    root: Path
    opencode_command: str = "opencode"
    opencode_model: str = "lmstudio/google/gemma-4-31b-qat"
    test_command: str = "PYTHONPATH=. pytest tests/"
    max_repair_iterations: int = 2
    stage_timeout_seconds: int = 7200
    stall_timeout_seconds: int = 300
    status_refresh_seconds: float = 2.0
    allow_harness_changes: bool = False

    @classmethod
    def from_environment(
        cls,
        root: Path | None = None,
        allow_harness_changes: bool = False,
    ):
        root = Path(root or os.getcwd()).resolve()
        return cls(
            root=root,
            opencode_command=os.environ.get(
                "AVA_OPENCODE_COMMAND", "opencode"
            ),
            opencode_model=os.environ.get(
                "AVA_OPENCODE_MODEL",
                "lmstudio/google/gemma-4-31b-qat",
            ),
            test_command=os.environ.get("AVA_TEST_COMMAND", "PYTHONPATH=. pytest tests/"),
            max_repair_iterations=int(os.environ.get("AVA_MAX_REPAIR_ITERATIONS", "2")),
            stage_timeout_seconds=int(os.environ.get("AVA_STAGE_TIMEOUT", "7200")),
            stall_timeout_seconds=int(os.environ.get("AVA_STALL_TIMEOUT", "300")),
            status_refresh_seconds=float(os.environ.get("AVA_STATUS_REFRESH", "2")),
            allow_harness_changes=allow_harness_changes,
        )

    @property
    def orchestrator_dir(self) -> Path:
        return self.root / ".orchestrator"

    @property
    def history_dir(self) -> Path:
        return self.orchestrator_dir / "history"

    @property
    def logs_dir(self) -> Path:
        return self.orchestrator_dir / "logs"

    @property
    def task_path(self) -> Path:
        return self.orchestrator_dir / "task.md"

    @property
    def plan_path(self) -> Path:
        return self.orchestrator_dir / "plan.md"

    @property
    def implementation_path(self) -> Path:
        return self.orchestrator_dir / "implementation.md"

    @property
    def review_path(self) -> Path:
        return self.orchestrator_dir / "review.md"

    @property
    def status_path(self) -> Path:
        return self.orchestrator_dir / "status.json"
