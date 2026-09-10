import os
import shlex
import select
import signal
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable


ORCHESTRATOR_PROMPT = """You are the ORCHESTRATOR for the Ava coding harness.

Read .orchestrator/task.md completely and inspect the repository before planning.
Do not modify application code or tests.
Do not modify .orchestrator/task.md.
Your only persistent artifact is .orchestrator/plan.md.

Create .orchestrator/plan.md with:
1. observed architecture,
2. relevant files and existing functionality to preserve,
3. proposed design,
4. implementation order,
5. tests and acceptance checks,
6. risks and edge cases.

Do not implement the task. Do not claim tests passed.
"""


CODER_PROMPT = """You are the CODER for the Ava coding harness.

Read .orchestrator/task.md and .orchestrator/plan.md completely before editing.
Implement the task in the repository.

Authority rules:
- Do not modify .orchestrator/task.md.
- Do not modify .orchestrator/plan.md.
- You may modify application code and tests needed for the task.
- Run the relevant tests and the complete test suite before finishing.
- Write .orchestrator/implementation.md describing what you changed and how it was verified.

Do not merely describe an implementation. Make the code changes.
"""


REVIEWER_PROMPT = """You are the INDEPENDENT REVIEWER for the Ava coding harness.

Read these artifacts completely:
- .orchestrator/task.md
- .orchestrator/plan.md
- .orchestrator/implementation.md

Inspect the actual repository diff and relevant code/tests. Run the complete test suite yourself.
Do not modify application code or tests.
Do not modify task.md or plan.md.
Only write .orchestrator/review.md.

Review for correctness, regressions, acceptance criteria, factual memory behavior, and test quality.
The final non-empty verdict line in your report MUST be exactly one of:
VERDICT: PASS
VERDICT: FAIL

Use FAIL for any unmet acceptance criterion, regression, unsafe behavior, or inadequate verification.
"""


REPAIR_PROMPT = """You are the REPAIR CODER for the Ava coding harness.

A previous independent review failed. Read:
- .orchestrator/task.md
- .orchestrator/plan.md
- .orchestrator/implementation.md
- .orchestrator/review.md

Fix every concrete issue identified by the reviewer. Inspect the actual code rather than assuming the
review is complete. Do not modify task.md or plan.md. Run the complete test suite. Update
.orchestrator/implementation.md with the repair work and verification.
"""


@dataclass(frozen=True)
class AgentResult:
    returncode: int
    elapsed_seconds: float
    last_activity_at: float
    timed_out: bool = False
    stalled: bool = False


def _terminate_process_group(
    process: subprocess.Popen,
) -> None:
    """
    Terminate the entire process group belonging to an agent.

    Each agent is started with start_new_session=True, which makes the
    spawned shell the leader of a new process group. Killing the group
    prevents Continue (`cn`) and its child processes from surviving a
    harness timeout.
    """
    try:
        os.killpg(
            process.pid,
            signal.SIGTERM,
        )
    except ProcessLookupError:
        return

    try:
        process.wait(timeout=5)
        return
    except subprocess.TimeoutExpired:
        pass

    try:
        os.killpg(
            process.pid,
            signal.SIGKILL,
        )
    except ProcessLookupError:
        return

    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        pass


def run_agent(
    root: Path,
    command: str,
    prompt: str,
    extra_args: str = "",
    log_path: Path | None = None,
    heartbeat: Callable[[str], None] | None = None,
    stage_timeout_seconds: int = 3600,
    stall_timeout_seconds: int = 300,
    poll_seconds: float = 1.0,
) -> AgentResult:
    """
    Run one fresh Continue headless process.

    stdout/stderr output is captured when Continue emits it.
    Output activity updates the heartbeat.

    Lack of stdout is NOT treated as proof that the agent is stalled.
    The hard stage timeout remains the deterministic safety limit.

    The agent is placed in its own process group so timeout cleanup
    terminates the Continue process and its descendants rather than
    killing only the intermediate shell.
    """
    del stall_timeout_seconds

    full_command = (
        f"{command} {extra_args} -p {shlex.quote(prompt)}"
    ).strip()

    log_handle = None

    if log_path:
        log_path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )
        log_handle = log_path.open(
            "w",
            encoding="utf-8",
        )

    started = time.monotonic()
    last_activity = started

    process = subprocess.Popen(
        full_command,
        cwd=root,
        shell=True,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        bufsize=1,
        start_new_session=True,
    )

    try:
        while True:
            now = time.monotonic()

            if (
                now - started
                >= stage_timeout_seconds
            ):
                _terminate_process_group(process)

                return AgentResult(
                    process.returncode
                    if process.returncode is not None
                    else -signal.SIGKILL,
                    now - started,
                    last_activity,
                    timed_out=True,
                )

            if process.stdout is None:
                break

            ready, _, _ = select.select(
                [process.stdout],
                [],
                [],
                min(poll_seconds, 1.0),
            )

            if ready:
                line = process.stdout.readline()

                if line:
                    last_activity = time.monotonic()

                    if log_handle:
                        log_handle.write(line)
                        log_handle.flush()

                    if heartbeat:
                        heartbeat(
                            line.rstrip("\n")
                        )

                    continue

            if process.poll() is not None:
                break

        elapsed = time.monotonic() - started

        return AgentResult(
            process.returncode,
            elapsed,
            last_activity,
        )

    finally:
        if log_handle:
            log_handle.close()
