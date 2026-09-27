import json

import pytest

from harness.backends.opencode import (
    OpenCodeEventParser,
    OpenCodePolicyViolation,
)


def tool_event(call_id, tool, inputs):
    return json.dumps(
        {
            "type": "tool_use",
            "part": {
                "tool": tool,
                "callID": call_id,
                "state": {
                    "status": "completed",
                    "input": inputs,
                },
            },
        }
    )


def test_coder_rejects_repeated_unchanged_read(tmp_path):
    app = tmp_path / "app"
    app.mkdir()

    target = app / "memory.py"
    target.write_text(
        "value = 1\n",
        encoding="utf-8",
    )

    parser = OpenCodeEventParser(
        role="CODER",
        root=tmp_path,
    )

    first = tool_event(
        "read-1",
        "read",
        {
            "filePath": "app/memory.py",
            "offset": 0,
            "limit": 160,
        },
    )

    second = tool_event(
        "read-2",
        "read",
        {
            "filePath": "app/memory.py",
            "offset": 0,
            "limit": 160,
        },
    )

    parser.parse(first)

    with pytest.raises(
        OpenCodePolicyViolation,
        match="repeated unchanged read",
    ):
        parser.parse(second)


def test_coder_allows_different_read_slice(tmp_path):
    app = tmp_path / "app"
    app.mkdir()

    target = app / "memory.py"
    target.write_text(
        "\n".join(
            f"line {n}"
            for n in range(400)
        ),
        encoding="utf-8",
    )

    parser = OpenCodeEventParser(
        role="CODER",
        root=tmp_path,
    )

    parser.parse(
        tool_event(
            "read-1",
            "read",
            {
                "filePath": "app/memory.py",
                "offset": 0,
                "limit": 160,
            },
        )
    )

    parser.parse(
        tool_event(
            "read-2",
            "read",
            {
                "filePath": "app/memory.py",
                "offset": 160,
                "limit": 160,
            },
        )
    )


def test_coder_rejects_eleventh_exploration_call(
    tmp_path,
):
    parser = OpenCodeEventParser(
        role="CODER",
        root=tmp_path,
    )

    for index in range(10):
        parser.parse(
            tool_event(
                f"grep-{index}",
                "grep",
                {
                    "pattern": f"symbol-{index}",
                },
            )
        )

    with pytest.raises(
        OpenCodePolicyViolation,
        match="exploration budget exceeded",
    ) as caught:
        parser.parse(
            tool_event(
                "grep-10",
                "grep",
                {
                    "pattern": "one-too-many",
                },
            )
        )

    violation = caught.value

    assert violation.violating_tool == "grep"
    assert (
        violation.violating_tool_summary
        == "one-too-many"
    )
    assert parser.tool_calls == 11


def test_edit_ends_initial_exploration_budget(
    tmp_path,
):
    parser = OpenCodeEventParser(
        role="CODER",
        root=tmp_path,
    )

    for index in range(10):
        parser.parse(
            tool_event(
                f"grep-{index}",
                "grep",
                {
                    "pattern": f"symbol-{index}",
                },
            )
        )

    parser.parse(
        tool_event(
            "edit-1",
            "edit",
            {
                "filePath": "app/memory.py",
            },
        )
    )

    for index in range(10, 20):
        parser.parse(
            tool_event(
                f"grep-{index}",
                "grep",
                {
                    "pattern": f"symbol-{index}",
                },
            )
        )


@pytest.mark.parametrize(
    "command",
    [
        "pytest -q",
        "PYTHONPATH=. pytest -q",
        "python -m pytest -q",
        "python3 -m pytest tests/",
        "python -m unittest tests.test_memory",
        "python3 -m unittest tests.test_memory",
    ],
)
def test_checkpoint_warning_after_test_command(
    tmp_path,
    command,
):
    parser = OpenCodeEventParser(
        role="CODER",
        root=tmp_path,
    )

    parser.parse(
        tool_event(
            "test-1",
            "bash",
            {"command": command},
        )
    )

    warning = parser.parse(
        tool_event(
            "read-1",
            "read",
            {"filePath": "app/example.py"},
        )
    )

    assert "checkpoint_warning" in warning
    assert (
        parser._checkpoint_guard.checkpoint_misses
        == 1
    )


