import json

import pytest

from harness.backends.opencode import (
    EMPTY_TOOL_CALL_LOOP_LIMIT,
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
