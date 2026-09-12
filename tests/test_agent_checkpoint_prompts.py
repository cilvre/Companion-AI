from pathlib import Path

from harness.agents import CODER_PROMPT, REPAIR_PROMPT


ROOT = Path(__file__).resolve().parents[1]

REQUIRED_CHECKPOINT_RULES = (
    "Implementation checkpoint discipline:",
    "After EVERY test command",
    "before performing any further read, edit, or test",
    "If a test fails, checkpoint the failure before attempting the fix.",
    "Do not reread `.orchestrator/implementation.md`",
    "complete final",
)


def assert_checkpoint_contract(text: str) -> None:
    for rule in REQUIRED_CHECKPOINT_RULES:
        assert rule in text, f"missing checkpoint rule: {rule}"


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
