import json
import shlex
from dataclasses import replace
from pathlib import Path
from typing import Callable

from harness.agents import AgentResult, run_agent


ROLE_AGENTS = {
    "ORCHESTRATOR": "orchestrator",
    "CODER": "coder",
    "REVIEWER": "reviewer",
    "REPAIR_CODER": "repair-coder",
}


class OpenCodeEventParser:
    """Parse OpenCode JSONL without logging tool payload contents."""

    def __init__(self):
        self.session_id: str | None = None
        self.input_tokens = 0
        self.output_tokens = 0
        self.reasoning_tokens = 0
        self.tool_calls = 0
        self.steps = 0
        self.final_text_parts: list[str] = []
        self._seen_calls: set[str] = set()

    @property
    def final_text(self) -> str:
        return "".join(self.final_text_parts)

    @staticmethod
    def _short(value: object, limit: int = 240) -> str:
        text = str(value).replace("\n", " ").strip()
        if len(text) > limit:
            return text[:limit] + "..."
        return text

    def _tool_summary(
        self,
        tool: str,
        state: dict,
    ) -> str:
        inputs = state.get("input") or {}

        if not isinstance(inputs, dict):
            inputs = {}

        if tool in {"read", "write", "edit", "patch"}:
            path = (
                inputs.get("filePath")
                or inputs.get("filepath")
                or inputs.get("path")
            )
            return self._short(path) if path else ""

        if tool == "bash":
            command = inputs.get("command")
            return self._short(command) if command else ""

        for key in ("path", "pattern", "query"):
            if key in inputs:
                return self._short(inputs[key])

        return ""

    def parse(self, line: str) -> str | None:
        line = line.strip()

        if not line:
            return None

        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            return f"[opencode] {self._short(line, 500)}"

        session_id = event.get("sessionID")

        if session_id:
            self.session_id = session_id

        event_type = event.get("type", "unknown")
        part = event.get("part") or {}

        if event_type == "error":
            error = event.get("error") or {}

            if not isinstance(error, dict):
                error = {}

            data = error.get("data") or {}

            if not isinstance(data, dict):
                data = {}

            metadata = data.get("metadata") or {}

            if not isinstance(metadata, dict):
                metadata = {}

            name = self._short(
                error.get("name") or "unknown",
                80,
            )
            code = self._short(
                metadata.get("code") or "unknown",
                120,
            )
            message = self._short(
                data.get("message")
                or error.get("message")
                or "unknown",
                300,
            )

            return (
                f"[opencode] error name={name} "
                f"code={code} message={message}"
            )

        if event_type == "step_start":
            self.steps += 1
            return "[opencode] step_start"

        if event_type == "tool_use":
            tool = str(part.get("tool", "unknown"))
            call_id = part.get("callID")

            if call_id and call_id not in self._seen_calls:
                self._seen_calls.add(call_id)
                self.tool_calls += 1

            state = part.get("state") or {}
            status = state.get("status", "unknown")
            summary = self._tool_summary(tool, state)

            if summary:
                return (
                    f"[opencode] {tool} {summary} "
                    f"status={status}"
                )

            return f"[opencode] {tool} status={status}"

        if event_type == "text":
            text = part.get("text", "")

            if text:
                self.final_text_parts.append(str(text))

            return f"[opencode] text chars={len(str(text))}"

        if event_type == "step_finish":
            tokens = part.get("tokens") or {}

            self.input_tokens += int(tokens.get("input") or 0)
            self.output_tokens += int(tokens.get("output") or 0)
            self.reasoning_tokens += int(tokens.get("reasoning") or 0)

            reason = part.get("reason", "unknown")

            return (
                f"[opencode] step_finish reason={reason} "
                f"input={tokens.get('input', 0)} "
                f"output={tokens.get('output', 0)} "
                f"reasoning={tokens.get('reasoning', 0)}"
            )

        return f"[opencode] {event_type}"


def build_opencode_command(
    command: str,
    model: str,
    role: str,
    prompt: str,
    root: Path,
) -> list[str]:
    try:
        agent = ROLE_AGENTS[role]
    except KeyError as exc:
        raise ValueError(
            f"Unsupported OpenCode role: {role}"
        ) from exc

    return [
        "env",
        "OPENCODE_DISABLE_AUTOCOMPACT=true",
        *shlex.split(command),
        "run",
        "--agent",
        agent,
        "--model",
        model,
        "--format",
        "json",
        "--auto",
        "--title",
        f"ava-harness-{agent}",
        "--dir",
        str(root),
        prompt,
    ]


def run_opencode_agent(
    root: Path,
    command: str,
    model: str,
    role: str,
    prompt: str,
    log_path: Path | None = None,
    heartbeat: Callable[[str], None] | None = None,
    stage_timeout_seconds: int = 7200,
    stall_timeout_seconds: int = 300,
    poll_seconds: float = 1.0,
) -> AgentResult:
    parser = OpenCodeEventParser()

    argv = build_opencode_command(
        command=command,
        model=model,
        role=role,
        prompt=prompt,
        root=root,
    )

    result = run_agent(
        root=root,
        command=argv,
        log_path=log_path,
        heartbeat=heartbeat,
        stage_timeout_seconds=stage_timeout_seconds,
        stall_timeout_seconds=stall_timeout_seconds,
        poll_seconds=poll_seconds,
        line_handler=parser.parse,
    )

    summary = (
        f"[opencode] summary session={parser.session_id or '-'} "
        f"steps={parser.steps} "
        f"tools={parser.tool_calls} "
        f"input={parser.input_tokens} "
        f"output={parser.output_tokens} "
        f"reasoning={parser.reasoning_tokens}"
    )

    if log_path:
        with log_path.open("a", encoding="utf-8") as handle:
            handle.write(summary + "\n")

    if heartbeat:
        heartbeat(summary)

    return replace(
        result,
        session_id=parser.session_id,
        input_tokens=parser.input_tokens,
        output_tokens=parser.output_tokens,
        reasoning_tokens=parser.reasoning_tokens,
        tool_calls=parser.tool_calls,
        steps=parser.steps,
        final_text=parser.final_text,
    )
