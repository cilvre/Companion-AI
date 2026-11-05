"""Tests for the generic creator GPU-task runner."""

import subprocess
import threading

import pytest

from app.creator_gpu_task import (
    CreatorGpuTaskError,
    parse_status_line,
    run_gpu_task_command,
    tail_status_file,
)


def _completed(returncode=0, stdout="", stderr=""):
    return subprocess.CompletedProcess(
        args=["cmd"],
        returncode=returncode,
        stdout=stdout,
        stderr=stderr,
    )


class TestParseStatusLine:
    def test_valid_stage(self):
        assert parse_status_line('{"stage": "extracting", "at": 1}') == "extracting"

    def test_blank_and_malformed(self):
        assert parse_status_line("") is None
        assert parse_status_line("   ") is None
        assert parse_status_line("not json") is None
        assert parse_status_line("[1,2]") is None
        assert parse_status_line('{"stage": ""}') is None
        assert parse_status_line('{"stage": 3}') is None
        assert parse_status_line("{}") is None


class TestTailStatusFile:
    def test_forwards_new_lines_and_final_drain(self, tmp_path):
        status = tmp_path / "s.jsonl"
        status.write_text("")
        seen = []
        stop = threading.Event()

        thread = threading.Thread(
            target=tail_status_file,
            args=(status, stop, seen.append),
            daemon=True,
        )
        thread.start()
        status.write_text('{"stage": "a", "at": 1}\n')
        # Complete last line written just before stop: exercises the
        # final drain for lines that land between drain and stop-check.
        status.write_text(
            '{"stage": "a", "at": 1}\n{"stage": "b", "at": 2}\n'
        )
        stop.set()
        thread.join(timeout=3)
        assert seen == ["a", "b"]

    def test_callback_errors_do_not_kill_tailer(self, tmp_path):
        status = tmp_path / "s.jsonl"
        status.write_text('{"stage": "a", "at": 1}\n')
        stop = threading.Event()
        calls = []

        def boom(stage):
            calls.append(stage)
            raise RuntimeError("consumer down")

        thread = threading.Thread(
            target=tail_status_file,
            args=(status, stop, boom),
            daemon=True,
        )
        thread.start()
        stop.set()
        thread.join(timeout=3)
        assert calls == ["a"]


class TestRunGpuTaskCommand:
    def test_success_appends_voice_arg_and_no_status_file(self):
        seen = {}

        def fake_run(argv, **kwargs):
            seen["argv"] = argv
            seen["timeout"] = kwargs["timeout"]
            return _completed()

        result = run_gpu_task_command(
            command=["flow.sh"],
            label="Demo task",
            timeout_seconds=42,
            argv_extra=["--voice-id", "op-x"],
            subprocess_run=fake_run,
        )
        assert result.returncode == 0
        assert seen["argv"] == ["flow.sh", "--voice-id", "op-x"]
        assert seen["timeout"] == 42

    def test_status_file_appended_and_cleaned(self, tmp_path=None):
        captured = {}

        def fake_run(argv, **kwargs):
            captured["status_file"] = argv[-1]
            with open(argv[-1], "w") as fh:
                fh.write('{"stage": "mid", "at": 1}\n')
            return _completed()

        stages = []
        run_gpu_task_command(
            command=["flow.sh"],
            label="Demo task",
            timeout_seconds=5,
            subprocess_run=fake_run,
            progress_callback=stages.append,
        )
        assert stages == ["mid"]
        import os

        assert not os.path.exists(captured["status_file"])

    def test_timeout_maps_to_error(self):
        def fake_run(argv, **kwargs):
            raise subprocess.TimeoutExpired(cmd=argv, timeout=1)

        with pytest.raises(CreatorGpuTaskError, match="timed out"):
            run_gpu_task_command(
                command=["flow.sh"],
                label="Demo task",
                timeout_seconds=1,
                subprocess_run=fake_run,
            )

    def test_oserror_maps_to_error(self):
        def fake_run(argv, **kwargs):
            raise OSError("no such file")

        with pytest.raises(
            CreatorGpuTaskError, match="could not be started"
        ):
            run_gpu_task_command(
                command=["flow.sh"],
                label="Demo task",
                timeout_seconds=1,
                subprocess_run=fake_run,
            )

    def test_nonzero_maps_to_error_with_detail(self):
        def fake_run(argv, **kwargs):
            return _completed(returncode=3, stderr="encoder exploded")

        with pytest.raises(
            CreatorGpuTaskError,
            match="Demo task failed: encoder exploded",
        ):
            run_gpu_task_command(
                command=["flow.sh"],
                label="Demo task",
                timeout_seconds=1,
                subprocess_run=fake_run,
            )
