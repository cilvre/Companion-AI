from datetime import datetime, timezone
import json
import shutil
from pathlib import Path


from .agents import (
    CODER_PROMPT,
    ORCHESTRATOR_PROMPT,
    build_repair_prompt,
    REVIEWER_PROMPT,
    run_agent,
)
from .artifacts import (
    assert_unchanged,
    changed_worktree_paths,
    require_nonempty,
    snapshot,
    worktree_snapshot,
)
from .config import HarnessConfig
from .git import baseline, status, tracked_dirty_paths
from .tests import run_tests
from harness.backends.opencode import (
    OpenCodePolicyViolation,
    OpenCodeToolLoop,
    run_opencode_agent,
)


ARTIFACT_HISTORY_LIMIT = 10


def reviewer_pass_fallback_text(
    final_text: str,
) -> str | None:
    """Return a canonical PASS review suitable for artifact fallback."""
    lines = [
        line.strip()
        for line in final_text.splitlines()
        if line.strip()
    ]

    if len(lines) < 2:
        return None

    verdict_lines = [
        line
        for line in lines
        if line.startswith("VERDICT:")
    ]

    if verdict_lines != ["VERDICT: PASS"]:
        return None

    if lines[-1] != "VERDICT: PASS":
        return None

    return final_text.rstrip() + "\n"


