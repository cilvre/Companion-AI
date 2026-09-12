import os
import select
import signal
import subprocess
import threading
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

Context discipline:
- Read .orchestrator/task.md only once.
- Inspect only files relevant to the task.
- Prefer grep/search before reading implementation files.
- Read targeted sections rather than whole large files.
- Keep individual source reads to roughly 160 lines or fewer when possible.
- Do not reread unchanged files.
- Do not issue large batches of full-file reads.
- Once you have enough information, write the plan and stop exploring.
"""


CODER_PROMPT = """You are the CODER for the Ava coding harness.

The authoritative task and approved implementation plan are embedded in this invocation.
Do not read .orchestrator/task.md or .orchestrator/plan.md with tools.
Implement the task in the repository.

Authority rules:
- Do not modify .orchestrator/task.md.
- Do not modify .orchestrator/plan.md.
- You may modify application code and tests needed for the task.
- Run the relevant tests and the complete test suite before finishing.
- Write .orchestrator/implementation.md describing what you changed and how it was verified.

Do not merely describe an implementation. Make the code changes.

Implementation checkpoint discipline:

- Treat `.orchestrator/implementation.md` as a durable progress checkpoint,
  not only as a final report.
- Initialize or update it once meaningful implementation work begins.
- After EVERY test command, before performing any further read, edit, or test,
  update `.orchestrator/implementation.md` with:
  * current implementation status,
  * files and behavior changed so far,
  * the exact test command just executed,
  * PASS or FAIL,
  * a concise result or failure summary,
  * the next intended action.
- If a test fails, checkpoint the failure before attempting the fix.
- Preserve a concise chronological verification history. Collapse repeated
  attempts when needed so the file remains small and useful.
- Do not reread `.orchestrator/implementation.md` during the same agent
  session. It is a persistent recovery/checkpoint artifact, not working
  context.
- Before finishing successfully, rewrite or update it into the complete final
  implementation report with all actual verification results.

Context discipline:
- Do not read task.md or plan.md with tools; authoritative copies are embedded below.
- Use grep/search to locate relevant symbols before reading source.
- Read targeted sections rather than whole large files.
- Keep individual source reads to roughly 160 lines or fewer when possible.
- Do not reread unchanged files.
- Do not repeatedly rediscover the repository structure.
- Do not issue large batches of full-file reads.
- After at most 10 exploratory tool calls, begin implementation or identify a concrete blocker.
- After editing, inspect only changed/relevant sections and run tests.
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

Context discipline:
- Read task.md, plan.md, and implementation.md only once each.
- Inspect the actual diff first.
- Use grep/search and bounded reads for relevant surrounding code.
- Do not reread unchanged files.
- Do not bulk-read unrelated repository files.
- Run the required tests, then produce the review and stop.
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

Implementation checkpoint discipline:

- Treat `.orchestrator/implementation.md` as a durable progress checkpoint,
  not only as a final report.
- Initialize or update it once meaningful implementation work begins.
- After EVERY test command, before performing any further read, edit, or test,
  update `.orchestrator/implementation.md` with:
  * current implementation status,
  * files and behavior changed so far,
  * the exact test command just executed,
  * PASS or FAIL,
  * a concise result or failure summary,
  * the next intended action.
- If a test fails, checkpoint the failure before attempting the fix.
- Preserve a concise chronological verification history. Collapse repeated
  attempts when needed so the file remains small and useful.
- Do not reread `.orchestrator/implementation.md` during the same agent
  session. It is a persistent recovery/checkpoint artifact, not working
  context.
- Before finishing successfully, rewrite or update it into the complete final
  implementation report with all actual verification results.

Context discipline:
- Read the required orchestrator artifacts only once each.
- Start from the review findings and actual diff.
- Use grep/search and bounded reads for relevant code.
- Do not reread unchanged files.
- Do not restart broad repository exploration.
- Move to concrete repairs promptly, then run the required tests.
"""


@dataclass(frozen=True)
class AgentResult:
    returncode: int
    elapsed_seconds: float
    last_activity_at: float
    timed_out: bool = False
    stalled: bool = False
    session_id: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    reasoning_tokens: int = 0
    tool_calls: int = 0
    steps: int = 0
    final_text: str = ""


_ACTIVE_AGENT_PROCESSES: dict[int, subprocess.Popen] = {}
_ACTIVE_AGENT_PROCESSES_LOCK = threading.Lock()


def _terminate_process_group(
    process: subprocess.Popen,
) -> None:
    """
    Terminate the entire process group belonging to an agent.

    Each agent is started with start_new_session=True, which makes the
    spawned shell the leader of a new process group. Killing the group
    prevents an agent CLI and its child processes from surviving a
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


def terminate_active_agents() -> None:
    """Terminate every agent process currently owned by this harness."""

    with _ACTIVE_AGENT_PROCESSES_LOCK:
        processes = list(
            _ACTIVE_AGENT_PROCESSES.values()
        )

    for process in processes:
        if process.poll() is None:
            _terminate_process_group(process)


def run_agent(
    root: Path,
    command: str | list[str],
    log_path: Path | None = None,
    heartbeat: Callable[[str], None] | None = None,
    stage_timeout_seconds: int = 7200,
    stall_timeout_seconds: int = 300,
    poll_seconds: float = 1.0,
    line_handler: Callable[[str], str | None] | None = None,
) -> AgentResult:
    """
    Run one fresh agent process.

    Output activity updates the heartbeat. A backend may supply
    line_handler to convert raw CLI output into compact operational
    events before it is logged or exposed through the heartbeat.

    Lack of stdout is not treated as proof that the agent is stalled.
    The hard stage timeout remains the deterministic safety limit.

    The process is started in its own process group so timeout cleanup
    terminates the agent and its descendants.
    """
    del stall_timeout_seconds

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
    use_shell = isinstance(command, str)

    process = subprocess.Popen(
        command,
        cwd=root,
        shell=use_shell,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        bufsize=1,
        start_new_session=True,
    )

    with _ACTIVE_AGENT_PROCESSES_LOCK:
        _ACTIVE_AGENT_PROCESSES[process.pid] = process

    try:
        while True:
            now = time.monotonic()

            if now - started >= stage_timeout_seconds:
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
                    raw = line.rstrip("\n")

                    rendered = (
                        line_handler(raw)
                        if line_handler
                        else raw
                    )

                    if rendered is not None:
                        if log_handle:
                            log_handle.write(rendered + "\n")
                            log_handle.flush()

                        if heartbeat:
                            heartbeat(rendered[:500])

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
        try:
            if process.poll() is None:
                _terminate_process_group(process)
        finally:
            with _ACTIVE_AGENT_PROCESSES_LOCK:
                _ACTIVE_AGENT_PROCESSES.pop(
                    process.pid,
                    None,
                )

            if log_handle:
                log_handle.close()
