from pathlib import Path

from harness.agents import CODER_PROMPT, REPAIR_PROMPT


ROOT = Path(__file__).resolve().parents[1]


REQUIRED_CHECKPOINT_RULES = [
    "Treat `.orchestrator/implementation.md` as a durable progress checkpoint",
    "Update implementation.md promptly after each verification cycle.",
    "Record the exact test command and PASS/FAIL result.",
    "Checkpoint failures before substantial corrective work when practical.",
    "Update implementation.md before beginning another verification cycle when",
    "Keep the checkpoint concise and do not reread it during the same session.",
    "Before finishing successfully, ensure implementation.md contains the final",
]


def assert_checkpoint_contract(text: str) -> None:
    for rule in REQUIRED_CHECKPOINT_RULES:
        assert rule in text, (
            f"missing checkpoint rule: {rule}"
        )

    # The old absolute sequencing requirement must stay gone.
    assert "After EVERY test command" not in text
    assert (
        "before performing any further read, edit, or test"
        not in text
    )


def test_harness_coder_prompt_has_checkpoint_contract():
    assert_checkpoint_contract(CODER_PROMPT)


def test_harness_repair_prompt_has_checkpoint_contract():
    assert_checkpoint_contract(REPAIR_PROMPT)


def test_opencode_coder_agent_has_checkpoint_contract():
    text = (
        ROOT / ".opencode" / "agents" / "coder.md"
    ).read_text(encoding="utf-8")

    assert_checkpoint_contract(text)


def test_opencode_repair_agent_has_checkpoint_contract():
    text = (
        ROOT / ".opencode" / "agents" / "repair-coder.md"
    ).read_text(encoding="utf-8")

    assert_checkpoint_contract(text)
