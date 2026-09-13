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
    ):
        parser.parse(
            tool_event(
                "grep-10",
                "grep",
                {
                    "pattern": "one-too-many",
                },
            )
        )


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
def test_checkpoint_required_after_test_command(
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

    with pytest.raises(
        OpenCodePolicyViolation,
        match="implementation checkpoint required",
    ):
        parser.parse(
            tool_event(
                "read-1",
                "read",
                {"filePath": "app/example.py"},
            )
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

    parser.parse(
        tool_event(
            "checkpoint-1",
            checkpoint_tool,
            {
                "filePath":
                    ".orchestrator/implementation.md"
            },
        )
    )

    parser.parse(
        tool_event(
            "read-1",
            "read",
            {"filePath": "app/example.py"},
        )
    )

    parser.assert_policy_complete()


def test_second_test_before_checkpoint_is_rejected(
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

    with pytest.raises(
        OpenCodePolicyViolation,
        match="implementation checkpoint required",
    ):
        parser.parse(
            tool_event(
                "test-2",
                "bash",
                {"command": "pytest -q"},
            )
        )


def test_source_edit_before_checkpoint_is_rejected(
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

    with pytest.raises(
        OpenCodePolicyViolation,
        match="implementation checkpoint required",
    ):
        parser.parse(
            tool_event(
                "edit-1",
                "edit",
                {"filePath": "app/memory.py"},
            )
        )


def test_bookkeeping_before_checkpoint_is_rejected(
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

    with pytest.raises(
        OpenCodePolicyViolation,
        match="implementation checkpoint required",
    ):
        parser.parse(
            tool_event(
                "todo-1",
                "todowrite",
                {},
            )
        )


def test_checkpoint_must_actually_change_report(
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

    with pytest.raises(
        OpenCodePolicyViolation,
        match="did not change",
    ):
        parser.parse(
            tool_event(
                "checkpoint-1",
                "write",
                {
                    "filePath":
                        ".orchestrator/implementation.md"
                },
            )
        )


def test_pending_checkpoint_rejected_at_agent_end(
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

    with pytest.raises(
        OpenCodePolicyViolation,
        match="before agent completion",
    ):
        parser.assert_policy_complete()


def test_repair_coder_uses_checkpoint_policy(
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

    with pytest.raises(
        OpenCodePolicyViolation,
        match="implementation checkpoint required",
    ):
        parser.parse(
            tool_event(
                "read-1",
                "read",
                {"filePath": "app/example.py"},
            )
        )


def test_reviewer_does_not_use_checkpoint_policy(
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

    parser.parse(
        tool_event(
            "read-1",
            "read",
            {"filePath": "app/example.py"},
        )
    )

    parser.assert_policy_complete()


def test_non_test_bash_does_not_require_checkpoint(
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
            {"command": "git diff --stat"},
        )
    )

    parser.parse(
        tool_event(
            "read-1",
            "read",
            {"filePath": "app/example.py"},
        )
    )

    parser.assert_policy_complete()


def test_checkpoint_between_each_test_allows_sequence(
    tmp_path,
):
    orch = tmp_path / ".orchestrator"
    orch.mkdir()

    implementation = orch / "implementation.md"
    implementation.write_text(
        "start\n",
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
            {
                "command":
                    "pytest tests/test_memory.py"
            },
        )
    )

    implementation.write_text(
        "focused: PASS\n",
        encoding="utf-8",
    )

    parser.parse(
        tool_event(
            "checkpoint-1",
            "write",
            {
                "filePath":
                    ".orchestrator/implementation.md"
            },
        )
    )

    parser.parse(
        tool_event(
            "test-2",
            "bash",
            {"command": "pytest -q"},
        )
    )

    implementation.write_text(
        "focused: PASS\nfull: PASS\n",
        encoding="utf-8",
    )

    parser.parse(
        tool_event(
            "checkpoint-2",
            "edit",
            {
                "filePath":
                    ".orchestrator/implementation.md"
            },
        )
    )

    parser.assert_policy_complete()