class Harness:
    def __init__(self, config: HarnessConfig):
        self.config = config
        self.config.orchestrator_dir.mkdir(parents=True, exist_ok=True)
        self.config.logs_dir.mkdir(parents=True, exist_ok=True)

        self.initial_status = status(config.root)

        if (config.root / ".git").exists():
            dirty_paths = tracked_dirty_paths(config.root)

            allowed_dirty_paths = {
                config.plan_path.relative_to(config.root).as_posix(),
                config.implementation_path.relative_to(config.root).as_posix(),
                config.review_path.relative_to(config.root).as_posix(),
            }

            disallowed_dirty_paths = sorted(
                dirty_paths - allowed_dirty_paths
            )

            if disallowed_dirty_paths:
                raise RuntimeError(
                    "H0 requires tracked source, task, test, and config "
                    "files to be clean before starting; disallowed dirty "
                    "paths: "
                    + ", ".join(disallowed_dirty_paths)
                )

        now = self._now()

        self.state = {
            "baseline": baseline(config.root),
            "allow_harness_changes": config.allow_harness_changes,
            "started_at": now,
            "updated_at": now,
            "stage": "INIT",
            "stage_state": "waiting",
            "stage_started_at": None,
            "stages": {
                "ORCHESTRATOR": {
                    "state": "waiting",
                    "started_at": None,
                    "completed_at": None,
                },
                "CODER": {
                    "state": "waiting",
                    "started_at": None,
                    "completed_at": None,
                },
                "TESTS": {
                    "state": "waiting",
                    "started_at": None,
                    "completed_at": None,
                },
                "REVIEWER": {
                    "state": "waiting",
                    "started_at": None,
                    "completed_at": None,
                },
                "REPAIR_CODER": {
                    "state": "waiting",
                    "started_at": None,
                    "completed_at": None,
                },
            },
            "last_activity_at": now,
            "last_output": "",
            "repair_iterations": 0,
            "test_runs": [],
            "review_verdict": None,
            "result": None,
        }

        self.write_status()

    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).isoformat()

    def write_status(self) -> None:
        self.state["updated_at"] = self._now()
        self.config.status_path.write_text(
            json.dumps(self.state, indent=2) + "\n",
            encoding="utf-8",
        )

    def _heartbeat(self, line: str) -> None:
        self.state["last_activity_at"] = self._now()
        self.state["last_output"] = line[-1000:]
        self.write_status()

    def _migrate_legacy_history(self) -> None:
        """Move legacy artifact history into the stable external location."""
        legacy_dirs = self.config.legacy_history_dirs

        existing_dirs = [
            path
            for path in legacy_dirs
            if path.exists()
        ]

        if not existing_dirs:
            return

        self.config.history_dir.mkdir(
            parents=True,
            exist_ok=True,
        )

        for legacy_dir in existing_dirs:
            if not legacy_dir.is_dir():
                raise RuntimeError(
                    "Legacy artifact history path is not a directory: "
                    f"{legacy_dir}"
                )

            for source in sorted(legacy_dir.iterdir()):
                if not source.is_file():
                    raise RuntimeError(
                        "Unexpected non-file in legacy artifact history: "
                        f"{source}"
                    )

                destination = (
                    self.config.history_dir
                    / source.name
                )

                if destination.exists():
                    try:
                        if (
                            destination.read_bytes()
                            != source.read_bytes()
                        ):
                            raise RuntimeError(
                                "Artifact history migration collision for "
                                f"{source.name}"
                            )
                    except OSError as exc:
                        raise RuntimeError(
                            "Failed to verify artifact history migration "
                            f"for {source}: {exc}"
                        ) from exc

                    # Identical destination already exists.
                    source.unlink()
                    continue

                try:
                    shutil.move(
                        str(source),
                        str(destination),
                    )
                except OSError as exc:
                    raise RuntimeError(
                        "Failed to migrate artifact history "
                        f"{source} to {destination}: {exc}"
                    ) from exc

            try:
                legacy_dir.rmdir()
            except OSError as exc:
                raise RuntimeError(
                    "Failed to remove migrated artifact history "
                    f"directory {legacy_dir}: {exc}"
                ) from exc

    def _backup_artifact(self, role: str, timestamp: str) -> None:
        role_to_artifact = {
            "ORCHESTRATOR": self.config.plan_path,
            "CODER": self.config.implementation_path,
            "REPAIR_CODER": self.config.implementation_path,
            "REVIEWER": self.config.review_path,
        }

        artifact_path = role_to_artifact.get(role)
        if artifact_path is None or not artifact_path.exists():
            return

        self.config.history_dir.mkdir(parents=True, exist_ok=True)

        # Use ISO timestamp for deterministic, collision-resistant naming.
        # We replace ':' with '-' to ensure it's a valid filename across OSes.
        sanitized_ts = timestamp.replace(":", "-")
        backup_path = self.config.history_dir / f"{sanitized_ts}_{artifact_path.name}"

        try:
            shutil.copy2(artifact_path, backup_path)
        except OSError as exc:
            raise RuntimeError(f"Failed to backup {artifact_path} to {backup_path}: {exc}") from exc

        # Rolling retention: Keep ARTIFACT_HISTORY_LIMIT most recent backups for this specific artifact.
        # We identify backups for this artifact by the suffix.
        all_backups = sorted(
            self.config.history_dir.glob(f"*_{artifact_path.name}"),
            reverse=True,
        )

        for old_backup in all_backups[ARTIFACT_HISTORY_LIMIT:]:
            try:
                old_backup.unlink()
            except OSError as exc:
                raise RuntimeError(
                    f"Failed to prune old backup {old_backup}: {exc}"
                ) from exc

    def _rotate_previous_role_artifacts(
        self,
        timestamp: str,
    ) -> None:
        """Back up and clear stale role artifacts before a new run.

        All existing artifacts are backed up and verified before any live
        artifact is removed. task.md is intentionally not rotated because it
        is the authoritative input for the new run.
        """
        self._migrate_legacy_history()

        artifacts = (
            ("ORCHESTRATOR", self.config.plan_path),
            ("CODER", self.config.implementation_path),
            ("REVIEWER", self.config.review_path),
        )

        existing = [
            (role, artifact_path)
            for role, artifact_path in artifacts
            if artifact_path.exists()
        ]

        if not existing:
            return

        sanitized_ts = timestamp.replace(":", "-")
        verified_backups = []

        # Back up and verify every artifact before deleting any live copy.
        for role, artifact_path in existing:
            self._backup_artifact(role, timestamp)

            backup_path = (
                self.config.history_dir
                / f"{sanitized_ts}_{artifact_path.name}"
            )

            try:
                if not backup_path.is_file():
                    raise RuntimeError(
                        "Artifact backup was not created: "
                        f"{backup_path}"
                    )

                if (
                    backup_path.read_bytes()
                    != artifact_path.read_bytes()
                ):
                    raise RuntimeError(
                        "Artifact backup verification failed for "
                        f"{artifact_path}"
                    )
            except OSError as exc:
                raise RuntimeError(
                    "Failed to verify artifact backup for "
                    f"{artifact_path}: {exc}"
                ) from exc

            verified_backups.append(
                (artifact_path, backup_path)
            )

        # At this point every existing live artifact has a verified backup.
        # Remove the stale live copies so agents cannot consume artifacts
        # left by a previous run.
        removed = []

        try:
            for artifact_path, backup_path in verified_backups:
                artifact_path.unlink()
                removed.append(
                    (artifact_path, backup_path)
                )
        except OSError as exc:
            # Best-effort rollback of any live artifacts already removed.
            # Verified history copies remain authoritative even if rollback
            # itself encounters an error.
            for artifact_path, backup_path in removed:
                try:
                    shutil.copy2(
                        backup_path,
                        artifact_path,
                    )
                except OSError:
                    pass

            raise RuntimeError(
                "Failed to clear stale role artifact "
                f"{artifact_path}: {exc}"
            ) from exc

    def _mark_stage_failed(self, stage: str) -> None:

        if stage in self.state["stages"]:
            self.state["stages"][stage]["state"] = "failed"
            self.state["stages"][stage]["completed_at"] = self._now()

    def _build_coder_prompt(self) -> str:
        task = self.config.task_path.read_text(
            encoding="utf-8"
        )
        plan = self.config.plan_path.read_text(
            encoding="utf-8"
        )

        return (
            CODER_PROMPT
            + "\n\n"
            + "AUTHORITATIVE TASK — DO NOT REREAD FROM DISK\n"
            + "<task>\n"
            + task
            + "\n</task>\n\n"
            + "APPROVED PLAN — DO NOT REREAD FROM DISK\n"
            + "<approved_plan>\n"
            + plan
            + "\n</approved_plan>\n"
        )

    def _build_repair_prompt(self) -> str:
        task = self.config.task_path.read_text(
            encoding="utf-8"
        )
        plan = self.config.plan_path.read_text(
            encoding="utf-8"
        )
        implementation = (
            self.config.implementation_path.read_text(
                encoding="utf-8"
            )
        )
        review = self.config.review_path.read_text(
            encoding="utf-8"
        )

        return build_repair_prompt(
            task=task,
            plan=plan,
            implementation=implementation,
            review=review,
        )

    def run_role(
        self,
        role: str,
        prompt: str,
        protected: list[Path],
    ) -> None:
        started = self._now()

        if role == "ORCHESTRATOR":
            self._rotate_previous_role_artifacts(started)
        else:
            self._backup_artifact(role, started)

        self.state["stage"] = role

        self.state["stage_state"] = "running"
        self.state["stage_started_at"] = started
        self.state["stages"][role]["state"] = "running"
        self.state["stages"][role]["started_at"] = started
        self.state["stages"][role]["completed_at"] = None
        self.state["last_activity_at"] = started
        self.state["last_output"] = ""

        self.write_status()

        before = snapshot(protected)
        before_worktree = worktree_snapshot(self.config.root)

        try:
            result = run_opencode_agent(
                root=self.config.root,
                command=self.config.opencode_command,
                model=self.config.model_for_role(role),
                role=role,
                prompt=prompt,
                log_path=(
                    self.config.logs_dir
                    / f"{role.lower()}.log"
                ),
                heartbeat=self._heartbeat,
                stage_timeout_seconds=(
                    self.config.stage_timeout_seconds
                ),
                stall_timeout_seconds=(
                    self.config.stall_timeout_seconds
                ),
            )

        except OpenCodeToolLoop as exc:
            message = f"{role} stalled in OpenCode tool loop: {exc}"

            self.state["stage_state"] = "stalled"
            self.state["stages"][role]["state"] = "stalled"
            self.state["stages"][role][
                "completed_at"
            ] = self._now()
            self.state["last_output"] = message
            self.write_status()

            raise RuntimeError(message) from exc

        except OpenCodePolicyViolation as exc:
            message = f"{role} aborted: {exc}"

            self.state["stage_state"] = "failed"
            self.state["stages"][role]["state"] = (
                "failed"
            )
            self.state["stages"][role][
                "completed_at"
            ] = self._now()
            self.state["last_output"] = message
            self.write_status()

            raise RuntimeError(message) from exc

        after_worktree = worktree_snapshot(self.config.root)
        changed_paths = changed_worktree_paths(
            before_worktree,
            after_worktree,
        )

        review_relative = (
            self.config.review_path
            .relative_to(self.config.root)
            .as_posix()
        )

        if (
            role == "REVIEWER"
            and review_relative not in changed_paths
            and not result.timed_out
            and not result.stalled
            and result.returncode == 0
        ):
            fallback_review = reviewer_pass_fallback_text(
                result.final_text
            )

            if fallback_review is not None:
                self.config.review_path.write_text(
                    fallback_review,
                    encoding="utf-8",
                )

                message = (
                    "[harness] reviewer PASS fallback: "
                    "promoted final text to "
                    ".orchestrator/review.md"
                )

                log_path = (
                    self.config.logs_dir
                    / f"{role.lower()}.log"
                )
                with log_path.open(
                    "a",
                    encoding="utf-8",
                ) as handle:
                    handle.write(message + "\n")

                self._heartbeat(message)

                after_worktree = worktree_snapshot(
                    self.config.root
                )
                changed_paths = changed_worktree_paths(
                    before_worktree,
                    after_worktree,
                )

        if result.timed_out:
            self.state["stage_state"] = "timed_out"
            self.state["stages"][role]["state"] = "timed_out"
            self.state["stages"][role]["completed_at"] = self._now()
            self.state["last_output"] = (
                f"{role} exceeded stage timeout of "
                f"{self.config.stage_timeout_seconds}s"
            )
            self.write_status()

            raise RuntimeError(
                f"{role} exceeded stage timeout"
            )

        if result.stalled:
            self.state["stage_state"] = "stalled"
            self.state["stages"][role]["state"] = "stalled"
            self.state["stages"][role]["completed_at"] = self._now()
            self.write_status()

            raise RuntimeError(
                f"{role} stalled"
            )

        if result.returncode != 0:
            self.state["stage_state"] = "failed"
            self.state["stages"][role]["state"] = "failed"
            self.state["stages"][role]["completed_at"] = self._now()
            self.state["last_output"] = (
                f"{role} exited with status {result.returncode}"
            )
            self.write_status()

            raise RuntimeError(
                f"{role} exited with status {result.returncode}"
            )

        assert_unchanged(before)

        self._validate_role_changes(
            role,
            changed_paths,
        )

        completed = self._now()

        self.state["stage_state"] = "completed"
        self.state["stages"][role]["state"] = "completed"
        self.state["stages"][role]["completed_at"] = completed
        self.state["last_activity_at"] = completed

        self.write_status()

    def _validate_role_changes(
        self,
        role: str,
        changed: set[str],
    ) -> None:

        # These paths are owned by the harness itself, not by agents.
        # The harness writes status.json and creates/updates its runtime logs
        # while an agent is executing.
        harness_owned = {
            ".orchestrator/status.json",
        }

        def is_harness_owned(path: str) -> bool:
            normalized = path.rstrip("/")

            return (
                normalized in harness_owned
                or normalized == ".orchestrator/logs"
                or normalized.startswith(".orchestrator/logs/")
            )

        changed -= {
            path
            for path in changed
            if is_harness_owned(path)
        }

        allow_harness_changes = bool(
            getattr(
                getattr(self, "config", None),
                "allow_harness_changes",
                False,
            )
        )

        def is_harness_path(path: str) -> bool:
            normalized = path.rstrip("/")

            return (
                normalized == "harness"
                or normalized.startswith("harness/")
            )

        def is_control_plane_protected(path: str) -> bool:
            normalized = path.rstrip("/")

            return (
                normalized == ".orchestrator/task.md"
                or normalized == ".orchestrator/status.json"
                or normalized == ".orchestrator/logs"
                or normalized.startswith(".orchestrator/logs/")
            )

        def is_allowed(role: str, path: str) -> bool:
            normalized = path.rstrip("/")

            if role == "ORCHESTRATOR":
                return normalized == ".orchestrator/plan.md"

            if is_control_plane_protected(path):
                return False

            if normalized == ".orchestrator/plan.md":
                return False

            if (
                is_harness_path(path)
                and not allow_harness_changes
            ):
                return False

            if role in {"CODER", "REPAIR_CODER"}:
                return (
                    normalized == ".orchestrator/implementation.md"
                    or not normalized.startswith(".orchestrator/")
                )

            if role == "REVIEWER":
                return normalized == ".orchestrator/review.md"

            return False

        unauthorized = {
            path
            for path in changed
            if not is_allowed(role, path)
        }

        if unauthorized:
            raise RuntimeError(
                f"{role} modified unauthorized paths: "
                f"{', '.join(sorted(unauthorized))}"
            )

        required_artifact = {
            "ORCHESTRATOR": ".orchestrator/plan.md",
            "CODER": ".orchestrator/implementation.md",
            "REPAIR_CODER": ".orchestrator/implementation.md",
            "REVIEWER": ".orchestrator/review.md",
        }.get(role)

        if (
            required_artifact is not None
            and required_artifact not in changed
        ):
            raise RuntimeError(
                f"{role} did not update required artifact: "
                f"{required_artifact}"
            )

    def test_gate(self) -> bool:
        started = self._now()

        self.state["stage"] = "TESTS"
        self.state["stage_state"] = "running"
        self.state["stage_started_at"] = started
        self.state["stages"]["TESTS"]["state"] = "running"
        self.state["stages"]["TESTS"]["started_at"] = started
        self.state["stages"]["TESTS"]["completed_at"] = None
        self.state["last_activity_at"] = started
        self.state["last_output"] = "Running test suite..."

        self.write_status()

        result = run_tests(
            self.config.root,
            self.config.test_command,
        )

        self.state["test_runs"].append(
            {
                "at": self._now(),
                "returncode": result.returncode,
                "stdout_tail": result.stdout[-4000:],
                "stderr_tail": result.stderr[-4000:],
            }
        )

        completed = self._now()

        self.state["stage_state"] = (
            "completed"
            if result.passed
            else "failed"
        )

        self.state["stages"]["TESTS"]["state"] = (
            self.state["stage_state"]
        )

        self.state["stages"]["TESTS"]["completed_at"] = completed
        self.state["last_activity_at"] = completed
        self.state["last_output"] = (
            result.stdout or result.stderr
        ).strip()[-1000:]

        self.write_status()

        return result.passed

    def parse_verdict(self) -> str:
        require_nonempty(self.config.review_path)

        lines = [
            line.strip()
            for line in self.config.review_path.read_text(
                encoding="utf-8"
            ).splitlines()
        ]

        verdicts = [
            line
            for line in lines
            if line in {
                "VERDICT: PASS",
                "VERDICT: FAIL",
            }
        ]

        if not verdicts:
            raise RuntimeError(
                "Reviewer did not emit a machine-readable verdict"
            )

        return verdicts[-1].split(":", 1)[1].strip()

    def run(self) -> int:
        try:
            require_nonempty(self.config.task_path)

            self.run_role(
                "ORCHESTRATOR",
                ORCHESTRATOR_PROMPT,
                [self.config.task_path],
            )

            require_nonempty(self.config.plan_path)

            self.run_role(
                "CODER",
                self._build_coder_prompt(),
                [
                    self.config.task_path,
                    self.config.plan_path,
                ],
            )

            require_nonempty(
                self.config.implementation_path
            )

            if not self.test_gate():
                raise RuntimeError(
                    "Test gate failed before review"
                )

            reviewer_protected = [
                self.config.task_path,
                self.config.plan_path,
                self.config.implementation_path,
            ]

            repair_protected = [
                self.config.task_path,
                self.config.plan_path,
                self.config.review_path,
            ]

            while True:
                self.run_role(
                    "REVIEWER",
                    REVIEWER_PROMPT,
                    reviewer_protected,
                    )

                verdict = self.parse_verdict()

                self.state["review_verdict"] = verdict
                self.write_status()

                if verdict == "PASS":
                    self.state["result"] = "SUCCESS"
                    self.state["stage"] = "DONE"
                    self.state["stage_state"] = "completed"
                    self.write_status()
                    return 0

                if (
                    self.state["repair_iterations"]
                    >= self.config.max_repair_iterations
                ):
                    raise RuntimeError(
                        "Maximum repair iterations exceeded"
                    )

                self.state["repair_iterations"] += 1

                self.run_role(
                    "REPAIR_CODER",
                    self._build_repair_prompt(),
                    repair_protected,
                    )

                require_nonempty(
                    self.config.implementation_path
                )

                if not self.test_gate():
                    raise RuntimeError(
                        "Test gate failed after repair"
                    )

        except Exception as exc:
            current_stage = self.state.get(
                "stage",
                "UNKNOWN",
            )

            self.state["result"] = "HARNESS_FAILURE"
            self.state["error"] = str(exc)
            self.state["stage"] = "FAILED"
            self.state["stage_state"] = "failed"

            self._mark_stage_failed(current_stage)

            self.state["last_activity_at"] = self._now()
            self.state["last_output"] = str(exc)[-1000:]

            self.write_status()

            raise
