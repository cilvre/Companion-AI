import json
import sys
import tempfile
import unittest
import time
from pathlib import Path
from unittest.mock import patch

from harness.git import status
from harness.agents import run_agent
from harness.artifacts import (
    assert_unchanged,
    changed_worktree_paths,
    file_digest,
    require_nonempty,
    snapshot,
    worktree_snapshot,
)
from harness.config import HarnessConfig
from harness.runner import Harness


class TestHarnessArtifacts(unittest.TestCase):
    def test_require_nonempty(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "artifact.md"
            path.write_text("content", encoding="utf-8")
            require_nonempty(path)

    def test_unchanged_snapshot_detects_edit(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "protected.md"
            path.write_text("before", encoding="utf-8")
            before = snapshot([path])

            path.write_text("after", encoding="utf-8")

            with self.assertRaises(RuntimeError):
                assert_unchanged(before)

    def test_changed_worktree_paths_detects_edit_to_already_dirty_path(self):
        before = {
            ".orchestrator/plan.md": "digest-before",
        }
        after = {
            ".orchestrator/plan.md": "digest-after",
        }

        changed = changed_worktree_paths(before, after)

        self.assertEqual(
            changed,
            {".orchestrator/plan.md"},
        )

        harness = Harness.__new__(Harness)

        with self.assertRaisesRegex(
            RuntimeError,
            "CODER modified unauthorized paths",
        ):
            harness._validate_role_changes(
                "CODER",
                changed,
            )

    def test_missing_file_digest_is_none(self):
        with tempfile.TemporaryDirectory() as directory:
            self.assertIsNone(
                file_digest(Path(directory) / "missing")
            )

    def test_git_status_preserves_leading_status_column(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)

            import subprocess

            subprocess.run(
                ["git", "init"],
                cwd=root,
                check=True,
                capture_output=True,
                text=True,
            )

            path = root / "file.txt"
            path.write_text("before", encoding="utf-8")

            subprocess.run(
                ["git", "add", "file.txt"],
                cwd=root,
                check=True,
                capture_output=True,
                text=True,
            )

            subprocess.run(
                ["git", "-c", "user.name=Test", "-c",
                 "user.email=test@example.com",
                 "commit", "-m", "initial"],
                cwd=root,
                check=True,
                capture_output=True,
                text=True,
            )

            path.write_text("after", encoding="utf-8")

            result = status(root)

            self.assertIn(
                " M file.txt",
                result.splitlines(),
            )

    def test_orchestrator_can_modify_plan(self):
        harness = Harness.__new__(Harness)

        harness._validate_role_changes(
            "ORCHESTRATOR",
            {".orchestrator/plan.md"},
        )

    def test_orchestrator_cannot_modify_task(self):
        harness = Harness.__new__(Harness)

        with self.assertRaisesRegex(
            RuntimeError,
            "ORCHESTRATOR modified unauthorized paths",
        ):
            harness._validate_role_changes(
                "ORCHESTRATOR",
                {".orchestrator/task.md"},
            )

    def test_coder_can_modify_source_and_implementation_artifact(self):
        harness = Harness.__new__(Harness)

        harness._validate_role_changes(
            "CODER",
            {
                "app/memory.py",
                "tests/test_memory.py",
                ".orchestrator/implementation.md",
            },
        )

    def test_coder_cannot_modify_plan(self):
        harness = Harness.__new__(Harness)

        with self.assertRaisesRegex(
            RuntimeError,
            "CODER modified unauthorized paths",
        ):
            harness._validate_role_changes(
                "CODER",
                {".orchestrator/plan.md"},
            )

    def test_coder_cannot_modify_task_or_harness(self):
        harness = Harness.__new__(Harness)

        with self.assertRaisesRegex(
            RuntimeError,
            "CODER modified unauthorized paths",
        ):
            harness._validate_role_changes(
                "CODER",
                {
                    ".orchestrator/task.md",
                    "harness/runner.py",
                },
            )

    def test_reviewer_can_only_modify_review(self):
        harness = Harness.__new__(Harness)

        harness._validate_role_changes(
            "REVIEWER",
            {".orchestrator/review.md"},
        )

    def test_reviewer_cannot_modify_source(self):
        harness = Harness.__new__(Harness)

        with self.assertRaisesRegex(
            RuntimeError,
            "REVIEWER modified unauthorized paths",
        ):
            harness._validate_role_changes(
                "REVIEWER",
                {"app/memory.py"},
            )

    def test_repair_coder_has_coder_permissions(self):
        harness = Harness.__new__(Harness)

        harness._validate_role_changes(
            "REPAIR_CODER",
            {
                "app/memory.py",
                ".orchestrator/implementation.md",
            },
        )

    def test_harness_owned_status_and_logs_are_ignored(self):
        harness = Harness.__new__(Harness)

        harness._validate_role_changes(
            "CODER",
            {
                ".orchestrator/implementation.md",
                ".orchestrator/status.json",
                ".orchestrator/logs/coder.log",
            },
        )

class TestHarnessVerdict(unittest.TestCase):
    def test_parse_pass(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            orch = root / ".orchestrator"
            orch.mkdir()

            (orch / "task.md").write_text(
                "task",
                encoding="utf-8",
            )

            (orch / "review.md").write_text(
                "Summary\nVERDICT: PASS\n",
                encoding="utf-8",
            )

            config = HarnessConfig(root=root)

            with patch(
                "harness.runner.baseline",
                return_value="abc123",
            ), patch(
                "harness.runner.status",
                return_value="",
            ):
                harness = Harness(config)

            self.assertEqual(
                harness.parse_verdict(),
                "PASS",
            )

    def test_parse_fail(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            orch = root / ".orchestrator"
            orch.mkdir()

            (orch / "review.md").write_text(
                "Issues\nVERDICT: FAIL\n",
                encoding="utf-8",
            )

            config = HarnessConfig(root=root)

            with patch(
                "harness.runner.baseline",
                return_value="abc123",
            ), patch(
                "harness.runner.status",
                return_value="",
            ):
                harness = Harness(config)

            self.assertEqual(
                harness.parse_verdict(),
                "FAIL",
            )

    def test_invalid_verdict_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            orch = root / ".orchestrator"
            orch.mkdir()

            (orch / "review.md").write_text(
                "Looks good",
                encoding="utf-8",
            )

            config = HarnessConfig(root=root)

            with patch(
                "harness.runner.baseline",
                return_value="abc123",
            ), patch(
                "harness.runner.status",
                return_value="",
            ):
                harness = Harness(config)

            with self.assertRaises(RuntimeError):
                harness.parse_verdict()


class TestHarnessObservability(unittest.TestCase):
    def test_environment_config_exposes_timeouts(self):
        import os

        with tempfile.TemporaryDirectory() as directory:
            with patch.dict(
                os.environ,
                {
                    "AVA_STAGE_TIMEOUT": "12",
                    "AVA_STALL_TIMEOUT": "4",
                    "AVA_STATUS_REFRESH": "0.5",
                },
                clear=False,
            ):
                config = HarnessConfig.from_environment(
                    Path(directory)
                )

            self.assertEqual(
                config.stage_timeout_seconds,
                12,
            )

            self.assertEqual(
                config.stall_timeout_seconds,
                4,
            )

            self.assertEqual(
                config.status_refresh_seconds,
                0.5,
            )

    def test_status_contains_observability_fields(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            orch = root / ".orchestrator"
            orch.mkdir()

            (orch / "task.md").write_text(
                "task",
                encoding="utf-8",
            )

            config = HarnessConfig(root=root)

            with patch(
                "harness.runner.baseline",
                return_value="abc123",
            ), patch(
                "harness.runner.status",
                return_value="",
            ):
                Harness(config)

            state = json.loads(
                config.status_path.read_text(
                    encoding="utf-8"
                )
            )

            self.assertIn(
                "stage_state",
                state,
            )

            self.assertIn(
                "last_activity_at",
                state,
            )

            self.assertIn(
                "last_output",
                state,
            )

            self.assertIn(
                "stages",
                state,
            )


class TestHarnessAgentExecution(unittest.TestCase):
    def test_quiet_agent_is_not_considered_stalled(self):
        """
        A live agent that produces no stdout must not be
        classified as stalled merely because the stdout pipe
        remains quiet.
        """
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)

            result = run_agent(
                root=root,
                command=[
                    sys.executable,
                    "-c",
                    "import time; time.sleep(2)",
                ],
                stage_timeout_seconds=5,
                stall_timeout_seconds=1,
                poll_seconds=0.1,
            )

            self.assertFalse(result.stalled)
            self.assertFalse(result.timed_out)
            self.assertEqual(result.returncode, 0)

    def test_agent_output_updates_activity(self):
        """
        Output from the agent should still be captured and
        treated as activity.
        """
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)

            result = run_agent(
                root=root,
                command=[
                    sys.executable,
                    "-c",
                    'print("hello", flush=True)',
                ],
                stage_timeout_seconds=5,
                stall_timeout_seconds=1,
                poll_seconds=0.1,
            )

            self.assertFalse(result.stalled)
            self.assertFalse(result.timed_out)
            self.assertEqual(result.returncode, 0)

    def test_run_role_uses_opencode_backend(self):
        from harness.agents import AgentResult

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            orch = root / ".orchestrator"
            orch.mkdir()

            task = orch / "task.md"
            task.write_text("task", encoding="utf-8")

            config = HarnessConfig(
                root=root,
                opencode_command="opencode-test",
                opencode_model="provider/model-test",
            )

            with patch(
                "harness.runner.baseline",
                return_value="abc123",
            ), patch(
                "harness.runner.status",
                return_value="",
            ):
                harness = Harness(config)

            result = AgentResult(
                returncode=0,
                elapsed_seconds=1.0,
                last_activity_at=1.0,
            )

            with patch(
                "harness.runner.snapshot",
                return_value={},
            ), patch(
                "harness.runner.worktree_snapshot",
                return_value={},
            ), patch(
                "harness.runner.changed_worktree_paths",
                return_value={
                    ".orchestrator/plan.md",
                },
            ), patch(
                "harness.runner.assert_unchanged",
            ), patch(
                "harness.runner.run_opencode_agent",
                return_value=result,
            ) as run_backend:
                harness.run_role(
                    "ORCHESTRATOR",
                    "test prompt",
                    [task],
                )

            run_backend.assert_called_once()

            kwargs = run_backend.call_args.kwargs

            self.assertEqual(
                kwargs["command"],
                "opencode-test",
            )
            self.assertEqual(
                kwargs["model"],
                "provider/model-test",
            )
            self.assertEqual(
                kwargs["role"],
                "ORCHESTRATOR",
            )
            self.assertEqual(
                kwargs["prompt"],
                "test prompt",
            )


    def test_interrupt_terminates_agent_process_group(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            marker = root / "child_survived_interrupt"

            child_code = (
                "import time; time.sleep(2); "
                f"open({str(marker)!r}, 'w').close()"
            )

            command = [
                sys.executable,
                "-c",
                (
                    "import subprocess,sys,time; "
                    "subprocess.Popen("
                    "[sys.executable, '-c', "
                    f"{child_code!r}]); "
                    "print('ready', flush=True); "
                    "time.sleep(30)"
                ),
            ]

            def interrupt(_line):
                raise KeyboardInterrupt

            with self.assertRaises(KeyboardInterrupt):
                run_agent(
                    root=root,
                    command=command,
                    line_handler=interrupt,
                    stage_timeout_seconds=10,
                    poll_seconds=0.1,
                )

            time.sleep(2.5)

            self.assertFalse(
                marker.exists(),
                "Interrupted agent left a child process alive",
            )


    def test_timeout_terminates_agent_process_group(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            marker = root / "child_survived"

            child_code = (
                "import time; time.sleep(2); "
                f"open({str(marker)!r}, 'w').close()"
            )

            command = [
                sys.executable,
                "-c",
                (
                    "import subprocess,sys,time; "
                    "subprocess.Popen("
                    "[sys.executable, '-c', "
                    f"{child_code!r}]); "
                    "time.sleep(30)"
                ),
            ]

            result = run_agent(
                root=root,
                command=command,
                stage_timeout_seconds=1,
                stall_timeout_seconds=1,
                poll_seconds=0.1,
            )

            self.assertTrue(result.timed_out)
            self.assertFalse(result.stalled)

            time.sleep(2.5)

            self.assertFalse(
                marker.exists(),
                "Timed-out agent left a child process alive",
            )


class TestHarnessBackups(unittest.TestCase):
    def test_backup_created_before_overwrite(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root = base / "repo"
            orch = root / ".orchestrator"
            orch.mkdir(parents=True)
            plan = orch / "plan.md"
            plan.write_text("initial plan", encoding="utf-8")

            config = HarnessConfig(root=root)
            with patch("harness.runner.baseline", return_value="abc"), \
                 patch("harness.runner.status", return_value=""), \
                 patch("harness.runner.snapshot", return_value={}), \
                 patch("harness.runner.worktree_snapshot", return_value=set()), \
                 patch("harness.runner.changed_worktree_paths", return_value={".orchestrator/plan.md"}), \
                 patch("harness.runner.run_opencode_agent") as mock_agent:
                harness = Harness(config)
                mock_agent.return_value = type('obj', (object,), {
                    'timed_out': False, 'stalled': False, 'returncode': 0
                })

                harness.run_role("ORCHESTRATOR", "prompt", [plan])

            # Check that backup exists in history
            history_files = list(config.history_dir.glob("*_plan.md"))
            self.assertEqual(len(history_files), 1)
            self.assertEqual(history_files[0].read_text(encoding="utf-8"), "initial plan")

    def test_first_run_no_backup(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root = base / "repo"
            orch = root / ".orchestrator"
            orch.mkdir(parents=True)
            # plan.md does NOT exist

            config = HarnessConfig(root=root)
            with patch("harness.runner.baseline", return_value="abc"), \
                 patch("harness.runner.status", return_value=""), \
                 patch("harness.runner.snapshot", return_value={}), \
                 patch("harness.runner.worktree_snapshot", return_value=set()), \
                 patch("harness.runner.changed_worktree_paths", return_value={".orchestrator/plan.md"}), \
                 patch("harness.runner.run_opencode_agent") as mock_agent:
                harness = Harness(config)
                mock_agent.return_value = type('obj', (object,), {
                    'timed_out': False, 'stalled': False, 'returncode': 0
                })

                # This should not fail just because there's nothing to back up
                harness.run_role("ORCHESTRATOR", "prompt", [])

            # No backups should be created
            history_files = list(config.history_dir.glob("*_plan.md"))
            self.assertEqual(len(history_files), 0)

    def test_rolling_retention_limit(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root = base / "repo"
            orch = root / ".orchestrator"
            orch.mkdir(parents=True)
            plan = orch / "plan.md"
            plan.write_text("initial plan", encoding="utf-8")

            config = HarnessConfig(root=root)
            with patch("harness.runner.baseline", return_value="abc"), \
                 patch("harness.runner.status", return_value=""), \
                 patch("harness.runner.snapshot", return_value={}), \
                 patch("harness.runner.worktree_snapshot", return_value=set()), \
                 patch("harness.runner.changed_worktree_paths", return_value={".orchestrator/plan.md"}), \
                 patch("harness.runner.run_opencode_agent") as mock_agent:
                harness = Harness(config)
                mock_agent.return_value = type('obj', (object,), {
                    'timed_out': False, 'stalled': False, 'returncode': 0
                })

                # Run 15 times to exceed the 10 backup limit
                for i in range(15):
                    plan.write_text(f"plan {i}", encoding="utf-8")
                    harness.run_role("ORCHESTRATOR", "prompt", [plan])

            history_files = list(config.history_dir.glob("*_plan.md"))
            self.assertEqual(len(history_files), 10)

    def test_backup_failure_prevents_execution(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root = base / "repo"
            orch = root / ".orchestrator"
            orch.mkdir(parents=True)
            plan = orch / "plan.md"
            plan.write_text("original content", encoding="utf-8")

            config = HarnessConfig(root=root)
            with patch("harness.runner.baseline", return_value="abc"), \
                 patch("harness.runner.status", return_value=""):
                harness = Harness(config)

            with patch("shutil.copy2", side_effect=OSError("Disk Full")):
                with self.assertRaisesRegex(RuntimeError, "Failed to backup"):
                    harness.run_role("ORCHESTRATOR", "prompt", [plan])

            # Ensure original content is still there
            self.assertEqual(plan.read_text(encoding="utf-8"), "original content")

    def test_history_backups_do_not_satisfy_freshness(self):
        """
        The freshness check is based on worktree snapshots of the root.
        Backups in .orchestrator/history/ should not count as updating the
        canonical artifact if it wasn't actually modified.
        """
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root = base / "repo"
            orch = root / ".orchestrator"
            orch.mkdir(parents=True)
            plan = orch / "plan.md"
            plan.write_text("initial plan", encoding="utf-8")

            config = HarnessConfig(root=root)
            with patch("harness.runner.baseline", return_value="abc"), \
                 patch("harness.runner.status", return_value=""), \
                 patch("harness.runner.snapshot", return_value={}), \
                 patch("harness.runner.worktree_snapshot", return_value=set()), \
                 patch("harness.runner.changed_worktree_paths", return_value=set()), \
                 patch("harness.runner.run_opencode_agent") as mock_agent:
                harness = Harness(config)
                mock_agent.return_value = type('obj', (object,), {
                    'timed_out': False, 'stalled': False, 'returncode': 0
                })

                with self.assertRaisesRegex(RuntimeError, "did not update required artifact"):
                    harness.run_role("ORCHESTRATOR", "prompt", [plan])

            # Verify backup was created (it happens BEFORE agent run)
            self.assertEqual(len(list(config.history_dir.glob("*_plan.md"))), 1)


    def test_artifact_contracts_still_work(self):
        """
        Ensure that the normal validation logic still applies.
        """
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root = base / "repo"
            orch = root / ".orchestrator"
            orch.mkdir(parents=True)
            plan = orch / "plan.md"
            plan.write_text("plan", encoding="utf-8")
            impl = orch / "implementation.md"
            impl.write_text("impl", encoding="utf-8")

            config = HarnessConfig(root=root)
            with patch("harness.runner.baseline", return_value="abc"), \
                 patch("harness.runner.status", return_value=""):
                harness = Harness(config)

            # Test CODER can update implementation but not plan
            changed = {".orchestrator/implementation.md"}
            harness._validate_role_changes("CODER", changed)

            changed_invalid = {".orchestrator/plan.md"}
            with self.assertRaises(RuntimeError):
                harness._validate_role_changes("CODER", changed_invalid)


if __name__ == "__main__":
    unittest.main()
