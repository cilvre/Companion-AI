from pathlib import Path

from harness.agents import CODER_PROMPT, REPAIR_PROMPT


ROOT = Path(__file__).resolve().parents[1]


REQUIRED_CODER_EXECUTION_RULES = (
    "Execution discipline:",
    "Treat the authoritative task and approved plan as constraints.",
    "Prefer dedicated OpenCode file tools",
    "Do not use shell mutation commands",
    "Do not use git checkout, git restore, git reset, git clean, or git stash",
    "Do not create backup, scratch, temporary, or alternate copies",
    "Before editing a region, inspect its current contents.",
    "Never repeat the same failed edit unchanged.",
    "After a second failed edit attempt on the same region",
    "Prefer the smallest coherent change",
    "Run focused verification after a coherent implementation change",
    "If the same focused failure remains after two corrective cycles",
    "Never claim successful completion while a required focused or full test is failing.",
)


REQUIRED_REPAIR_EXECUTION_RULES = (
    "Execution discipline:",
    "Treat the authoritative task and approved plan as constraints.",
    "Prefer the smallest coherent source/test mutation",
    "Use edit/write/patch for repository modification.",
    "Do not use read or grep in this role.",
    "Do not run tests or perform repository exploration.",
    "Never repeat the same failed edit unchanged.",
    "The harness owns verification after REPAIR_CODER returns.",
    "return control to the harness",
)


def assert_contract(
    text: str,
    rules,
) -> None:
    normalized_text = " ".join(
        text.split()
    )

    for rule in rules:
        normalized_rule = " ".join(
            rule.split()
        )

        assert normalized_rule in normalized_text, (
            f"missing execution rule: {rule}"
        )


def test_harness_coder_prompt_has_execution_contract():
    assert_contract(
        CODER_PROMPT,
        REQUIRED_CODER_EXECUTION_RULES,
    )


def test_harness_repair_prompt_has_execution_contract():
    assert_contract(
        REPAIR_PROMPT,
        REQUIRED_REPAIR_EXECUTION_RULES,
    )


def test_opencode_coder_agent_has_execution_contract():
    text = (
        ROOT
        / ".opencode"
        / "agents"
        / "coder.md"
    ).read_text(
        encoding="utf-8"
    )

    assert_contract(
        text,
        REQUIRED_CODER_EXECUTION_RULES,
    )


def test_opencode_repair_agent_has_execution_contract():
    text = (
        ROOT
        / ".opencode"
        / "agents"
        / "repair-coder.md"
    ).read_text(
        encoding="utf-8"
    )

    assert_contract(
        text,
        REQUIRED_REPAIR_EXECUTION_RULES,
    )
