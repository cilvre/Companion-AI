from pathlib import Path

import pytest

from harness.agents import (
    REPAIR_PROMPT,
    REPAIR_PROMPT_VERSION,
    build_repair_prompt,
)
from harness.backends.opencode import (
    OpenCodeEventParser,
    OpenCodePolicyViolation,
    append_repair_target_context,
    repair_target_paths_from_prompt,
)


ROOT = Path(__file__).resolve().parents[1]


def test_repair_prompt_v3b_is_snapshot_driven_mutation_phase():
    assert REPAIR_PROMPT_VERSION == "v3b"

    normalized = " ".join(
        REPAIR_PROMPT.split()
    )

    required = (
        "This role is a MUTATION PHASE.",
        "current contents of the reviewer-targeted files are embedded",
        "read and grep are unavailable to this role.",
        "Begin with edit/write/patch against a reviewer-targeted source or test file.",
        "The first mutation must repair reviewer-targeted source or test behavior.",
        "Do not use `.orchestrator/implementation.md` as the first mutation.",
        "The harness test gate runs after REPAIR_CODER returns.",
    )

    for phrase in required:
        assert " ".join(
            phrase.split()
        ) in normalized


def test_repair_agent_v3b_permissions():
    text = (
        ROOT
        / ".opencode"
        / "agents"
        / "repair-coder.md"
    ).read_text(
        encoding="utf-8"
    )

    for permission in (
        "read: deny",
        "grep: deny",
        "edit: allow",
        "glob: deny",
        "list: deny",
        "bash: deny",
    ):
        assert permission in text


def test_repair_target_context_uses_only_review_named_files(
    tmp_path: Path,
):
    harness = tmp_path / "harness"
    tests = tmp_path / "tests"
    orchestrator = tmp_path / ".orchestrator"

    harness.mkdir()
    tests.mkdir()
    orchestrator.mkdir()

    (harness / "cli.py").write_text(
        "CLI_SENTINEL\n",
        encoding="utf-8",
    )

    (
        tests
        / "test_show_effective_config.py"
    ).write_text(
        "TEST_SENTINEL\n",
        encoding="utf-8",
    )

    (
        orchestrator
        / "implementation.md"
    ).write_text(
        "CHECKPOINT_SENTINEL\n",
        encoding="utf-8",
    )

    prompt = build_repair_prompt(
        task="task",
        plan="plan",
        implementation="implementation",
        review=(
            "Fix `harness/cli.py` and "
            "`tests/test_show_effective_config.py`. "
            "The symbol `config.orchestrator_dir` "
            "is relevant. Do not use "
            "`.orchestrator/implementation.md` "
            "as source evidence."
        ),
    )

    paths = repair_target_paths_from_prompt(
        prompt,
        tmp_path,
    )

    assert paths == (
        "harness/cli.py",
        "tests/test_show_effective_config.py",
    )

    effective, included = (
        append_repair_target_context(
            prompt,
            tmp_path,
        )
    )

    assert included == paths
    assert "CLI_SENTINEL" in effective
    assert "TEST_SENTINEL" in effective
    assert "CHECKPOINT_SENTINEL" not in effective


def test_repair_first_mutation_must_hit_reviewer_target(
    tmp_path: Path,
):
    parser = OpenCodeEventParser(
        role="REPAIR_CODER",
        root=tmp_path,
        repair_target_paths={
            "harness/cli.py",
            "tests/test_show_effective_config.py",
        },
    )

    guard = parser._progress_guard

    assert guard is not None

    with pytest.raises(
        OpenCodePolicyViolation,
        match="outside reviewer targets",
    ):
        guard.observe(
            "edit",
            {
                "input": {
                    "filePath": (
                        ".orchestrator/"
                        "implementation.md"
                    )
                }
            },
        )


def test_repair_target_mutation_starts_implementation(
    tmp_path: Path,
):
    parser = OpenCodeEventParser(
        role="REPAIR_CODER",
        root=tmp_path,
        repair_target_paths={
            "harness/cli.py",
            "tests/test_show_effective_config.py",
        },
    )

    guard = parser._progress_guard

    assert guard is not None

    guard.observe(
        "edit",
        {
            "input": {
                "filePath": "harness/cli.py",
            }
        },
    )

    assert guard.implementation_started is True

    guard.observe(
        "edit",
        {
            "input": {
                "filePath": (
                    ".orchestrator/"
                    "implementation.md"
                )
            }
        },
    )
