from pathlib import Path

from harness.agents import REVIEWER_PROMPT


ROOT = Path(__file__).resolve().parents[1]

REQUIRED_REVIEWER_RULES = (
    "Required review sequence:",
    "Inspect the actual repository diff.",
    "Read the changed/relevant source and test sections directly.",
    "as a report of claims to verify against the repository.",
    "Run the focused verification required by the task or plan",
    "Run the complete test suite yourself.",
    "Compare every acceptance criterion against the actual implementation",
    "Treat `.orchestrator/implementation.md` as claims, not proof.",
    "Do not claim that a command was run unless you actually ran it.",
    "A passing test suite is necessary but is not by itself sufficient for PASS.",
    "Be skeptical, but do not invent defects",
    "You MUST write `.orchestrator/review.md` before finishing.",
    "Do not substitute final chat prose for the required review artifact.",
    "VERDICT: PASS",
    "VERDICT: FAIL",
    "Inspect the actual diff before reading implementation.md.",
)


def assert_reviewer_contract(text: str) -> None:
    normalized = " ".join(text.split())

    for rule in REQUIRED_REVIEWER_RULES:
        normalized_rule = " ".join(rule.split())
        assert normalized_rule in normalized, (
            f"missing reviewer rule: {rule}"
        )


def test_harness_reviewer_prompt_has_independent_review_contract():
    assert_reviewer_contract(REVIEWER_PROMPT)


def test_opencode_reviewer_agent_has_independent_review_contract():
    text = (
        ROOT / ".opencode" / "agents" / "reviewer.md"
    ).read_text(encoding="utf-8")

    assert_reviewer_contract(text)
