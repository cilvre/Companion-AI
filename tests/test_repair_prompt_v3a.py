from pathlib import Path

from harness.agents import (
    REPAIR_PROMPT,
    REPAIR_PROMPT_VERSION,
    build_repair_prompt,
)


ROOT = Path(__file__).resolve().parents[1]


def test_repair_prompt_v3a_is_mutation_phase():
    assert REPAIR_PROMPT_VERSION == "v3a"

    normalized = " ".join(
        REPAIR_PROMPT.split()
    )

    required = (
        "This role is a MUTATION PHASE.",
        "The harness owns verification after REPAIR_CODER returns.",
        "The first mutation must repair reviewer-targeted source or test behavior.",
        "Do not use `.orchestrator/implementation.md` as the first mutation",
        "Do not run tests, manual reproductions, git status, git diff, or project tooling",
        "After at most 10 exploratory tool calls",
        "inspect exact target -> edit/write/patch source or test -> update implementation checkpoint -> return to harness verification.",
    )

    for phrase in required:
        assert " ".join(
            phrase.split()
        ) in normalized

    assert (
        "Run focused verification after a coherent implementation change"
        not in REPAIR_PROMPT
    )

    assert (
        "Record the exact test command and PASS/FAIL result."
        not in REPAIR_PROMPT
    )


def test_build_repair_prompt_embeds_repair_context():
    prompt = build_repair_prompt(
        task="TASK_SENTINEL",
        plan="PLAN_SENTINEL",
        implementation="IMPLEMENTATION_SENTINEL",
        review="REVIEW_SENTINEL",
    )

    for value in (
        "TASK_SENTINEL",
        "PLAN_SENTINEL",
        "IMPLEMENTATION_SENTINEL",
        "REVIEW_SENTINEL",
    ):
        assert prompt.count(value) == 1

    assert (
        "AUTHORITATIVE TASK — DO NOT REREAD FROM DISK"
        in prompt
    )

    assert (
        "APPROVED PLAN — DO NOT REREAD FROM DISK"
        in prompt
    )

    assert (
        "PREVIOUS IMPLEMENTATION REPORT — "
        "DO NOT REREAD FROM DISK"
        in prompt
    )

    assert (
        "FAILED REVIEW — ACTIONABLE REPAIR SPECIFICATION — "
        "DO NOT REREAD FROM DISK"
        in prompt
    )


def test_repair_agent_v3a_permissions_and_handoff():
    text = (
        ROOT
        / ".opencode"
        / "agents"
        / "repair-coder.md"
    ).read_text(
        encoding="utf-8"
    )

    required_permissions = (
        "read: allow",
        "grep: allow",
        "edit: allow",
        "glob: deny",
        "list: deny",
        "bash: deny",
        "task: deny",
        "todowrite: deny",
        "lsp: deny",
        "skill: deny",
        "question: deny",
    )

    for permission in required_permissions:
        assert permission in text

    normalized = " ".join(
        text.split()
    )

    required_contract = (
        "This role is a MUTATION PHASE.",
        "The harness owns verification after REPAIR_CODER returns.",
        "The first mutation must repair reviewer-targeted source or test behavior.",
        "Do not use `.orchestrator/implementation.md` as the first mutation",
        "Do not run tests, manual reproductions, git status, git diff, or project tooling",
        "Do not spend more than 10 exploratory tool calls",
        "return to harness verification.",
    )

    for phrase in required_contract:
        assert " ".join(
            phrase.split()
        ) in normalized

    assert (
        "Run focused verification after a coherent implementation change"
        not in text
    )

    assert (
        "Record the exact test command and PASS/FAIL result."
        not in text
    )
