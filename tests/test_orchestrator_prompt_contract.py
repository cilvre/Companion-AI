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
        "preserve the task's distinctions, qualifiers, and enumerated cases faithfully",
        "keep actors and subjects precise",
        "do not substitute invented behavioral examples unless behavioral evaluation is explicitly required",
        "do not mark acceptance criteria, tests, implementation steps, or behavior as passed, complete, or verified before implementation and verification occur",
        "prefer stable structural references such as section names, functions, symbols, and nearby text over source line numbers",
    )

    for source in sources:
        for phrase in required:
            assert phrase in source
