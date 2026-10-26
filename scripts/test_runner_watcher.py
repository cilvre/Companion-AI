"""File-based remote test runner for the Companion AI staging repo.

This watcher lets a remote collaborator (working through the folder
mount) request pytest runs and read back results without shell access.

Protocol (all paths relative to the repository root):

  .testrun/request.json   Written by the requester. Schema:
                            {
                              "id": "<unique request id>",
                              "paths": ["tests/test_x.py", ...],  # or []
                              "full": false,                      # true = whole suite
                              "timeout": 900                      # optional seconds
                            }
                          When "full" is true, "paths" is ignored and
                          the whole suite runs. Otherwise every path
                          must be an existing file or directory under
                          tests/ (validated; anything else is
                          rejected).

  .testrun/result.json    Written atomically by this watcher after
                          each request, then the request file is
                          deleted. Schema:
                            {
                              "request_id": "...",
                              "status": "passed" | "failed" |
                                          "error" | "timeout" |
                                          "rejected",
                              "exit_code": int | null,
                              "command": "...",
                              "elapsed_seconds": float,
                              "output_tail": "<last ~4 KB of stdout+stderr>"
                            }

Safety properties:

  * Only ever executes: <python> -m pytest -q <validated paths>
    No shell, no arbitrary commands, no environment changes beyond
    PYTHONPATH=.
  * Paths are rejected unless they resolve inside ./tests.
  * One watcher at a time (lock file).
  * A request is only picked up once its file has been stable for
    half a second, so a request still being written across the
    network mount is never read half-complete.

Usage (from the repository root):

    python scripts/test_runner_watcher.py

Run it in a terminal, tmux pane, or as a systemd user service while
remote work is happening. Ctrl+C stops it cleanly between runs.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUN_DIR = ROOT / ".testrun"
REQUEST_FILE = RUN_DIR / "request.json"
RESULT_FILE = RUN_DIR / "result.json"
LOCK_FILE = RUN_DIR / "watcher.lock"

POLL_SECONDS = 1.0
FILE_STABLE_SECONDS = 0.5
DEFAULT_TIMEOUT_SECONDS = 900
MAX_TIMEOUT_SECONDS = 3600
OUTPUT_TAIL_BYTES = 4096

# Conservative allowlist: repo-relative test paths only.
_SAFE_PATH = re.compile(r"^tests/[A-Za-z0-9_.\-/]+(?:\.py)?$")


class RejectedRequest(Exception):
    """Raised when a request fails validation and must not run."""


def acquire_lock() -> None:
    try:
        fd = os.open(LOCK_FILE, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        # Refuse to double-run; a stale lock means a previous watcher
        # crashed. The operator removes .testrun/watcher.lock manually.
        print(
            f"Another watcher appears to hold {LOCK_FILE}. "
            "If that is stale, delete it and restart.",
            file=sys.stderr,
        )
        raise SystemExit(1)
    os.write(fd, str(os.getpid()).encode("ascii"))
    os.close(fd)


def release_lock() -> None:
    LOCK_FILE.unlink(missing_ok=True)


def request_is_stable(path: Path) -> bool:
    try:
        age = time.time() - path.stat().st_mtime
    except FileNotFoundError:
        return False
    return age >= FILE_STABLE_SECONDS


def validate_request(payload: object) -> tuple[list[str], bool, int]:
    if not isinstance(payload, dict):
        raise RejectedRequest("request must be a JSON object")

    request_id = payload.get("id")
    if not isinstance(request_id, str) or not request_id:
        raise RejectedRequest("request is missing a string 'id'")

    full = payload.get("full", False)
    if not isinstance(full, bool):
        raise RejectedRequest("'full' must be a boolean")

    timeout = payload.get("timeout", DEFAULT_TIMEOUT_SECONDS)
    if (
        isinstance(timeout, bool)
        or not isinstance(timeout, int)
        or timeout < 1
        or timeout > MAX_TIMEOUT_SECONDS
    ):
        raise RejectedRequest(
            "'timeout' must be an integer between 1 and "
            f"{MAX_TIMEOUT_SECONDS} seconds"
        )

    paths: list[str] = []

    if not full:
        raw_paths = payload.get("paths")
        if not isinstance(raw_paths, list) or not raw_paths:
            raise RejectedRequest(
                "'paths' must be a non-empty list unless 'full' is true"
            )

        for entry in raw_paths:
            if not isinstance(entry, str) or not _SAFE_PATH.match(entry):
                raise RejectedRequest(
                    f"path {entry!r} is not a safe tests/ path"
                )
            candidate = (ROOT / entry).resolve()
            tests_root = (ROOT / "tests").resolve()
            if tests_root not in candidate.parents and candidate != tests_root:
                raise RejectedRequest(
                    f"path {entry!r} escapes the tests directory"
                )
            if not candidate.exists():
                raise RejectedRequest(f"path {entry!r} does not exist")
            paths.append(entry)

    return paths, full, timeout


def run_pytest(paths: list[str], full: bool, timeout: int) -> dict:
    if full:
        argv = [sys.executable, "-m", "pytest", "-q"]
    else:
        argv = [sys.executable, "-m", "pytest", "-q", *paths]

    env = dict(os.environ)
    env["PYTHONPATH"] = "."

    started = time.monotonic()

    try:
        completed = subprocess.run(
            argv,
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return {
            "status": "timeout",
            "exit_code": None,
            "command": " ".join(argv),
            "elapsed_seconds": round(time.monotonic() - started, 2),
            "output_tail": f"Run exceeded {timeout}s and was killed.",
        }

    combined = completed.stdout + completed.stderr
    tail = combined[-OUTPUT_TAIL_BYTES:]

    return {
        "status": "passed" if completed.returncode == 0 else "failed",
        "exit_code": completed.returncode,
        "command": " ".join(argv),
        "elapsed_seconds": round(time.monotonic() - started, 2),
        "output_tail": tail,
    }


def write_result(payload: dict) -> None:
    temp = RESULT_FILE.with_suffix(".json.tmp")
    temp.write_text(
        json.dumps(payload, indent=2, sort_keys=True),
        encoding="utf-8",
    )
    os.replace(temp, RESULT_FILE)


def process_request() -> bool:
    if not REQUEST_FILE.exists() or not request_is_stable(REQUEST_FILE):
        return False

    try:
        payload = json.loads(REQUEST_FILE.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        write_result(
            {
                "request_id": None,
                "status": "rejected",
                "exit_code": None,
                "command": None,
                "elapsed_seconds": 0.0,
                "output_tail": f"Unreadable request file: {exc}",
            }
        )
        REQUEST_FILE.unlink(missing_ok=True)
        return True

    request_id = (
        payload.get("id") if isinstance(payload, dict) else None
    )

    try:
        paths, full, timeout = validate_request(payload)
    except RejectedRequest as exc:
        write_result(
            {
                "request_id": request_id,
                "status": "rejected",
                "exit_code": None,
                "command": None,
                "elapsed_seconds": 0.0,
                "output_tail": str(exc),
            }
        )
        REQUEST_FILE.unlink(missing_ok=True)
        return True

    # Consume the request before the (possibly long) run so a crash
    # mid-run cannot cause a silent re-run on watcher restart.
    REQUEST_FILE.unlink(missing_ok=True)

    print(f"Running pytest for request {request_id} ...", flush=True)
    result = run_pytest(paths, full, timeout)
    result["request_id"] = request_id
    write_result(result)
    print(
        f"Request {request_id} finished: {result['status']} "
        f"(exit {result['exit_code']}, "
        f"{result['elapsed_seconds']}s)",
        flush=True,
    )
    return True


def main() -> None:
    RUN_DIR.mkdir(parents=True, exist_ok=True)
    acquire_lock()
    print(
        f"Test runner watcher started for {ROOT}. "
        f"Watching {REQUEST_FILE}",
        flush=True,
    )
    try:
        while True:
            try:
                processed = process_request()
            except Exception as exc:  # keep the watcher alive
                print(f"Watcher error: {exc}", file=sys.stderr, flush=True)
                processed = False
            if not processed:
                time.sleep(POLL_SECONDS)
    except KeyboardInterrupt:
        print("Watcher stopped.", flush=True)
    finally:
        release_lock()


if __name__ == "__main__":
    main()
