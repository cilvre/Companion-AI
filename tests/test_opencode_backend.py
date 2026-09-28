import json
from pathlib import Path

import pytest

from harness.backends.opencode import (
    OpenCodeEventParser,
    OpenCodePolicyViolation,
    build_opencode_command,
    run_opencode_agent,
)


def event(event_type, **kwargs):
    value = {"type": event_type, **kwargs}
    return json.dumps(value)


def test_build_opencode_command_maps_role(tmp_path):
    command = build_opencode_command(
        command="opencode",
        model="lmstudio/google/gemma-4-31b-qat",
        role="REPAIR_CODER",
        prompt="do the work",
        root=tmp_path,
    )

    assert command == [
        "env",
        "OPENCODE_DISABLE_AUTOCOMPACT=true",
        "opencode",
        "run",
        "--agent",
        "repair-coder",
        "--model",
        "lmstudio/google/gemma-4-31b-qat",
        "--format",
        "json",
        "--auto",
        "--title",
        "companion-harness-repair-coder",
        "--dir",
        str(tmp_path),
        "do the work",
    ]


def test_parser_sanitizes_tool_payloads():
    parser = OpenCodeEventParser()

    rendered = parser.parse(
        event(
            "tool_use",
            sessionID="ses_test",
            part={
                "tool": "write",
                "callID": "call_1",
                "state": {
                    "status": "completed",
                    "input": {
                        "filePath": "/repo/app/test.py",
                        "content": "SECRET_FILE_CONTENT",
                    },
                    "output": "SECRET_TOOL_OUTPUT",
                },
            },
        )
    )

    assert rendered == (
        "[opencode] write /repo/app/test.py status=completed"
    )
    assert "SECRET_FILE_CONTENT" not in rendered
    assert "SECRET_TOOL_OUTPUT" not in rendered
    assert parser.session_id == "ses_test"
    assert parser.tool_calls == 1


def test_parser_collects_text_and_token_metrics():
    parser = OpenCodeEventParser()

    assert parser.parse(
        event(
            "step_start",
            sessionID="ses_test",
            part={"type": "step-start"},
        )
    ) == "[opencode] step_start"

    rendered = parser.parse(
        event(
            "text",
            sessionID="ses_test",
            part={
                "type": "text",
                "text": "FINAL_RESULT",
            },
        )
    )

    assert rendered == "[opencode] text chars=12"

    rendered = parser.parse(
        event(
            "step_finish",
            sessionID="ses_test",
            part={
                "type": "step-finish",
                "reason": "stop",
                "tokens": {
                    "input": 100,
                    "output": 20,
                    "reasoning": 7,
                },
            },
        )
    )

    assert (
        rendered
        == "[opencode] step_finish reason=stop "
        "input=100 output=20 reasoning=7"
    )
    assert parser.final_text == "FINAL_RESULT"
    assert parser.steps == 1
    assert parser.input_tokens == 100
    assert parser.output_tokens == 20
    assert parser.reasoning_tokens == 7


def test_parser_counts_tool_call_once():
    parser = OpenCodeEventParser()

    payload = event(
        "tool_use",
        part={
            "tool": "bash",
            "callID": "same_call",
            "state": {
                "status": "completed",
                "input": {"command": "python -m pytest"},
                "output": "lots of output",
            },
        },
    )

    parser.parse(payload)
    parser.parse(payload)

    assert parser.tool_calls == 1


def test_parser_reports_sanitized_provider_error():
    parser = OpenCodeEventParser()

    rendered = parser.parse(
        event(
            "error",
            error={
                "name": "APIError",
                "data": {
                    "message": "SSE read timed out",
                    "isRetryable": True,
                    "metadata": {
                        "code": "ProviderResponseStreamError",
                    },
                },
            },
        )
    )

    assert rendered == (
        "[opencode] error name=APIError "
        "code=ProviderResponseStreamError "
        "message=SSE read timed out"
    )

def test_policy_violation_preserves_backend_metrics(
    tmp_path,
    monkeypatch,
):
    def tool_event(
        call_id,
        pattern,
    ):
        return event(
            "tool_use",
            sessionID="ses_policy",
            part={
                "tool": "grep",
                "callID": call_id,
                "state": {
                    "status": "completed",
                    "input": {
                        "pattern": pattern,
                    },
                },
            },
        )

    def fake_run_agent(**kwargs):
        line_handler = kwargs["line_handler"]

        line_handler(
            event(
                "step_start",
                sessionID="ses_policy",
                part={
                    "type": "step-start",
                },
            )
        )

        for index in range(10):
            line_handler(
                tool_event(
                    f"grep-{index}",
                    f"symbol-{index}",
                )
            )

        line_handler(
            event(
                "step_finish",
                sessionID="ses_policy",
                part={
                    "type": "step-finish",
                    "reason": "tool-calls",
                    "tokens": {
                        "input": 100,
                        "output": 20,
                        "reasoning": 7,
                    },
                },
            )
        )

        line_handler(
            event(
                "step_start",
                sessionID="ses_policy",
                part={
                    "type": "step-start",
                },
            )
        )

        line_handler(
            tool_event(
                "grep-10",
                "one-too-many",
            )
        )

        raise AssertionError(
            "policy violation should have interrupted fake agent"
        )

    monkeypatch.setattr(
        "harness.backends.opencode.run_agent",
        fake_run_agent,
    )

    with pytest.raises(
        OpenCodePolicyViolation,
        match="exploration budget exceeded",
    ) as caught:
        run_opencode_agent(
            root=tmp_path,
            command="opencode",
            model="provider/model",
            role="REPAIR_CODER",
            prompt="repair",
            enable_progress_guard=True,
        )

    violation = caught.value

    assert violation.session_id == "ses_policy"
    assert violation.tool_calls == 11
    assert violation.steps == 2
    assert violation.input_tokens == 100
    assert violation.output_tokens == 20
    assert violation.reasoning_tokens == 7

    assert violation.elapsed_seconds is not None
    assert violation.elapsed_seconds >= 0

    assert violation.violating_tool == "grep"
    assert (
        violation.violating_tool_summary
        == "one-too-many"
    )
