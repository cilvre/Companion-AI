from dataclasses import dataclass
from pathlib import Path
import os


@dataclass(frozen=True)
class HarnessConfig:
    root: Path
    continue_command: str = "cn"
    test_command: str = "PYTHONPATH=. pytest tests/"
    max_repair_iterations: int = 2
    stage_timeout_seconds: int = 3600
    stall_timeout_seconds: int = 300
    status_refresh_seconds: float = 2.0

    @classmethod
    def from_environment(cls, root: Path | None = None):
        root = Path(root or os.getcwd()).resolve()
        return cls(
            root=root,
            continue_command=os.environ.get("AVA_CONTINUE_COMMAND", "cn"),
            test_command=os.environ.get("AVA_TEST_COMMAND", "PYTHONPATH=. pytest tests/"),
            max_repair_iterations=int(os.environ.get("AVA_MAX_REPAIR_ITERATIONS", "2")),
            stage_timeout_seconds=int(os.environ.get("AVA_STAGE_TIMEOUT", "3600")),
            stall_timeout_seconds=int(os.environ.get("AVA_STALL_TIMEOUT", "300")),
            status_refresh_seconds=float(os.environ.get("AVA_STATUS_REFRESH", "2")),
        )

    @property
    def orchestrator_dir(self) -> Path:
        return self.root / ".orchestrator"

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
