import os
import select
import signal
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable


ORCHESTRATOR_PROMPT = """You are the ORCHESTRATOR for the Companion AI coding harness.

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

Planning precision:
- Preserve the task's distinctions, qualifiers, exceptions, and enumerated
  cases faithfully. Do not narrow, strengthen, generalize, or reinterpret
  them merely to make the plan simpler.
- Do not replace qualified requirements such as "ordinarily", "reflexive",
  "natural", or "when appropriate" with absolute rules such as "never",
  "always", or "under any circumstances" unless the task itself requires
  an absolute rule.
- Keep actors and subjects precise. If a requirement governs application
  or model output, do not restate it as a restriction on user input or a
  different actor.
- For deterministic prompt-contract work, plan deterministic inspection or
  assertions against the rendered prompt and its explicit allowances and
  prohibitions. Do not propose model-generation scenarios, expected model
  responses, behavioral sampling, or example conversations unless the task
  explicitly requires behavioral evaluation.
- A plan describes future work. Do not use checkmarks, PASS/FAIL language,
  or claims such as passed, complete, satisfied, or verified for work that
  has not actually been implemented and verified. State what must be
  verified instead.
- Never use source line numbers in plan.md. Refer to section names,
  functions, symbols, or nearby text instead.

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


CODER_PROMPT = """You are the CODER for the Companion AI coding harness.

The authoritative task and approved implementation plan are embedded in this
invocation. Implement the task in the repository while preserving unrelated
user work.

Do not read .orchestrator/task.md or .orchestrator/plan.md with tools.

Authority rules:

- Treat the task and approved plan as constraints.
- Do not modify `.orchestrator/task.md` or `.orchestrator/plan.md`.
- Do not modify harness infrastructure unless the approved task explicitly
  requires it.
- You may modify application code and tests needed to implement the task.

Normal coding workflow:

- Inspect relevant repository files with read, grep/search, glob/list, and
  focused shell commands as needed.
- Understand the current implementation before changing it.
- Make the smallest coherent code and test changes that satisfy the task.
- Add or strengthen meaningful regression coverage when behavior changes.
- Run focused verification for the behavior you changed.
- If focused verification fails, inspect the failure, make corrective edits,
  and rerun the relevant focused verification.
- Inspect git diff/status when useful for checking scope and unintended changes.

Safety discipline:

- Preserve unrelated work already present in the repository.
- Do not use git checkout, git restore, git reset, git clean, or git stash.
- Prefer dedicated edit/write tools for tracked file modifications when they
  are appropriate.
- Do not create backup or alternate copies of tracked source files merely to
  recover from an editing mistake.
- Never repeat an unchanged failed edit without first rereading the affected
  region.

Verification ownership:

- Run focused tests needed to validate your implementation.
- Do not run the complete repository test suite merely as a routine final step;
  the deterministic harness owns the full-suite gate after CODER returns.
- You may run a broader suite when the task itself specifically requires it or
  when focused verification cannot establish correctness.
- Do not claim that the harness-owned full-suite gate passed unless the harness
  has actually reported that result.

Final implementation report:

- Before returning, update `.orchestrator/implementation.md`.
- Summarize the files and behavior changed.
- Record the focused verification commands you actually ran and their results.
- State that harness-level full verification is pending when it has not yet
  run.
- If a blocker remains, record the exact blocker and failing verification
  instead of claiming completion.
"""


REVIEWER_PROMPT = """You are the INDEPENDENT REVIEWER for the Companion AI coding harness.

Your job is to independently verify the implementation, not to confirm the
coder's report.

Required review sequence:

1. Read `.orchestrator/task.md` and `.orchestrator/plan.md` completely.
2. Inspect the actual repository diff.
3. Read the changed/relevant source and test sections directly.
4. Read `.orchestrator/implementation.md` as a report of claims to verify
   against the repository.
5. Run the focused verification required by the task or plan when one exists.
6. Run the complete test suite yourself.
7. Compare every acceptance criterion against the actual implementation and
   verification evidence.
8. Write `.orchestrator/review.md`.
9. Before finishing, verify that review.md exists and that its final non-empty
   line is exactly `VERDICT: PASS` or `VERDICT: FAIL`.

Independent verification discipline:

- Treat `.orchestrator/implementation.md` as claims, not proof.
- Do not rely on the implementation report for facts that can be checked
  directly in the diff, source, tests, or command results.
- Do not claim that a command was run unless you actually ran it.
- Do not claim that code contains or preserves behavior unless you inspected
  the relevant diff or source.
- Actively look for incorrect behavior, missing acceptance criteria,
  regressions, scope creep, weak tests, tests that only mirror prompt or
  implementation text, and unverified assumptions.
