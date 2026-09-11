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
