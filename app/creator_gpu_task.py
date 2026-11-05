"""
Generic runner for creator-time GPU tasks.

A GPU task is an operator-configured command script that owns an
exclusive-GPU choreography (stop the resident service -> do the GPU
work -> restart -> health-wait) for one creator step. The application
never manages provider processes itself; it runs the configured
command and observes it.

Script and runner share a tiny status protocol: when a progress
callback is wanted, the runner appends ``--status-file PATH`` to the
command and tails the file. The script appends one JSON object per
line (``{\"stage\": \"...\", \"at\": <epoch>}``); partial or malformed
lines are ignored, so scripts can append stages without locking.
"""

import json
import subprocess
import tempfile
import threading
from pathlib import Path


class CreatorGpuTaskError(RuntimeError):
    """A creator GPU task command did not complete successfully."""


def parse_status_line(line):
    """Return the stage name from one status-file line, or None."""

    line = line.strip()

    if not line:
        return None

    try:
        payload = json.loads(line)
    except ValueError:
        return None

    if not isinstance(payload, dict):
        return None

    stage = payload.get("stage")

    if not isinstance(stage, str) or not stage:
        return None

    return stage


def tail_status_file(status_file, stop_event, progress_callback):
    """
    Forward stages from a GPU task's status file.

    The status file is tiny (a handful of appended JSON lines), so the
    tailer re-reads it on a short interval and reports each new
    complete line. Malformed or partial lines are skipped; the tailer
    is best-effort and never affects the task outcome. A final drain
    runs after stop_event is set so the last stage is not lost.
    """

    processed = 0

    def drain():
        nonlocal processed

        try:
            content = status_file.read_text(
                encoding="utf-8",
                errors="replace",
            )
        except OSError:
            return

        lines = content.splitlines()

        complete_count = len(lines)
        if content and not content.endswith("\n"):
            complete_count -= 1

        for line in lines[processed:complete_count]:
            stage = parse_status_line(line)
            if stage is not None:
                try:
                    progress_callback(stage)
                except Exception:
                    pass

        processed = max(processed, complete_count)

    while True:
        drain()

        if stop_event.is_set():
            # Final drain: the subprocess may have finished (and the
            # main thread set the event) between this drain and the
            # stop check, so re-read once more before exiting. The
            # processed counter makes the extra drain idempotent.
            drain()
            return

        stop_event.wait(0.5)


def run_gpu_task_command(
    *,
    command,
    label,
    timeout_seconds,
    argv_extra=(),
    subprocess_run=None,
    progress_callback=None,
    status_prefix="gpu-task-status-",
):
    """
    Run one operator-configured GPU task command and observe it.

    ``command`` is the argv base (list of strings); ``argv_extra`` is
    appended first, then ``--status-file`` when a progress callback is
    given. Raises CreatorGpuTaskError on timeout, start failure, or a
    non-zero exit; returns the CompletedProcess on success.
    """

    if subprocess_run is None:
        subprocess_run = subprocess.run

    argv = [*command, *argv_extra]

    status_file = None

    if progress_callback is not None:
        handle = tempfile.NamedTemporaryFile(
            prefix=status_prefix,
            suffix=".jsonl",
            delete=False,
        )
        handle.close()
        status_file = Path(handle.name)
        argv += ["--status-file", str(status_file)]

    stop_tailing = threading.Event()
    tail_thread = None

    if status_file is not None:
        tail_thread = threading.Thread(
            target=tail_status_file,
            args=(status_file, stop_tailing, progress_callback),
            name="creator-gpu-task-status-tail",
            daemon=True,
        )
        tail_thread.start()

    try:
        completed = subprocess_run(
            argv,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
        )
    except subprocess.TimeoutExpired as exc:
        raise CreatorGpuTaskError(f"{label} timed out") from exc
    except OSError as exc:
        raise CreatorGpuTaskError(
            f"{label} command could not be started"
        ) from exc
    finally:
        if tail_thread is not None:
            stop_tailing.set()
            tail_thread.join(timeout=2)
        if status_file is not None:
            try:
                status_file.unlink()
            except OSError:
                pass

    if getattr(completed, "returncode", 1) != 0:
        detail = ""

        for stream in (
            getattr(completed, "stderr", None),
            getattr(completed, "stdout", None),
        ):
            if isinstance(stream, str) and stream.strip():
                detail = stream.strip()
                break

        message = f"{label} failed"

        if detail:
            message += f": {detail[:1000]}"

        raise CreatorGpuTaskError(message)

    return completed
