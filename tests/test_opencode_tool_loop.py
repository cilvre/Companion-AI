import json

import pytest

from harness.backends.opencode import (
    EMPTY_TOOL_CALL_LOOP_LIMIT,
    REPEATED_MUTATION_LOOP_LIMIT,
    OpenCodeEventParser,
    OpenCodeToolLoop,
)


def event(event_type, part=None):
    return json.dumps(
        {
            "type": event_type,
            "part": part or {},
        }
    )


def step(parser, reason="tool-calls"):
    parser.parse(event("step_start"))
    return parser.parse(
        event(
            "step_finish",
            {
                "reason": reason,
                "tokens": {
                    "input": 1,
                    "output": 1,
                    "reasoning": 0,
                },
            },
        )
    )


def tool(parser, status="completed", call_id="call-1"):
    return parser.parse(
        event(
            "tool_use",
            {
                "tool": "read",
                "callID": call_id,
                "state": {
                    "status": status,
                    "input": {
                        "filePath": "app/prompt.py",
                    },
                },
            },
        )
    )


def test_seven_empty_tool_call_steps_are_allowed():
    parser = OpenCodeEventParser()

    for _ in range(EMPTY_TOOL_CALL_LOOP_LIMIT - 1):
        step(parser)


def test_eighth_empty_tool_call_step_aborts():
    parser = OpenCodeEventParser()

    for _ in range(EMPTY_TOOL_CALL_LOOP_LIMIT - 1):
        step(parser)

    with pytest.raises(
        OpenCodeToolLoop,
        match="consecutive tool-call steps produced no tool invocation",
    ):
        step(parser)


def test_real_tool_use_resets_empty_tool_call_streak():
    parser = OpenCodeEventParser()

    for _ in range(EMPTY_TOOL_CALL_LOOP_LIMIT - 1):
        step(parser)

    parser.parse(event("step_start"))
    tool(parser, status="completed")
    parser.parse(
        event(
            "step_finish",
            {
                "reason": "tool-calls",
                "tokens": {},
            },
        )
    )

    for _ in range(EMPTY_TOOL_CALL_LOOP_LIMIT - 1):
        step(parser)


def test_error_tool_use_also_resets_streak():
    parser = OpenCodeEventParser()

    for _ in range(EMPTY_TOOL_CALL_LOOP_LIMIT - 1):
        step(parser)

    parser.parse(event("step_start"))
    tool(parser, status="error")
    parser.parse(
        event(
            "step_finish",
            {
                "reason": "tool-calls",
                "tokens": {},
            },
        )
    )

    for _ in range(EMPTY_TOOL_CALL_LOOP_LIMIT - 1):
        step(parser)


def test_normal_stop_is_unaffected():
    parser = OpenCodeEventParser()

    for _ in range(EMPTY_TOOL_CALL_LOOP_LIMIT - 1):
        step(parser)

    step(parser, reason="stop")

    for _ in range(EMPTY_TOOL_CALL_LOOP_LIMIT - 1):
        step(parser)

def mutation(
    parser,
    root,
    content,
    call_id,
    path="app/example.py",
):
    target = root / path

    target.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    target.write_text(
        content,
        encoding="utf-8",
    )

    return parser.parse(
        event(
            "tool_use",
            {
                "tool": "write",
                "callID": call_id,
                "state": {
                    "status": "completed",
                    "input": {
                        "filePath": str(target),
                        "content": content,
                    },
                },
            },
        )
    )


def test_repeated_identical_completed_mutations_abort(
    tmp_path,
):
    parser = OpenCodeEventParser(
        role="ORCHESTRATOR",
        root=tmp_path,
    )

    for index in range(
        REPEATED_MUTATION_LOOP_LIMIT - 1
    ):
        mutation(
            parser,
            tmp_path,
            "same plan\n",
            f"write-{index}",
            ".orchestrator/plan.md",
        )

    with pytest.raises(
        OpenCodeToolLoop,
        match=(
            "consecutive completed mutations "
            "produced identical file content"
        ),
    ):
        mutation(
            parser,
            tmp_path,
            "same plan\n",
            "write-loop-limit",
            ".orchestrator/plan.md",
        )


def test_changed_mutation_content_resets_streak(
    tmp_path,
):
    parser = OpenCodeEventParser(
        role="ORCHESTRATOR",
        root=tmp_path,
    )

    for index in range(
        REPEATED_MUTATION_LOOP_LIMIT - 1
    ):
        mutation(
            parser,
            tmp_path,
            "first plan\n",
            f"first-{index}",
            ".orchestrator/plan.md",
        )

    mutation(
        parser,
        tmp_path,
        "second plan\n",
        "changed-content",
        ".orchestrator/plan.md",
    )

    for index in range(
        REPEATED_MUTATION_LOOP_LIMIT - 2
    ):
        mutation(
            parser,
            tmp_path,
            "second plan\n",
            f"second-{index}",
            ".orchestrator/plan.md",
        )


def test_different_mutation_target_resets_streak(
    tmp_path,
):
    parser = OpenCodeEventParser(
        role="CODER",
        root=tmp_path,
        enable_progress_guard=False,
        enable_checkpoint_guard=False,
    )

    for index in range(
        REPEATED_MUTATION_LOOP_LIMIT - 1
    ):
        mutation(
            parser,
            tmp_path,
            "alpha\n",
            f"alpha-{index}",
            "app/alpha.py",
        )

    mutation(
        parser,
        tmp_path,
        "beta\n",
        "beta-0",
        "app/beta.py",
    )

    for index in range(
        REPEATED_MUTATION_LOOP_LIMIT - 2
    ):
        mutation(
            parser,
            tmp_path,
            "alpha\n",
            f"alpha-after-{index}",
            "app/alpha.py",
        )
