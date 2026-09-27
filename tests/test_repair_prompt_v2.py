from pathlib import Path

from harness.agents import (
    REPAIR_PROMPT,
    REPAIR_PROMPT_VERSION,
    build_repair_prompt,
)


ROOT = Path(__file__).resolve().parents[1]


def test_repair_prompt_v2_prioritizes_first_mutation():
    assert REPAIR_PROMPT_VERSION == "v2"

    required = (
        "Treat a concrete reviewer finding as an actionable defect report",
        "Do not merely analyze, re-review, or reproduce the defect.",
        "make the repair before running tests, manual",
        "Do not rerun a reviewer-reported failing command before the first mutation",
        "After at most 10 exploratory tool calls",
        "inspect the exact target -> edit/write/patch -> focused verification",
    )

    normalized = " ".join(
        REPAIR_PROMPT.split()
    )

    for phrase in required:
        assert phrase in normalized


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


def test_repair_agent_has_v2_sequencing():
    text = (
        ROOT
        / ".opencode"
        / "agents"
        / "repair-coder.md"
    ).read_text(
        encoding="utf-8"
    )

    required = (
        "Do not merely analyze, re-review, or reproduce the defect.",
        "make the repair before running tests, manual reproductions,",
        "Do not rerun a reviewer-reported failing command before the first mutation",
        "Do not spend more than 10 exploratory tool calls",
        "inspect the exact target -> edit/write/patch -> focused verification",
    )

    normalized = " ".join(
        text.split()
    )

    for phrase in required:
        assert phrase in normalized
