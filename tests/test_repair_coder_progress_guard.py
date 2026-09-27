from pathlib import Path

import pytest

from harness.backends.opencode import (
    OpenCodeEventParser,
    OpenCodePolicyViolation,
)


def make_parser(
    tmp_path: Path,
    limit: int = 2,
) -> OpenCodeEventParser:
    return OpenCodeEventParser(
        role="REPAIR_CODER",
        root=tmp_path,
        max_coder_exploration_calls=limit,
    )


def test_repair_coder_has_progress_guard(
    tmp_path: Path,
):
    parser = make_parser(tmp_path)

    assert parser._progress_guard is not None


def test_repair_coder_exploration_budget_is_enforced(
    tmp_path: Path,
):
    parser = make_parser(
        tmp_path,
        limit=2,
    )

    guard = parser._progress_guard

    assert guard is not None

    guard.observe(
        "grep",
        {
            "input": {
                "pattern": "first",
            }
        },
    )

    guard.observe(
        "grep",
        {
            "input": {
                "pattern": "second",
            }
        },
    )

    with pytest.raises(
        OpenCodePolicyViolation,
        match="exploration budget exceeded",
    ):
        guard.observe(
            "grep",
            {
                "input": {
                    "pattern": "third",
                }
            },
        )


def test_repair_coder_budget_ends_after_mutation(
    tmp_path: Path,
):
    parser = make_parser(
        tmp_path,
        limit=2,
    )

    guard = parser._progress_guard

    assert guard is not None

    guard.observe(
        "grep",
        {
            "input": {
                "pattern": "before-edit",
            }
        },
    )

    guard.observe(
        "edit",
        {
            "input": {
                "filePath": "app/memory.py",
            }
        },
    )

    for index in range(20):
        guard.observe(
            "grep",
            {
                "input": {
                    "pattern": f"after-edit-{index}",
                }
            },
        )

    assert guard.implementation_started is True

def test_repair_coder_rejects_unrelated_first_mutation(
    tmp_path: Path,
):
    parser = OpenCodeEventParser(
        role="REPAIR_CODER",
        root=tmp_path,
        repair_target_paths={
            "harness/cli.py",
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
                    "filePath": "harness/config.py",
                }
            },
        )
