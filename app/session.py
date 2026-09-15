from dataclasses import dataclass
from threading import RLock

from app.interaction import (
    CompanionTurn,
    process_companion_turn,
)


@dataclass(frozen=True)
class TranscriptEntry:
    id: int
    role: str
    text: str
    turn_source: str
    kind: str


class CompanionSession:
    """
    One active conversational session.

    The transcript is presentation state only. LLM context remains owned
    by app.conversation.

    All submitted turns are serialized through the same lock so future
    text and voice inputs cannot modify conversation state concurrently.
    """

    def __init__(self):
        self._lock = RLock()
        self._transcript = []
        self._next_entry_id = 1

    def _append_entry(
        self,
        *,
        role: str,
        text: str,
        turn_source: str,
        kind: str,
    ) -> TranscriptEntry:
        entry = TranscriptEntry(
            id=self._next_entry_id,
            role=role,
            text=text,
            turn_source=turn_source,
            kind=kind,
        )

        self._next_entry_id += 1
        self._transcript.append(entry)

        return entry

    def submit(
        self,
        user_text: str,
        *,
        source: str = "text",
    ) -> CompanionTurn:
        with self._lock:
            turn = process_companion_turn(
                user_text,
                source=source,
            )

            if turn.user_text:
                self._append_entry(
                    role="user",
                    text=turn.user_text,
                    turn_source=turn.source,
                    kind=turn.kind,
                )

            if turn.response_text:
                self._append_entry(
                    role="companion",
                    text=turn.response_text,
                    turn_source=turn.source,
                    kind=turn.kind,
                )

            return turn

    def transcript(self) -> tuple[TranscriptEntry, ...]:
        with self._lock:
            return tuple(self._transcript)

    def entries_after(
        self,
        entry_id: int,
    ) -> tuple[TranscriptEntry, ...]:
        if not isinstance(entry_id, int):
            raise TypeError(
                "entry_id must be an integer"
            )

        with self._lock:
            return tuple(
                entry
                for entry in self._transcript
                if entry.id > entry_id
            )


ACTIVE_SESSION = CompanionSession()
