from dataclasses import dataclass
from pathlib import Path
import os


def _env(
    name: str,
    legacy_name: str,
    default: str | None = None,
) -> str | None:
    """Read a Companion AI setting with Ava-era compatibility."""
    return os.environ.get(
        name,
        os.environ.get(legacy_name, default),
    )


@dataclass(frozen=True)
class HarnessConfig:
    root: Path
    opencode_command: str = "opencode"
    opencode_model: str = "lmstudio/google/gemma-4-31b-qat"
    orchestrator_model: str | None = None
    coder_model: str | None = None
    reviewer_model: str | None = None
    repair_coder_model: str | None = None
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
            opencode_command=_env(
                "COMPANION_OPENCODE_COMMAND",
                "AVA_OPENCODE_COMMAND",
                "opencode",
            ),
            opencode_model=_env(
                "COMPANION_OPENCODE_MODEL",
                "AVA_OPENCODE_MODEL",
                "lmstudio/google/gemma-4-31b-qat",
            ),
            orchestrator_model=_env(
                "COMPANION_ORCHESTRATOR_MODEL",
                "AVA_ORCHESTRATOR_MODEL",
            ),
            coder_model=_env(
                "COMPANION_CODER_MODEL",
                "AVA_CODER_MODEL",
            ),
            reviewer_model=_env(
                "COMPANION_REVIEWER_MODEL",
                "AVA_REVIEWER_MODEL",
            ),
            repair_coder_model=_env(
                "COMPANION_REPAIR_CODER_MODEL",
                "AVA_REPAIR_CODER_MODEL",
            ),
            test_command=_env(
                "COMPANION_TEST_COMMAND",
                "AVA_TEST_COMMAND",
                "PYTHONPATH=. pytest tests/",
            ),
            max_repair_iterations=int(
                _env(
                    "COMPANION_MAX_REPAIR_ITERATIONS",
                    "AVA_MAX_REPAIR_ITERATIONS",
                    "2",
                )
            ),
            stage_timeout_seconds=int(
                _env(
                    "COMPANION_STAGE_TIMEOUT",
                    "AVA_STAGE_TIMEOUT",
                    "7200",
                )
            ),
            stall_timeout_seconds=int(
                _env(
                    "COMPANION_STALL_TIMEOUT",
                    "AVA_STALL_TIMEOUT",
                    "300",
                )
            ),
            status_refresh_seconds=float(
                _env(
                    "COMPANION_STATUS_REFRESH",
                    "AVA_STATUS_REFRESH",
                    "2",
                )
            ),
            allow_harness_changes=allow_harness_changes,
        )

    def model_for_role(self, role: str) -> str:
        role_models = {
            "ORCHESTRATOR": self.orchestrator_model,
            "CODER": self.coder_model,
            "REVIEWER": self.reviewer_model,
            "REPAIR_CODER": self.repair_coder_model,
        }

        try:
            role_model = role_models[role]
        except KeyError as exc:
            raise ValueError(
                f"Unsupported harness role: {role}"
            ) from exc

        return role_model or self.opencode_model

    @property
    def orchestrator_dir(self) -> Path:
        return self.root / ".orchestrator"

    @property
    def history_dir(self) -> Path:
        resolved_root = self.root.resolve()
        return (
            resolved_root.parent
            / ".companion-harness-history"
            / "companion-ai"
        )

    @property
    def legacy_history_dirs(self) -> tuple[Path, ...]:
        resolved_root = self.root.resolve()

        candidates = (
            self.orchestrator_dir / "history",
            resolved_root.parent
            / ".ava-harness-history"
            / "ava-companion",
            resolved_root.parent
            / ".ava-harness-history"
            / resolved_root.name,
            resolved_root.parent
            / ".companion-harness-history"
            / "ava-companion",
        )

        # Preserve order while removing duplicates and the active destination.
        unique = []
        for candidate in candidates:
            if candidate == self.history_dir:
                continue
            if candidate not in unique:
                unique.append(candidate)

        return tuple(unique)

    @property
    def legacy_history_dir(self) -> Path:
        """Compatibility alias for the original in-repository history."""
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
