from pathlib import Path

from harness.agents import (
    REPAIR_PROMPT,
    REPAIR_PROMPT_VERSION,
    build_repair_prompt,
)


ROOT = Path(__file__).resolve().parents[1]


def test_repair_prompt_v4_restores_normal_coding_workflow():
    assert REPAIR_PROMPT_VERSION == "v4"

    value = " ".join(
        REPAIR_PROMPT.split()
    )

    required = (
        "Use read, grep/search, glob/list",
        "Make the smallest coherent source and test changes",
        "Run focused verification",
        "inspect the failure",
        "deterministic harness owns the full-suite gate",
    )

    for phrase in required:
        assert " ".join(
            phrase.split()
        ) in value

    forbidden = (
        "This role is a MUTATION PHASE.",
        "read and grep are unavailable",
        "first mutation must",
        "reviewer-targeted source or test file",
    )

    for phrase in forbidden:
        assert phrase not in value


def test_build_repair_prompt_still_embeds_all_authoritative_context():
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

    assert "<task>" in prompt
    assert "<approved_plan>" in prompt
    assert "<implementation_report>" in prompt
    assert "<failed_review>" in prompt


def test_repair_agent_permissions_allow_inspection_and_verification():
    text = (
        ROOT
        / ".opencode"
        / "agents"
        / "repair-coder.md"
    ).read_text(encoding="utf-8")

    for permission in (
        "read: allow",
        "glob: allow",
        "grep: allow",
        "edit: allow",
    ):
        assert permission in text

    assert "  bash:\n" in text
    assert '    "*": allow\n' in text
