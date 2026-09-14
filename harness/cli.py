import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from .agents import terminate_active_agents
from .config import HarnessConfig
from .runner import Harness


def _duration_seconds(started_at, completed_at=None):
    if not started_at:
        return None

    try:
        start = datetime.fromisoformat(started_at)

        if completed_at:
            end = datetime.fromisoformat(completed_at)
        else:
            end = datetime.now(timezone.utc)

        return max(
            0,
            int((end - start).total_seconds()),
        )

    except (TypeError, ValueError):
        return None


def _format_duration(seconds):
    if seconds is None:
        return "--:--"

    minutes, secs = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)

    return f"{hours:02d}:{minutes:02d}:{secs:02d}"


def _read_status(status_path: Path):
    if not status_path.exists():
        return None

    try:
        return json.loads(
            status_path.read_text(
                encoding="utf-8"
            )
        )
    except (OSError, json.JSONDecodeError):
        return None


def _compact_status(state):
    stage = state.get("stage", "?")
    stage_state = state.get(
        "stage_state",
        "?",
    ).upper()

    repair = state.get(
        "repair_iterations",
        0,
    )

    result = (
        state.get("result")
        or "RUNNING"
    )

    stages = state.get(
        "stages",
        {},
    )

    stage_parts = []

    for name in (
        "ORCHESTRATOR",
        "CODER",
        "TESTS",
        "REVIEWER",
        "REPAIR_CODER",
    ):
        item = stages.get(
            name,
            {},
        )

        item_state = item.get(
            "state",
            "waiting",
        ).upper()

        duration = _format_duration(
            _duration_seconds(
                item.get("started_at"),
                item.get("completed_at"),
            )
        )

        stage_parts.append(
            f"{name}={item_state}({duration})"
        )

    last_output = (
        state.get("last_output")
        or ""
    ).replace(
        "\n",
        " ",
    ).strip()

    if len(last_output) > 80:
        last_output = last_output[-80:]

    maintenance = state.get("allow_harness_changes", False)
    m_part = " | MAINT=ON" if maintenance else ""

    return (
        f"CURRENT={stage}:{stage_state} | "
        f"REPAIRS={repair} | "
        f"RESULT={result}{m_part} | "
        f"{' | '.join(stage_parts)}"
        f" | LAST={last_output}"
    )


def render_status(status_path: Path) -> None:
    """
    Render status without relying on ANSI terminal control sequences.

    The watcher deliberately uses carriage-return output so it works in
    terminals that do not interpret ANSI clear-screen or cursor-control
    sequences.
    """
    state = _read_status(status_path)

    if state is None:
        return

    line = _compact_status(state)

    # Prevent remnants of a longer previous line from remaining visible.
    width = max(
        80,
        shutil_terminal_width(),
    )

    output = line[: width - 1].ljust(
        width - 1
    )

    sys.stdout.write(
        "\r" + output
    )
    sys.stdout.flush()


def shutil_terminal_width():
    try:
        import shutil

        return shutil.get_terminal_size(
            fallback=(160, 24)
        ).columns
    except OSError:
        return 160


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run the Companion AI H0 agent harness"
    )

    parser.add_argument(
        "--root",
        default=".",
    )

    parser.add_argument(
        "--watch",
        action="store_true",
        help=(
            "show live harness status while "
            "the harness runs"
        ),
    )

    parser.add_argument(
        "--allow-harness-changes",
        action="store_true",
        help=(
            "allow CODER and REPAIR_CODER to modify "
            "harness/* for explicit harness-maintenance tasks"
        ),
    )

    args = parser.parse_args()

    config = HarnessConfig.from_environment(
        args.root,
        allow_harness_changes=args.allow_harness_changes,
    )

    harness = Harness(config)

    if not args.watch:
        print(
            "=== Companion AI Harness H0 ==="
        )

        print(
            f"Repository: {config.root}"
        )

        print(
            f"Task: {config.task_path}"
        )

        print(
            f"Max repairs: "
            f"{config.max_repair_iterations}"
        )

        print(
            f"Stage timeout: "
            f"{config.stage_timeout_seconds}s"
        )

        print(
            f"Stall timeout: "
            f"{config.stall_timeout_seconds}s"
        )

        return harness.run()

    import threading

    error = []

    def worker():
        try:
            harness.run()
        except Exception as exc:
            error.append(exc)

    thread = threading.Thread(
        target=worker,
        daemon=True,
    )

    thread.start()

    try:
        while thread.is_alive():
            render_status(
                config.status_path
            )

            time.sleep(
                config.status_refresh_seconds
            )

        render_status(
            config.status_path
        )

        # Move to the next line after the final
        # carriage-return status update.
        sys.stdout.write("\n")
        sys.stdout.flush()

    except KeyboardInterrupt:
        sys.stdout.write(
            "\nStopping harness...\n"
        )
        sys.stdout.flush()

        terminate_active_agents()
        thread.join(timeout=10)

        return 130

    if error:
        print(
            f"HARNESS FAILURE: {error[0]}"
        )
        return 1

    print(
        "RESULT: SUCCESS"
    )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