@pytest.mark.parametrize(
    "checkpoint_tool",
    [
        "write",
        "edit",
        "patch",
    ],
)
def test_checkpoint_update_allows_more_work(
    tmp_path,
    checkpoint_tool,
):
    orch = tmp_path / ".orchestrator"
    orch.mkdir()

    implementation = orch / "implementation.md"
    implementation.write_text(
        "before\n",
        encoding="utf-8",
    )

    parser = OpenCodeEventParser(
        role="CODER",
        root=tmp_path,
    )

    parser.parse(
        tool_event(
            "test-1",
            "bash",
            {"command": "pytest -q"},
        )
    )

    implementation.write_text(
        "after test: PASS\n",
        encoding="utf-8",
    )

    result = parser.parse(
        tool_event(
            "checkpoint-1",
            checkpoint_tool,
            {
                "filePath":
                    ".orchestrator/implementation.md"
            },
        )
    )

    assert "checkpoint_warning" not in result

    parser.parse(
        tool_event(
            "read-1",
            "read",
            {"filePath": "app/example.py"},
        )
    )

    assert parser.assert_policy_complete() is None
    assert (
        parser._checkpoint_guard.checkpoint_misses
        == 0
    )


def test_source_edit_records_one_miss_and_continues(
    tmp_path,
):
    parser = OpenCodeEventParser(
        role="CODER",
        root=tmp_path,
    )

    parser.parse(
        tool_event(
            "test-1",
            "bash",
            {"command": "pytest -q"},
        )
    )

    first = parser.parse(
        tool_event(
            "edit-1",
            "edit",
            {"filePath": "app/memory.py"},
        )
    )

    second = parser.parse(
        tool_event(
            "edit-2",
            "edit",
            {"filePath": "app/prompt.py"},
        )
    )

    assert "checkpoint_warning" in first
    assert "checkpoint_warning" not in second
    assert (
        parser._checkpoint_guard.checkpoint_misses
        == 1
    )


def test_bookkeeping_records_one_miss_and_continues(
    tmp_path,
):
    parser = OpenCodeEventParser(
        role="CODER",
        root=tmp_path,
    )

    parser.parse(
        tool_event(
            "test-1",
            "bash",
            {"command": "pytest -q"},
        )
    )

    warning = parser.parse(
        tool_event(
            "todo-1",
            "todowrite",
            {},
        )
    )

    assert "checkpoint_warning" in warning
    assert (
        parser._checkpoint_guard.checkpoint_misses
        == 1
    )


def test_second_test_starts_new_checkpoint_cycle(
    tmp_path,
):
    parser = OpenCodeEventParser(
        role="CODER",
        root=tmp_path,
    )

    parser.parse(
        tool_event(
            "test-1",
            "bash",
            {"command": "pytest tests/test_memory.py"},
        )
    )

    warning = parser.parse(
        tool_event(
            "test-2",
            "bash",
            {"command": "pytest -q"},
        )
    )

    assert "checkpoint_warning" in warning
    assert (
        parser._checkpoint_guard.checkpoint_misses
        == 1
    )

    # The second test established a fresh pending cycle.
    warning2 = parser.parse(
        tool_event(
            "edit-1",
            "edit",
            {"filePath": "app/memory.py"},
        )
    )

    assert "checkpoint_warning" in warning2
    assert (
        parser._checkpoint_guard.checkpoint_misses
        == 2
    )


