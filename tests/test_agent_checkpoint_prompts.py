from pathlib import Path

from harness.agents import CODER_PROMPT, REPAIR_PROMPT


ROOT = Path(__file__).resolve().parents[1]


REQUIRED_CODER_CHECKPOINT_RULES = [
    "Treat `.orchestrator/implementation.md` as a durable progress checkpoint",
    "Update implementation.md promptly after each verification cycle.",
    "Record the exact test command and PASS/FAIL result.",
    "Checkpoint failures before substantial corrective work when practical.",
    "Update implementation.md before beginning another verification cycle when",
    "Keep the checkpoint concise and do not reread it during the same session.",
    "Before finishing successfully, ensure implementation.md contains the final",
]


REQUIRED_REPAIR_CHECKPOINT_RULES = [
    "Treat `.orchestrator/implementation.md` as a durable repair checkpoint.",
    "Update it after the first reviewer-targeted source/test mutation succeeds.",
    "Record what changed and which files changed.",
    "Record verification as pending for the harness-owned test gate.",
    "Do not invent or claim test results that were not run by this role.",
    "Keep the checkpoint concise and do not reread it during the same session.",
    "Before finishing, ensure implementation.md contains the final repair summary",
]


def assert_rules(text: str, rules) -> None:
    for rule in rules:
        assert rule in text, (
            f"missing checkpoint rule: {rule}"
        )

    assert "After EVERY test command" not in text
    assert (
        "before performing any further read, edit, or test"
        not in text
    )


def test_harness_coder_prompt_has_checkpoint_contract():
    assert_rules(
        CODER_PROMPT,
        REQUIRED_CODER_CHECKPOINT_RULES,
    )


def test_harness_repair_prompt_has_checkpoint_contract():
    assert_rules(
        REPAIR_PROMPT,
        REQUIRED_REPAIR_CHECKPOINT_RULES,
    )


def test_opencode_coder_agent_has_checkpoint_contract():
    text = (
        ROOT / ".opencode" / "agents" / "coder.md"
    ).read_text(encoding="utf-8")

    assert_rules(
        text,
        REQUIRED_CODER_CHECKPOINT_RULES,
    )


def test_opencode_repair_agent_has_checkpoint_contract():
    text = (
        ROOT / ".opencode" / "agents" / "repair-coder.md"
    ).read_text(encoding="utf-8")

    assert_rules(
        text,
        REQUIRED_REPAIR_CHECKPOINT_RULES,
    )
