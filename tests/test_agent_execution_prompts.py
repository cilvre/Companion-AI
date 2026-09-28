from pathlib import Path

from harness.agents import CODER_PROMPT, REPAIR_PROMPT


ROOT = Path(__file__).resolve().parents[1]


NORMAL_WORKFLOW_RULES = (
    "read, grep/search, glob/list",
    "focused verification",
    "inspect the failure",
    "git checkout, git restore, git reset, git clean, or git stash",
    "deterministic harness owns the full-suite gate",
)


def normalized(text: str) -> str:
    return " ".join(text.split())


def assert_normal_workflow(text: str) -> None:
    value = normalized(text)

    for rule in NORMAL_WORKFLOW_RULES:
        assert normalized(rule) in value


def test_harness_coder_prompt_uses_normal_coding_workflow():
    assert_normal_workflow(CODER_PROMPT)


def test_harness_repair_prompt_uses_normal_coding_workflow():
    assert_normal_workflow(REPAIR_PROMPT)


def test_opencode_coder_agent_exposes_normal_tools():
    text = (
        ROOT
        / ".opencode"
        / "agents"
        / "coder.md"
    ).read_text(encoding="utf-8")

    for rule in (
        "read: allow",
        "glob: allow",
        "grep: allow",
        "edit: allow",
    ):
        assert rule in text

    assert "  bash:\n" in text
    assert '    "*": allow\n' in text


def test_opencode_repair_agent_exposes_normal_tools():
    text = (
        ROOT
        / ".opencode"
        / "agents"
        / "repair-coder.md"
    ).read_text(encoding="utf-8")

    for rule in (
        "read: allow",
        "glob: allow",
        "grep: allow",
        "edit: allow",
    ):
        assert rule in text

    assert "  bash:\n" in text
    assert '    "*": allow\n' in text


def test_legacy_mutation_phase_rules_are_absent_from_prompts():
    combined = "\n".join(
        (
            CODER_PROMPT,
            REPAIR_PROMPT,
            (
                ROOT
                / ".opencode"
                / "agents"
                / "coder.md"
            ).read_text(encoding="utf-8"),
            (
                ROOT
                / ".opencode"
                / "agents"
                / "repair-coder.md"
            ).read_text(encoding="utf-8"),
        )
    )

    forbidden = (
        "This role is a MUTATION PHASE.",
        "read and grep are unavailable to this role.",
        "Begin with edit/write/patch against a reviewer-targeted",
        "The first mutation must repair reviewer-targeted",
        "After at most 10 exploratory tool calls",
    )

    for phrase in forbidden:
        assert phrase not in combined
