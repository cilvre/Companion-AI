from dataclasses import dataclass
from threading import RLock

from app.config import ACTIVE_COMPANION
from app.interaction import (
    CompanionTurn,
    process_companion_turn,
)
from app.runtime_conversation import (
    RuntimeConversationStore,
)


@dataclass(frozen=True)
class TranscriptEntry:
    id: int
    role: str
    text: str
    turn_source: str
    kind: str
    message_id: str | None = None
    exchange_id: str | None = None


class CompanionSession:
    """
    One active conversational session.

    The transcript is presentation state only. LLM context remains owned
    by app.conversation.

    All submitted turns are serialized through the same lock so future
    text and voice inputs cannot modify conversation state concurrently.
    """

    def __init__(
        self,
        *,
        runtime_db=None,
    ):
        self._lock = RLock()
        self._transcript = []
        self._next_entry_id = 1
        self._runtime_db = runtime_db
        self._runtime_store = None
        self._runtime_opened = (
            runtime_db is None
        )

    @property
    def runtime_db(self):
        return self._runtime_db

    def _ensure_runtime_opened(
        self,
    ):
        if self._runtime_opened:
            return

        store = RuntimeConversationStore(
            self._runtime_db
        )

        store.reconcile_startup()

        exchanges = store.load_exchanges()

        restored = []
        next_entry_id = 1

        for exchange in exchanges:
            for message in exchange.messages:
                restored.append(
                    TranscriptEntry(
                        id=next_entry_id,
                        role=message.role,
                        text=message.text,
                        turn_source=(
                            exchange.source
                        ),
                        kind=exchange.kind,
                        message_id=(
                            message.message_id
                        ),
                        exchange_id=(
                            exchange.exchange_id
                        ),
                    )
                )

                next_entry_id += 1

        self._runtime_store = store
        self._transcript = restored
        self._next_entry_id = (
            next_entry_id
        )
        self._runtime_opened = True

    def _append_entry(
        self,
        *,
        role: str,
        text: str,
        turn_source: str,
        kind: str,
        message_id: str | None = None,
        exchange_id: str | None = None,
    ) -> TranscriptEntry:
        entry = TranscriptEntry(
            id=self._next_entry_id,
            role=role,
            text=text,
            turn_source=turn_source,
            kind=kind,
            message_id=message_id,
            exchange_id=exchange_id,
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
            self._ensure_runtime_opened()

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
            self._ensure_runtime_opened()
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
            self._ensure_runtime_opened()

            return tuple(
                entry
                for entry in self._transcript
                if entry.id > entry_id
            )


ACTIVE_SESSION = CompanionSession(
    runtime_db=(
        ACTIVE_COMPANION.runtime_db_path
    ),
)