def test_later_valid_checkpoint_clears_pending_state(
    tmp_path,
):
    orch = tmp_path / ".orchestrator"
    orch.mkdir()

    implementation = orch / "implementation.md"
    implementation.write_text(
        "before\n",
        encoding="utf-8",
    )

    parser = OpenCodeEventParser(
        role="CODER",
        root=tmp_path,
    )

    parser.parse(
        tool_event(
            "test-1",
            "bash",
            {"command": "pytest -q"},
        )
    )

    parser.parse(
        tool_event(
            "edit-1",
            "edit",
            {"filePath": "app/memory.py"},
        )
    )

    assert (
        parser._checkpoint_guard.checkpoint_misses
        == 1
    )

    implementation.write_text(
        "checkpoint after test\n",
        encoding="utf-8",
    )

    result = parser.parse(
        tool_event(
            "checkpoint-1",
            "edit",
            {
                "filePath":
                    ".orchestrator/implementation.md"
            },
        )
    )

    assert "checkpoint_warning" not in result
    assert parser.assert_policy_complete() is None
    assert (
        parser._checkpoint_guard.checkpoint_misses
        == 1
    )


def test_noop_checkpoint_warns_without_aborting(
    tmp_path,
):
    orch = tmp_path / ".orchestrator"
    orch.mkdir()

    implementation = orch / "implementation.md"
    implementation.write_text(
        "unchanged\n",
        encoding="utf-8",
    )

    parser = OpenCodeEventParser(
        role="CODER",
        root=tmp_path,
    )

    parser.parse(
        tool_event(
            "test-1",
            "bash",
            {"command": "pytest -q"},
        )
    )

    warning = parser.parse(
        tool_event(
            "checkpoint-1",
            "edit",
            {
                "filePath":
                    ".orchestrator/implementation.md"
            },
        )
    )

    assert "checkpoint_warning" in warning
    assert (
        parser._checkpoint_guard.checkpoint_required
        is True
    )
    assert (
        parser._checkpoint_guard.checkpoint_misses
        == 1
    )


def test_pending_checkpoint_warns_at_agent_end(
    tmp_path,
):
    parser = OpenCodeEventParser(
        role="CODER",
        root=tmp_path,
    )

    parser.parse(
        tool_event(
            "test-1",
            "bash",
            {"command": "pytest -q"},
        )
    )

    warning = parser.assert_policy_complete()

    assert "checkpoint_warning" in warning
    assert (
        parser._checkpoint_guard.checkpoint_misses
        == 1
    )


def test_repair_coder_uses_soft_checkpoint_policy(
    tmp_path,
):
    parser = OpenCodeEventParser(
        role="REPAIR_CODER",
        root=tmp_path,
    )

    parser.parse(
        tool_event(
            "test-1",
            "bash",
            {"command": "pytest -q"},
        )
    )

    warning = parser.parse(
        tool_event(
            "edit-1",
            "edit",
            {"filePath": "app/memory.py"},
        )
    )

    assert "checkpoint_warning" in warning
    assert (
        parser._checkpoint_guard.checkpoint_misses
        == 1
    )


def test_reviewer_is_not_subject_to_checkpoint_policy(
    tmp_path,
):
    parser = OpenCodeEventParser(
        role="REVIEWER",
        root=tmp_path,
    )

    parser.parse(
        tool_event(
            "test-1",
            "bash",
            {"command": "pytest -q"},
        )
    )

    result = parser.parse(
        tool_event(
            "read-1",
            "read",
            {"filePath": "app/memory.py"},
        )
    )

    assert "checkpoint_warning" not in result
    assert parser.assert_policy_complete() is None


def test_non_test_bash_does_not_start_checkpoint_cycle(
    tmp_path,
):
    parser = OpenCodeEventParser(
        role="CODER",
        root=tmp_path,
    )

    parser.parse(
        tool_event(
            "bash-1",
            "bash",
            {"command": "git status --short"},
        )
    )

    result = parser.parse(
        tool_event(
            "read-1",
            "read",
            {"filePath": "app/example.py"},
        )
    )

    assert "checkpoint_warning" not in result
    assert (
        parser._checkpoint_guard.checkpoint_misses
        == 0
    )