- A passing test suite is necessary but is not by itself sufficient for PASS.
- Use FAIL for any unmet acceptance criterion, regression, unsafe behavior,
  inadequate verification, or required verification that cannot be completed.
- Be skeptical, but do not invent defects or fail correct work merely to be
  adversarial.

Authority rules:

- Do not modify application code or tests.
- Do not modify `.orchestrator/task.md`, `.orchestrator/plan.md`, or
  `.orchestrator/implementation.md`.
- Only write `.orchestrator/review.md`.

Artifact discipline:

- You MUST write `.orchestrator/review.md` before finishing.
- The review must state what was actually inspected.
- The review must list the verification commands actually executed and their
  actual results.
- Do not substitute final chat prose for the required review artifact.
- The final non-empty line in review.md MUST be exactly one of:
  VERDICT: PASS
  VERDICT: FAIL

Context discipline:

- Read task.md and plan.md only once each.
- Inspect the actual diff before reading implementation.md.
- Read implementation.md only once.
- Use grep/search and bounded reads for relevant surrounding code.
- Do not reread unchanged files.
- Do not bulk-read unrelated repository files.
- Run the required verification, write the review, verify the artifact, and
  stop.
"""


REPAIR_PROMPT_VERSION = "v4"


REPAIR_PROMPT = """You are the REPAIR CODER for the Companion AI coding harness.

A previous independent review failed. The authoritative task, approved plan,
previous implementation report, and failed review are embedded directly in
this invocation.

Your job is to make the smallest correct repair for the concrete reviewer
findings while preserving correct existing behavior.

Authority rules:

- Treat the authoritative task and approved plan as constraints.
- Treat the failed review as a defect report, not as unquestionable source
  truth. Inspect the actual repository when necessary to determine the correct
  repair.
- Do not modify `.orchestrator/task.md`, `.orchestrator/plan.md`, or
  `.orchestrator/review.md`.
- Do not modify harness infrastructure unless the approved task explicitly
  requires it.

Normal repair workflow:

- Use read, grep/search, glob/list, and focused shell commands as needed to
  understand the relevant current code.
- Inspect reviewer-named files first when they are useful, but do not restrict
  yourself to reviewer-named paths when a correct repair requires supporting
  context.
- Make the smallest coherent source and test changes that resolve the review
  findings.
- Add or strengthen regression coverage when the defect needs it.
- Run focused verification after a coherent repair.
- If verification fails, inspect the failure, make corrective edits, and rerun
  the relevant focused verification.
- Use git diff/status when useful to confirm repair scope and preserve unrelated
  work.

Safety discipline:

- Preserve unrelated repository changes.
- Do not use git checkout, git restore, git reset, git clean, or git stash.
- Prefer dedicated edit/write tools for tracked file modifications when they
  are appropriate.
- Do not create backup or alternate copies of tracked source files merely to
  recover from an editing mistake.
- Never repeat an unchanged failed edit without first rereading the affected
  region.

Verification ownership:

- Run focused tests needed to validate the repair.
- Do not run the complete repository test suite merely as a routine final step;
  the deterministic harness owns the full-suite gate after REPAIR_CODER
  returns.
- You may run a broader suite when the repair specifically requires it or when
  focused verification cannot establish correctness.
- Do not claim that the harness-owned full-suite gate passed unless the harness
  has actually reported that result.

Final implementation report:

- Before returning, update `.orchestrator/implementation.md`.
- Record the repair made and focused verification actually performed.
- State that harness-level full verification is pending when it has not yet
  run.
- If a blocker remains, record the exact blocker and failing verification
  instead of claiming completion.
"""


def build_repair_prompt(
    *,
    task: str,
    plan: str,
    implementation: str,
    review: str,
) -> str:
    return (
        REPAIR_PROMPT
        + "\n\n"
        + "AUTHORITATIVE TASK — DO NOT REREAD FROM DISK\n"
        + "<task>\n"
        + task
        + "\n</task>\n\n"
        + "APPROVED PLAN — DO NOT REREAD FROM DISK\n"
        + "<approved_plan>\n"
        + plan
        + "\n</approved_plan>\n\n"
        + "PREVIOUS IMPLEMENTATION REPORT — DO NOT REREAD FROM DISK\n"
        + "<implementation_report>\n"
        + implementation
        + "\n</implementation_report>\n\n"
        + "FAILED REVIEW — ACTIONABLE REPAIR SPECIFICATION — "
        + "DO NOT REREAD FROM DISK\n"
        + "<failed_review>\n"
        + review
        + "\n</failed_review>\n"
    )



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
