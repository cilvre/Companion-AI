from dataclasses import dataclass

from app.conversation import (
    ask_companion,
    process_conversation_command,
)
from app.memory import (
    extract_memories,
    extract_user_memories,
    process_memory_command,
)


@dataclass(frozen=True)
class CompanionTurn:
    user_text: str
    response_text: str | None
    source: str
    kind: str
    should_speak: bool


def process_companion_turn(
    user_text: str,
    *,
    source: str = "text",
) -> CompanionTurn:
    """
    Process one textual companion turn.

    Input transport is deliberately outside this function. Voice input,
    typed input, and future interfaces all enter the same conversation,
    command, history, and memory path here.

    The source value is metadata only and must not alter processing.
    """
    if not isinstance(user_text, str):
        raise TypeError("user_text must be a string")

    if not isinstance(source, str):
        raise TypeError("source must be a string")

    text = user_text.strip()
    source = source.strip() or "text"

    if not text:
        return CompanionTurn(
            user_text="",
            response_text=None,
            source=source,
            kind="empty",
            should_speak=False,
        )

    if process_memory_command(text):
        return CompanionTurn(
            user_text=text,
            response_text="Okay. I'll forget that.",
            source=source,
            kind="memory_command",
            should_speak=False,
        )

    conversation_command = process_conversation_command(
        text
    )

    if conversation_command == "one_sentence_mode_enabled":
        return CompanionTurn(
            user_text=text,
            response_text="One sentence mode enabled.",
            source=source,
            kind="conversation_command",
            should_speak=False,
        )

    if conversation_command == "one_sentence_mode_disabled":
        return CompanionTurn(
            user_text=text,
            response_text="Normal mode enabled.",
            source=source,
            kind="conversation_command",
            should_speak=False,
        )

    answer = ask_companion(text)

    if not answer:
        return CompanionTurn(
            user_text=text,
            response_text=None,
            source=source,
            kind="no_response",
            should_speak=False,
        )

    # User memories are saved directly.
    # Companion/shared candidates are saved as PENDING.
    #
    # Extraction happens only after the companion has responded, matching
    # the existing runtime behavior.
    extract_user_memories(text)
    extract_memories(text, answer)

    return CompanionTurn(
        user_text=text,
        response_text=answer,
        source=source,
        kind="conversation",
        should_speak=True,
    )
