from pathlib import Path

from harness.agents import CODER_PROMPT, REPAIR_PROMPT


ROOT = Path(__file__).resolve().parents[1]


def normalized(text: str) -> str:
    return " ".join(text.split())


def assert_final_report_contract(text: str) -> None:
    value = normalized(text)

    required = (
        ".orchestrator/implementation.md",
        "focused verification",
        "full verification",
    )

    for phrase in required:
        assert normalized(phrase) in value

    forbidden = (
        "Update implementation.md promptly after each verification cycle.",
        "Checkpoint failures before substantial corrective work",
        "Update implementation.md before beginning another verification cycle",
    )

    for phrase in forbidden:
        assert normalized(phrase) not in value


def test_harness_coder_uses_final_report_not_checkpoint_cycles():
    assert_final_report_contract(CODER_PROMPT)


def test_harness_repair_uses_final_report_not_checkpoint_cycles():
    assert_final_report_contract(REPAIR_PROMPT)


def test_opencode_coder_uses_final_report_not_checkpoint_cycles():
    text = (
        ROOT
        / ".opencode"
        / "agents"
        / "coder.md"
    ).read_text(encoding="utf-8")

    assert_final_report_contract(text)


def test_opencode_repair_uses_final_report_not_checkpoint_cycles():
    text = (
        ROOT
        / ".opencode"
        / "agents"
        / "repair-coder.md"
    ).read_text(encoding="utf-8")

    assert_final_report_contract(text)
