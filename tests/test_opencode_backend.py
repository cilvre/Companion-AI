import json
from pathlib import Path

from harness.backends.opencode import (
    OpenCodeEventParser,
    build_opencode_command,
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
