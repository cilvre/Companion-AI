from dataclasses import dataclass
from datetime import (
    datetime,
    timezone,
)
from threading import RLock

from app.config import ACTIVE_COMPANION
from app.interaction import (
    CompanionTurn,
    process_companion_turn,
)
from app.runtime_conversation import (
    RuntimeConversationStore,
)


def _utc_now():
    return datetime.now(
        timezone.utc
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

        # Temporal continuity is a restored-session policy, not model
        # context state. It becomes pending only when opening durable
        # state that already contains a completed normal conversation.
        self._restored_temporal_pending = False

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

        self._restored_temporal_pending = (
            store.latest_completed_conversation_at()
            is not None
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

    def _append_turn(
        self,
        turn: CompanionTurn,
    ):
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

    def _append_exchange_record(
        self,
        exchange,
    ):
        if self._runtime_store is not None:
            retained_message_ids = {
                message.message_id
                for retained_exchange
                in self._runtime_store.load_exchanges()
                for message
                in retained_exchange.messages
            }

            self._transcript = [
                entry
                for entry in self._transcript
                if (
                    entry.message_id
                    in retained_message_ids
                )
            ]

        existing_message_ids = {
            entry.message_id
            for entry in self._transcript
            if entry.message_id is not None
        }

        for message in exchange.messages:
            if (
                message.message_id
                in existing_message_ids
            ):
                continue

            self._append_entry(
                role=message.role,
                text=message.text,
                turn_source=exchange.source,
                kind=exchange.kind,
                message_id=message.message_id,
                exchange_id=exchange.exchange_id,
            )

            existing_message_ids.add(
                message.message_id
            )

    def submit(
        self,
        user_text: str,
        *,
        source: str = "text",
    ) -> CompanionTurn:
        with self._lock:
            self._ensure_runtime_opened()

            if self._runtime_store is None:
                turn = process_companion_turn(
                    user_text,
                    source=source,
                )

                self._append_turn(turn)

                return turn

            # Match the interaction boundary closely enough to avoid
            # creating durable records for invalid or empty input.
            # All non-empty user input is persisted before commands,
            # memory work, or model generation begin.
            if (
                not isinstance(user_text, str)
                or not isinstance(source, str)
            ):
                return process_companion_turn(
                    user_text,
                    source=source,
                )

            normalized_text = user_text.strip()
            normalized_source = (
                source.strip()
                or "text"
            )

            if not normalized_text:
                return process_companion_turn(
                    user_text,
                    source=source,
                )

            begun = (
                self._runtime_store
                .begin_exchange(
                    normalized_text,
                    source=normalized_source,
                    kind="turn",
                )
            )

            processing_kwargs = {
                "source": source,
                "runtime_store": (
                    self._runtime_store
                ),
            }

            temporal_pending = (
                self._restored_temporal_pending
            )

            if temporal_pending:
                processing_kwargs[
                    "include_temporal_context"
                ] = True

                processing_kwargs[
                    "current_at"
                ] = _utc_now()

            try:
                turn = process_companion_turn(
                    user_text,
                    **processing_kwargs,
                )

            except KeyboardInterrupt:
                interrupted = (
                    self._runtime_store
                    .interrupt_exchange(
                        begun.exchange_id
                    )
                )

                self._append_exchange_record(
                    interrupted
                )

                raise

            except Exception:
                failed = (
                    self._runtime_store
                    .fail_exchange(
                        begun.exchange_id
                    )
                )

                self._append_exchange_record(
                    failed
                )

                raise

            if (
                temporal_pending
                and turn.kind
                in {
                    "conversation",
                    "no_response",
                }
            ):
                self._restored_temporal_pending = False

            completed = (
                self._runtime_store
                .complete_exchange(
                    begun.exchange_id,
                    turn.response_text,
                    kind=turn.kind,
                )
            )

            self._append_exchange_record(
                completed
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
