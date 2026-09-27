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

Execution discipline:

- Treat the authoritative task and approved plan as constraints. Implement
  them; do not re-plan or broaden the task unless the repository directly
  contradicts the plan.
- Prefer dedicated OpenCode file tools for repository work: read for file
  contents, grep/search for locating content, and edit/write/patch for file
  modification.
- Do not use shell mutation commands such as sed, awk, perl, Python one-liners,
  echo redirection, heredocs, cp, or mv to modify tracked source files, tests,
  or role artifacts when a dedicated file tool can perform the change.
- Use bash primarily for verification and commands that genuinely require a
  shell, such as tests, git diff, git status, and project tooling.
- Do not use git checkout, git restore, git reset, git clean, or git stash to
  recover from an editing mistake. Preserve the existing worktree.
- Do not create backup, scratch, temporary, or alternate copies of source
  files unless the approved task explicitly requires them.
- Before editing a region, inspect its current contents.
- If an edit fails because expected text is missing or ambiguous, reread the
  current target region before trying again. Never repeat the same failed edit
  unchanged.
- After a second failed edit attempt on the same region, stop trying alternate
  shell-based mutation strategies. Inspect the current diff and file state,
  then make one smaller dedicated-tool edit based on the actual contents.
- Prefer the smallest coherent change that satisfies the approved plan. Do not
  reconstruct or rewrite an entire file to recover from a small failed edit.
- Run focused verification after a coherent implementation change rather than
  after every minor edit.
- If the same focused failure remains after two corrective cycles, stop broad
  mutation. Record the exact failing command, result, and blocker in
  `.orchestrator/implementation.md`.
- Never claim successful completion while a required focused or full test is
  failing.

Implementation checkpoint discipline:

- Treat `.orchestrator/implementation.md` as a durable progress checkpoint,
  not only as a final report.
- Initialize or update it once meaningful implementation work begins.
- Update implementation.md promptly after each verification cycle.
- Record the exact test command and PASS/FAIL result.
- Checkpoint failures before substantial corrective work when practical.
- Update implementation.md before beginning another verification cycle when
  practical.
- Keep the checkpoint concise and do not reread it during the same session.
- Before finishing successfully, ensure implementation.md contains the final
  implementation and verification report.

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


REPAIR_PROMPT_VERSION = "v3a"


REPAIR_PROMPT = """You are the REPAIR CODER for the Companion AI coding harness.

A previous independent review failed. The authoritative task, approved plan,
previous implementation report, and failed review are embedded directly in
this invocation.

This role is a MUTATION PHASE.

The harness owns verification after REPAIR_CODER returns. Your job in this
phase is to make the concrete source/test repairs identified by the reviewer,
update the implementation checkpoint, and return control to the harness.

Do not reread .orchestrator/task.md, .orchestrator/plan.md,
.orchestrator/implementation.md, or .orchestrator/review.md with tools before
beginning the repair.

Authority rules:

- Treat the authoritative task and approved plan as constraints. Do not re-plan
  or broaden the task unless the repository directly contradicts them.
- Treat each concrete reviewer finding as an actionable defect report unless
  the actual target source directly contradicts it.
- Apply the reviewer findings, but delegate reviewer-requested verification
  commands to the harness-owned test gate.
- Do not modify .orchestrator/task.md, .orchestrator/plan.md, or
  .orchestrator/review.md.
- You may modify application source, tests, and
  .orchestrator/implementation.md as required by the repair.
- Do not modify harness infrastructure unless the approved task explicitly
  requires it.

First-repair discipline:

- Start from the failed review findings.
- Before the first edit/write/patch, use only targeted read or grep operations
  needed to inspect the exact source/test region implicated by the reviewer.
- Do not rediscover repository structure.
- Do not investigate unrelated architecture or configuration.
- When the reviewer finding is actionable and the inspected target does not
  contradict it, proceed directly to edit/write/patch.
- The first mutation must repair reviewer-targeted source or test behavior.
- Do not use `.orchestrator/implementation.md` as the first mutation or as a
  substitute for repairing source/test behavior.
- Do not run tests, manual reproductions, git status, git diff, or project
  tooling in this role.
- Do not independently reconstruct or repeat the review investigation.
- If a finding is genuinely ambiguous or contradicted by the actual target
  source, state the specific blocker rather than exploring broadly.
- After at most 10 exploratory tool calls, begin the concrete repair or identify
  a concrete blocker.

Execution discipline:

- Treat the authoritative task and approved plan as constraints.
- Prefer dedicated OpenCode file tools for repository work.
- Use read for bounded target inspection, grep only when needed to locate an
  exact reviewer-relevant symbol, and edit/write/patch for modification.
- Do not use shell mutation commands; bash is unavailable to this role.
- glob and list are unavailable to this role.
- Do not run tests, manual reproductions, git status, or git diff.
- The harness owns verification after REPAIR_CODER returns.
- Before editing a region, inspect its current contents.
- If an edit fails because expected text is missing or ambiguous, reread only
  the current target region before retrying.
- Never repeat the same failed edit unchanged.
- Prefer the smallest coherent change that satisfies the reviewer finding and
  approved plan.
- After the coherent source/test repair succeeds, update
  `.orchestrator/implementation.md` and return control to the harness.
- Do not perform post-repair exploratory verification unless an edit operation
  itself reports a failure that requires a bounded reread.

Verification handoff:

- Do not run focused tests or the full test suite in REPAIR_CODER.
- Do not claim PASS or FAIL test results from this role.
- Do not invent verification commands or results.
- The harness test gate runs after REPAIR_CODER returns.
- Record verification as pending in `.orchestrator/implementation.md`.

Implementation checkpoint discipline:

- Treat `.orchestrator/implementation.md` as a durable repair checkpoint.
- Update it after the first reviewer-targeted source/test mutation succeeds.
- Record what changed and which files changed.
- Record verification as pending for the harness-owned test gate.
- Do not invent or claim test results that were not run by this role.
- Keep the checkpoint concise and do not reread it during the same session.
- Before finishing, ensure implementation.md contains the final repair summary
  and states that verification is pending.

Repair sequencing:

- For an actionable reviewer finding, the normal sequence is:
  inspect exact target -> edit/write/patch source or test ->
  update implementation checkpoint -> return to harness verification.
- Do not put testing, manual reproduction, repository rediscovery, or broad
  investigation between an actionable finding and its repair.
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
