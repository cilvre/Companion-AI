from pathlib import Path

from harness.agents import ORCHESTRATOR_PROMPT


ROOT = Path(__file__).resolve().parents[1]
AGENT_PROMPT_PATH = ROOT / ".opencode" / "agents" / "orchestrator.md"


def _normalize(text: str) -> str:
    return " ".join(text.lower().split())


def test_orchestrator_planning_precision_contract():
    sources = (
        _normalize(ORCHESTRATOR_PROMPT),
        _normalize(AGENT_PROMPT_PATH.read_text(encoding="utf-8")),
    )

    required = (
        "preserve the task's distinctions, qualifiers, exceptions, and enumerated cases faithfully",
        "do not replace qualified requirements",
        "unless the task itself requires an absolute rule",
        "keep actors and subjects precise",
        "do not propose model-generation scenarios",
        "expected model responses",
        "behavioral sampling",
        "do not use checkmarks, pass/fail language",
        "state what must be verified instead",
        "never use source line numbers in plan.md",
    )

    for source in sources:
        for phrase in required:
            assert phrase in source
