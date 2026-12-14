from dataclasses import dataclass
from datetime import (
    datetime,
    timezone,
)
from pathlib import Path
import sqlite3
from uuid import uuid4

from app.runtime_storage import (
    init_runtime_storage,
)


# Durable visible-text retention limit. None means stored text
# conversation history is retained indefinitely, which is the product
# policy: text history is small and continuity matters. A positive
# integer cap remains supported as a configuration value (bounded test
# storage or operator-limited deployments). Raw microphone audio is
# never stored here; retained generated speech will carry its own
# separate rolling cap when speech artifacts are implemented.
DEFAULT_VISIBLE_MESSAGE_LIMIT = None

class RuntimeConversationError(RuntimeError):
    """Durable conversation state cannot be transitioned safely."""


def _new_id():
    return str(
        uuid4()
    )


def _clean_nonempty_text(
    value,
    *,
    label,
):
    if not isinstance(
        value,
        str,
    ):
        raise TypeError(
            f"{label} must be a string"
        )

    cleaned = value.strip()

    if not cleaned:
        raise ValueError(
            f"{label} is required"
        )

    return cleaned


def _validate_message_text(
    value,
    *,
    label,
):
    if not isinstance(
        value,
        str,
    ):
        raise TypeError(
            f"{label} must be a string"
        )

    if not value.strip():
        raise ValueError(
            f"{label} is required"
        )

    return value


def _validate_optional_message_text(
    value,
    *,
    label,
):
    if value is None:
        return None

    return _validate_message_text(
        value,
        label=label,
    )


def _clean_datetime(
    value,
    *,
    label,
):
    if not isinstance(
        value,
        datetime,
    ):
        raise TypeError(
            f"{label} must be a datetime"
        )

    if (
        value.tzinfo is None
        or value.utcoffset() is None
    ):
        raise ValueError(
            f"{label} must be timezone-aware"
        )

    return value.astimezone(
        timezone.utc
    )


def _datetime_to_text(
    value,
):
    return (
        value
        .astimezone(
            timezone.utc
        )
        .isoformat()
        .replace(
            "+00:00",
            "Z",
        )
    )


def _datetime_from_text(
    value,
    *,
    label,
):
    if not isinstance(
        value,
        str,
    ):
        raise TypeError(
            f"{label} must be a string"
        )

    source = value.strip()

    if source.endswith(
        "Z"
    ):
        source = (
            source[:-1]
            + "+00:00"
        )

    try:
        parsed = datetime.fromisoformat(
            source
        )
    except ValueError as exc:
        raise ValueError(
            f"{label} must be an ISO 8601 datetime"
        ) from exc

    return _clean_datetime(
        parsed,
        label=label,
    )


@dataclass(frozen=True)
class ConversationMessageRecord:
    message_id: str
    exchange_id: str
    role: str
    text: str
    ordinal: int
    created_at: datetime


@dataclass(frozen=True)
class ConversationMessageView:
    """
    One durable message joined with its owning exchange identity.

    Used by bounded scrollback queries where the caller needs the
    exchange source/kind without loading whole exchanges.
    """

    message_id: str
    exchange_id: str
    role: str
    text: str
    ordinal: int
    created_at: datetime
    exchange_source: str
    exchange_kind: str


@dataclass(frozen=True)
class ConversationExchangeRecord:
    exchange_id: str
    source: str
    kind: str
    state: str
    created_at: datetime
    completed_at: datetime | None
    updated_at: datetime
    messages: tuple[
        ConversationMessageRecord,
        ...,
    ]


class RuntimeConversationStore:
    """
    Durable visible-conversation repository for one companion.

    Storage ordering is owned by SQLite sequence columns. UUIDs are
    durable identities and must not be interpreted as chronology.
    """

    def __init__(
        self,
        runtime_db,
        *,
        visible_message_limit=(
            DEFAULT_VISIBLE_MESSAGE_LIMIT
        ),
    ):
        if visible_message_limit is not None and (
            isinstance(
                visible_message_limit,
                bool,
            )
            or not isinstance(
                visible_message_limit,
                int,
            )
            or visible_message_limit < 2
        ):
            raise ValueError(
                "visible_message_limit must be None "
                "or an integer of at least 2"
            )

        self._runtime_db = (
            Path(runtime_db)
            .expanduser()
        )

        self._visible_message_limit = (
            visible_message_limit
        )

        init_runtime_storage(
            self._runtime_db
        )

    @property
    def runtime_db(
        self,
    ):
        return self._runtime_db

    @property
    def visible_message_limit(
        self,
    ):
        return self._visible_message_limit

    def _connect(
        self,
    ):
        conn = sqlite3.connect(
            self._runtime_db
        )

        conn.execute(
            "PRAGMA foreign_keys = ON"
        )

        return conn

    def _prune_terminal_exchanges(
        self,
        conn,
    ):
        if self._visible_message_limit is None:
            return

        while True:
            visible_count = (
                conn.execute(
                    """
                    SELECT COUNT(*)
                    FROM conversation_messages
                    """
                )
                .fetchone()[0]
            )

            if (
                visible_count
                <= self._visible_message_limit
            ):
                return

            oldest = conn.execute(
                """
                SELECT exchange_id
                FROM conversation_exchanges
                WHERE state IN (
                    'complete',
                    'failed',
                    'interrupted'
                )
                ORDER BY sequence ASC
                LIMIT 1
                """
            ).fetchone()

            if oldest is None:
                return

            conn.execute(
                """
                DELETE FROM conversation_exchanges
                WHERE exchange_id = ?
                  AND state IN (
                      'complete',
                      'failed',
                      'interrupted'
                  )
                """,
                (
                    oldest[0],
                ),
            )

    def _load_exchange_row(
        self,
        conn,
        exchange_id,
    ):
        return conn.execute(
            """
            SELECT
                exchange_id,
                source,
                kind,
                state,
                created_at,
                completed_at,
                updated_at
            FROM conversation_exchanges
            WHERE exchange_id = ?
            """,
            (
                exchange_id,
            ),
        ).fetchone()

    def _load_message_rows(
        self,
        conn,
        exchange_id,
    ):
        return conn.execute(
            """
            SELECT
                message_id,
                exchange_id,
                role,
                text,
                ordinal,
                created_at
            FROM conversation_messages
            WHERE exchange_id = ?
            ORDER BY ordinal ASC
            """,
            (
                exchange_id,
            ),
        ).fetchall()

    def _record_from_rows(
        self,
        exchange_row,
        message_rows,
    ):
        messages = tuple(
            ConversationMessageRecord(
                message_id=row[0],
                exchange_id=row[1],
                role=row[2],
                text=row[3],
                ordinal=row[4],
                created_at=_datetime_from_text(
                    row[5],
                    label="message created_at",
                ),
            )
            for row in message_rows
        )

        return ConversationExchangeRecord(
            exchange_id=exchange_row[0],
            source=exchange_row[1],
            kind=exchange_row[2],
            state=exchange_row[3],
            created_at=_datetime_from_text(
                exchange_row[4],
                label="exchange created_at",
            ),
            completed_at=(
                None
                if exchange_row[5] is None
                else _datetime_from_text(
                    exchange_row[5],
                    label="exchange completed_at",
                )
            ),
            updated_at=_datetime_from_text(
                exchange_row[6],
                label="exchange updated_at",
            ),
            messages=messages,
        )

    def load_exchange(
        self,
        exchange_id,
    ):
        exchange_id = _clean_nonempty_text(
            exchange_id,
            label="exchange_id",
        )

        conn = self._connect()

        try:
            exchange_row = self._load_exchange_row(
                conn,
                exchange_id,
            )

            if exchange_row is None:
                return None

            message_rows = self._load_message_rows(
                conn,
                exchange_id,
            )

        finally:
            conn.close()

        return self._record_from_rows(
            exchange_row,
            message_rows,
        )

    def begin_exchange(
        self,
        user_text,
        *,
        source="text",
        kind="conversation",
        created_at=None,
    ):
        user_text = _validate_message_text(
            user_text,
            label="user_text",
        )

        source = _clean_nonempty_text(
            source,
            label="source",
        )

        kind = _clean_nonempty_text(
            kind,
            label="kind",
        )

        if created_at is None:
            created_at = datetime.now(
                timezone.utc
            )
        else:
            created_at = _clean_datetime(
                created_at,
                label="created_at",
            )

        timestamp = _datetime_to_text(
            created_at
        )

        exchange_id = _new_id()
        message_id = _new_id()

        conn = self._connect()

        try:
            conn.execute(
                "BEGIN IMMEDIATE"
            )

            active = conn.execute(
                """
                SELECT exchange_id
                FROM conversation_exchanges
                WHERE state = 'in_progress'
                ORDER BY sequence ASC
                LIMIT 1
                """
            ).fetchone()

            if active is not None:
                raise RuntimeConversationError(
                    "An exchange is already in progress."
                )

            conn.execute(
                """
                INSERT INTO conversation_exchanges
                (
                    exchange_id,
                    source,
                    kind,
                    state,
                    created_at,
                    completed_at,
                    updated_at
                )
                VALUES (?, ?, ?, ?, ?, NULL, ?)
                """,
                (
                    exchange_id,
                    source,
                    kind,
                    "in_progress",
                    timestamp,
                    timestamp,
                ),
            )

            conn.execute(
                """
                INSERT INTO conversation_messages
                (
                    message_id,
                    exchange_id,
                    role,
                    text,
                    ordinal,
                    created_at
                )
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    message_id,
                    exchange_id,
                    "user",
                    user_text,
                    0,
                    timestamp,
                ),
            )

            self._prune_terminal_exchanges(
                conn
            )

            conn.commit()

        except Exception:
            conn.rollback()
            raise

        finally:
            conn.close()

        return ConversationExchangeRecord(
            exchange_id=exchange_id,
            source=source,
            kind=kind,
            state="in_progress",
            created_at=created_at,
            completed_at=None,
            updated_at=created_at,
            messages=(
                ConversationMessageRecord(
                    message_id=message_id,
                    exchange_id=exchange_id,
                    role="user",
                    text=user_text,
                    ordinal=0,
                    created_at=created_at,
                ),
            ),
        )

    def complete_exchange(
        self,
        exchange_id,
        companion_text=None,
        *,
        kind=None,
        completed_at=None,
    ):
        exchange_id = _clean_nonempty_text(
            exchange_id,
            label="exchange_id",
        )

        companion_text = (
            _validate_optional_message_text(
                companion_text,
                label="companion_text",
            )
        )

        if kind is not None:
            kind = _clean_nonempty_text(
                kind,
                label="kind",
            )

        if completed_at is None:
            completed_at = datetime.now(
                timezone.utc
            )
        else:
            completed_at = _clean_datetime(
                completed_at,
                label="completed_at",
            )

        timestamp = _datetime_to_text(
            completed_at
        )

        companion_message_id = (
            _new_id()
            if companion_text is not None
            else None
        )

        conn = self._connect()

        try:
            conn.execute(
                "BEGIN IMMEDIATE"
            )

            exchange_row = self._load_exchange_row(
                conn,
                exchange_id,
            )

            if exchange_row is None:
                raise RuntimeConversationError(
                    "Exchange does not exist."
                )

            if exchange_row[3] != "in_progress":
                raise RuntimeConversationError(
                    "Exchange is not in progress."
                )

            effective_kind = (
                exchange_row[2]
                if kind is None
                else kind
            )

            if (
                effective_kind == "conversation"
                and companion_text is None
            ):
                raise ValueError(
                    "completed conversation requires "
                    "companion_text"
                )

            created_at = _datetime_from_text(
                exchange_row[4],
                label="exchange created_at",
            )

            if completed_at < created_at:
                raise ValueError(
                    "completed_at cannot precede "
                    "exchange creation"
                )

            message_rows = self._load_message_rows(
                conn,
                exchange_id,
            )

            if (
                len(message_rows) != 1
                or message_rows[0][2] != "user"
                or message_rows[0][4] != 0
            ):
                raise RuntimeConversationError(
                    "In-progress exchange does not "
                    "contain exactly one ordinal-0 "
                    "user message."
                )

            if companion_text is not None:
                conn.execute(
                    """
                    INSERT INTO conversation_messages
                    (
                        message_id,
                        exchange_id,
                        role,
                        text,
                        ordinal,
                        created_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        companion_message_id,
                        exchange_id,
                        "companion",
                        companion_text,
                        1,
                        timestamp,
                    ),
                )

            updated = conn.execute(
                """
                UPDATE conversation_exchanges
                SET
                    kind = ?,
                    state = 'complete',
                    completed_at = ?,
                    updated_at = ?
                WHERE exchange_id = ?
                  AND state = 'in_progress'
                """,
                (
                    effective_kind,
                    timestamp,
                    timestamp,
                    exchange_id,
                ),
            )

            if updated.rowcount != 1:
                raise RuntimeConversationError(
                    "Exchange completion transition failed."
                )

            self._prune_terminal_exchanges(
                conn
            )

            conn.commit()

        except Exception:
            conn.rollback()
            raise

        finally:
            conn.close()

        record = self.load_exchange(
            exchange_id
        )

        if record is None:
            raise RuntimeConversationError(
                "Completed exchange was not retained."
            )

        return record

    def _finish_without_companion(
        self,
        exchange_id,
        *,
        state,
        updated_at=None,
    ):
        if state not in {
            "failed",
            "interrupted",
        }:
            raise ValueError(
                "terminal state must be failed "
                "or interrupted"
            )

        exchange_id = _clean_nonempty_text(
            exchange_id,
            label="exchange_id",
        )

        if updated_at is None:
            updated_at = datetime.now(
                timezone.utc
            )
        else:
            updated_at = _clean_datetime(
                updated_at,
                label="updated_at",
            )

        timestamp = _datetime_to_text(
            updated_at
        )

        conn = self._connect()

        try:
            conn.execute(
                "BEGIN IMMEDIATE"
            )

            exchange_row = self._load_exchange_row(
                conn,
                exchange_id,
            )

            if exchange_row is None:
                raise RuntimeConversationError(
                    "Exchange does not exist."
                )

            if exchange_row[3] != "in_progress":
                raise RuntimeConversationError(
                    "Exchange is not in progress."
                )

            created_at = _datetime_from_text(
                exchange_row[4],
                label="exchange created_at",
            )

            if updated_at < created_at:
                raise ValueError(
                    "updated_at cannot precede "
                    "exchange creation"
                )

            message_rows = self._load_message_rows(
                conn,
                exchange_id,
            )

            if (
                len(message_rows) != 1
                or message_rows[0][2] != "user"
                or message_rows[0][4] != 0
            ):
                raise RuntimeConversationError(
                    "In-progress exchange does not "
                    "contain exactly one ordinal-0 "
                    "user message."
                )

            updated = conn.execute(
                """
                UPDATE conversation_exchanges
                SET
                    state = ?,
                    completed_at = NULL,
                    updated_at = ?
                WHERE exchange_id = ?
                  AND state = 'in_progress'
                """,
                (
                    state,
                    timestamp,
                    exchange_id,
                ),
            )

            if updated.rowcount != 1:
                raise RuntimeConversationError(
                    "Exchange terminal transition failed."
                )

            self._prune_terminal_exchanges(
                conn
            )

            conn.commit()

        except Exception:
            conn.rollback()
            raise

        finally:
            conn.close()

        record = self.load_exchange(
            exchange_id
        )

        if record is None:
            raise RuntimeConversationError(
                "Finalized exchange was not retained."
            )

        return record

    def fail_exchange(
        self,
        exchange_id,
        *,
        failed_at=None,
    ):
        return self._finish_without_companion(
            exchange_id,
            state="failed",
            updated_at=failed_at,
        )

    def interrupt_exchange(
        self,
        exchange_id,
        *,
        interrupted_at=None,
    ):
        return self._finish_without_companion(
            exchange_id,
            state="interrupted",
            updated_at=interrupted_at,
        )

    def reconcile_startup(
        self,
        *,
        reconciled_at=None,
    ):
        """
        Reconcile one durable turn left in progress by a prior process.

        A healthy startup has either zero or one in-progress exchange.
        A valid stranded exchange is retained as an interrupted
        user-only logical exchange. Malformed or contradictory durable
        state is rejected without mutation.
        """

        if reconciled_at is None:
            reconciled_at = datetime.now(
                timezone.utc
            )
        else:
            reconciled_at = _clean_datetime(
                reconciled_at,
                label="reconciled_at",
            )

        conn = self._connect()

        recovered_exchange_id = None

        try:
            conn.execute(
                "BEGIN IMMEDIATE"
            )

            active_rows = conn.execute(
                """
                SELECT exchange_id
                FROM conversation_exchanges
                WHERE state = 'in_progress'
                ORDER BY sequence ASC
                """
            ).fetchall()

            if not active_rows:
                conn.commit()
                return None

            if len(active_rows) != 1:
                raise RuntimeConversationError(
                    "Multiple exchanges are in progress; "
                    "startup reconciliation cannot choose "
                    "one safely."
                )

            recovered_exchange_id = (
                active_rows[0][0]
            )

            exchange_row = self._load_exchange_row(
                conn,
                recovered_exchange_id,
            )

            if exchange_row is None:
                raise RuntimeConversationError(
                    "In-progress exchange disappeared "
                    "during startup reconciliation."
                )

            message_rows = self._load_message_rows(
                conn,
                recovered_exchange_id,
            )

            if (
                len(message_rows) != 1
                or message_rows[0][2] != "user"
                or message_rows[0][4] != 0
            ):
                raise RuntimeConversationError(
                    "In-progress exchange does not "
                    "contain exactly one ordinal-0 "
                    "user message."
                )

            created_at = _datetime_from_text(
                exchange_row[4],
                label="exchange created_at",
            )

            effective_reconciled_at = max(
                reconciled_at,
                created_at,
            )

            timestamp = _datetime_to_text(
                effective_reconciled_at
            )

            updated = conn.execute(
                """
                UPDATE conversation_exchanges
                SET
                    state = 'interrupted',
                    completed_at = NULL,
                    updated_at = ?
                WHERE exchange_id = ?
                  AND state = 'in_progress'
                """,
                (
                    timestamp,
                    recovered_exchange_id,
                ),
            )

            if updated.rowcount != 1:
                raise RuntimeConversationError(
                    "Startup reconciliation transition "
                    "failed."
                )

            self._prune_terminal_exchanges(
                conn
            )

            conn.commit()

        except Exception:
            conn.rollback()
            raise

        finally:
            conn.close()

        record = self.load_exchange(
            recovered_exchange_id
        )

        if record is None:
            raise RuntimeConversationError(
                "Reconciled exchange was not retained."
            )

        return record

    def save_completed_exchange(
        self,
        user_text,
        companion_text=None,
        *,
        source="text",
        kind="conversation",
        completed_at=None,
    ):
        """
        Persist one completed visible exchange atomically.

        companion_text may be None so a completed failed/no-response
        turn can retain its visible user message without manufacturing
        an assistant half-turn.
        """

        user_text = _validate_message_text(
            user_text,
            label="user_text",
        )

        companion_text = (
            _validate_optional_message_text(
                companion_text,
                label="companion_text",
            )
        )

        source = _clean_nonempty_text(
            source,
            label="source",
        )

        kind = _clean_nonempty_text(
            kind,
            label="kind",
        )

        if (
            kind == "conversation"
            and companion_text is None
        ):
            raise ValueError(
                "completed conversation requires "
                "companion_text"
            )

        if completed_at is None:
            completed_at = datetime.now(
                timezone.utc
            )
        else:
            completed_at = _clean_datetime(
                completed_at,
                label="completed_at",
            )

        created_at = completed_at
        timestamp = _datetime_to_text(
            completed_at
        )

        exchange_id = _new_id()

        messages = [
            (
                _new_id(),
                "user",
                user_text,
                0,
            )
        ]

        if companion_text is not None:
            messages.append(
                (
                    _new_id(),
                    "companion",
                    companion_text,
                    1,
                )
            )

        conn = self._connect()

        try:
            conn.execute(
                "BEGIN IMMEDIATE"
            )

            active = conn.execute(
                """
                SELECT exchange_id
                FROM conversation_exchanges
                WHERE state = 'in_progress'
                ORDER BY sequence ASC
                LIMIT 1
                """
            ).fetchone()

            if active is not None:
                raise RuntimeConversationError(
                    "Cannot save a completed exchange "
                    "while an exchange is in progress."
                )

            conn.execute(
                """
                INSERT INTO conversation_exchanges
                (
                    exchange_id,
                    source,
                    kind,
                    state,
                    created_at,
                    completed_at,
                    updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    exchange_id,
                    source,
                    kind,
                    "complete",
                    timestamp,
                    timestamp,
                    timestamp,
                ),
            )

            for (
                message_id,
                role,
                text,
                ordinal,
            ) in messages:
                conn.execute(
                    """
                    INSERT INTO conversation_messages
                    (
                        message_id,
                        exchange_id,
                        role,
                        text,
                        ordinal,
                        created_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        message_id,
                        exchange_id,
                        role,
                        text,
                        ordinal,
                        timestamp,
                    ),
                )

            self._prune_terminal_exchanges(
                conn
            )

            conn.commit()

        except Exception:
            conn.rollback()
            raise

        finally:
            conn.close()

        return ConversationExchangeRecord(
            exchange_id=exchange_id,
            source=source,
            kind=kind,
            state="complete",
            created_at=created_at,
            completed_at=completed_at,
            updated_at=completed_at,
            messages=tuple(
                ConversationMessageRecord(
                    message_id=message_id,
                    exchange_id=exchange_id,
                    role=role,
                    text=text,
                    ordinal=ordinal,
                    created_at=created_at,
                )
                for (
                    message_id,
                    role,
                    text,
                    ordinal,
                ) in messages
            ),
        )

    def seed_greeting_message(
        self,
        greeting_text,
        *,
        source="greeting",
        kind="greeting",
        completed_at=None,
    ):
        """
        Persist the companion's Ready greeting as the first exchange.

        The seeded exchange holds a single companion message and uses
        its own kind so it renders in the visible transcript while
        staying out of model-context history: the context adapter only
        adapts completed conversation/photo exchanges, each of which
        must be a user/companion pair.

        Creation-time seeding only: it is deliberately not guarded
        against an in-progress exchange because a brand-new companion
        cannot have one.
        """

        greeting_text = _validate_message_text(
            greeting_text,
            label="greeting_text",
        )

        source = _clean_nonempty_text(
            source,
            label="source",
        )

        kind = _clean_nonempty_text(
            kind,
            label="kind",
        )

        if completed_at is None:
            completed_at = datetime.now(
                timezone.utc
            )
        else:
            completed_at = _clean_datetime(
                completed_at,
                label="completed_at",
            )

        timestamp = _datetime_to_text(
            completed_at
        )

        exchange_id = _new_id()
        message_id = _new_id()

        conn = self._connect()

        try:
            conn.execute(
                "BEGIN IMMEDIATE"
            )

            conn.execute(
                """
                INSERT INTO conversation_exchanges
                (
                    exchange_id,
                    source,
                    kind,
                    state,
                    created_at,
                    completed_at,
                    updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    exchange_id,
                    source,
                    kind,
                    "complete",
                    timestamp,
                    timestamp,
                    timestamp,
                ),
            )

            conn.execute(
                """
                INSERT INTO conversation_messages
                (
                    message_id,
                    exchange_id,
                    role,
                    text,
                    ordinal,
                    created_at
                )
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    message_id,
                    exchange_id,
                    "companion",
                    greeting_text,
                    0,
                    timestamp,
                ),
            )

            self._prune_terminal_exchanges(
                conn
            )

            conn.commit()

        except Exception:
            conn.rollback()
            raise

        finally:
            conn.close()

        return ConversationExchangeRecord(
            exchange_id=exchange_id,
            source=source,
            kind=kind,
            state="complete",
            created_at=completed_at,
            completed_at=completed_at,
            updated_at=completed_at,
            messages=(
                ConversationMessageRecord(
                    message_id=message_id,
                    exchange_id=exchange_id,
                    role="companion",
                    text=greeting_text,
                    ordinal=0,
                    created_at=completed_at,
                ),
            ),
        )

    def append_companion_message(
        self,
        text,
        *,
        source,
        kind,
        completed_at=None,
    ):
        """Persist a companion-initiated exchange (no user message).

        Proactive messages render in the transcript but stay out of
        model-context history: the context adapter only adapts
        user/companion pairs, and this exchange is companion-only.
        Unlike the greeting seed, this IS guarded against an
        in-progress exchange because it happens mid-session.
        """

        text = _validate_message_text(
            text,
            label="text",
        )

        source = _clean_nonempty_text(
            source,
            label="source",
        )

        kind = _clean_nonempty_text(
            kind,
            label="kind",
        )

        if completed_at is None:
            completed_at = datetime.now(
                timezone.utc
            )
        else:
            completed_at = _clean_datetime(
                completed_at,
                label="completed_at",
            )

        timestamp = _datetime_to_text(
            completed_at
        )

        exchange_id = _new_id()
        message_id = _new_id()

        conn = self._connect()

        try:
            conn.execute(
                "BEGIN IMMEDIATE"
            )

            active = conn.execute(
                """
                SELECT exchange_id
                FROM conversation_exchanges
                WHERE state = 'in_progress'
                ORDER BY sequence ASC
                LIMIT 1
                """
            ).fetchone()

            if active is not None:
                raise RuntimeConversationError(
                    "Cannot append a companion message "
                    "while an exchange is in progress."
                )

            conn.execute(
                """
                INSERT INTO conversation_exchanges
                (
                    exchange_id,
                    source,
                    kind,
                    state,
                    created_at,
                    completed_at,
                    updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    exchange_id,
                    source,
                    kind,
                    "complete",
                    timestamp,
                    timestamp,
                    timestamp,
                ),
            )

            conn.execute(
                """
                INSERT INTO conversation_messages
                (
                    message_id,
                    exchange_id,
                    role,
                    text,
                    ordinal,
                    created_at
                )
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    message_id,
                    exchange_id,
                    "companion",
                    text,
                    0,
                    timestamp,
                ),
            )

            self._prune_terminal_exchanges(
                conn
            )

            conn.commit()

        except Exception:
            conn.rollback()
            raise

        finally:
            conn.close()

        return ConversationExchangeRecord(
            exchange_id=exchange_id,
            source=source,
            kind=kind,
            state="complete",
            created_at=completed_at,
            completed_at=completed_at,
            updated_at=completed_at,
            messages=(
                ConversationMessageRecord(
                    message_id=message_id,
                    exchange_id=exchange_id,
                    role="companion",
                    text=text,
                    ordinal=0,
                    created_at=completed_at,
                ),
            ),
        )

    def proactive_stats(
        self,
        *,
        day_key,
    ):
        """Return (last_proactive_at_or_None, count_on_day_key).

        ``day_key`` is a local date string (YYYY-MM-DD); proactive
        timestamps are compared after converting to local dates, so
        the daily cap follows the user's calendar day, not UTC.
        """

        conn = self._connect()

        try:
            rows = conn.execute(
                """
                SELECT completed_at
                FROM conversation_exchanges
                WHERE kind = 'proactive'
                  AND state = 'complete'
                  AND completed_at IS NOT NULL
                """
            ).fetchall()
        finally:
            conn.close()

        last = None
        count = 0

        for (completed_at,) in rows:
            moment = _datetime_from_text(
                completed_at,
                label="proactive completed time",
            )
            if last is None or moment > last:
                last = moment
            if (
                moment.astimezone().strftime(
                    "%Y-%m-%d"
                )
                == day_key
            ):
                count += 1

        return last, count

    def has_exchange_in_progress(self):
        conn = self._connect()

        try:
            row = conn.execute(
                """
                SELECT 1
                FROM conversation_exchanges
                WHERE state = 'in_progress'
                LIMIT 1
                """
            ).fetchone()
        finally:
            conn.close()

        return row is not None

    def _assemble_exchanges(
        self,
        conn,
        exchange_rows,
    ):
        messages_by_exchange = {}

        if exchange_rows:
            placeholders = ", ".join(
                "?"
                for _ in exchange_rows
            )

            message_rows = conn.execute(
                f"""
                SELECT
                    message_id,
                    exchange_id,
                    role,
                    text,
                    ordinal,
                    created_at
                FROM conversation_messages
                WHERE exchange_id IN ({placeholders})
                ORDER BY sequence ASC
                """,
                [
                    row[0]
                    for row in exchange_rows
                ],
            ).fetchall()

            for row in message_rows:
                message = (
                    ConversationMessageRecord(
                        message_id=row[0],
                        exchange_id=row[1],
                        role=row[2],
                        text=row[3],
                        ordinal=row[4],
                        created_at=(
                            _datetime_from_text(
                                row[5],
                                label=(
                                    "message created_at"
                                ),
                            )
                        ),
                    )
                )

                messages_by_exchange.setdefault(
                    message.exchange_id,
                    [],
                ).append(
                    message
                )

        exchanges = []

        for row in exchange_rows:
            exchange_id = row[0]

            messages = tuple(
                sorted(
                    messages_by_exchange.get(
                        exchange_id,
                        (),
                    ),
                    key=lambda message: (
                        message.ordinal,
                    ),
                )
            )

            exchanges.append(
                ConversationExchangeRecord(
                    exchange_id=exchange_id,
                    source=row[1],
                    kind=row[2],
                    state=row[3],
                    created_at=(
                        _datetime_from_text(
                            row[4],
                            label=(
                                "exchange created_at"
                            ),
                        )
                    ),
                    completed_at=(
                        None
                        if row[5] is None
                        else _datetime_from_text(
                            row[5],
                            label=(
                                "exchange completed_at"
                            ),
                        )
                    ),
                    updated_at=(
                        _datetime_from_text(
                            row[6],
                            label=(
                                "exchange updated_at"
                            ),
                        )
                    ),
                    messages=messages,
                )
            )

        return tuple(
            exchanges
        )

    def load_exchanges(
        self,
    ):
        conn = self._connect()

        try:
            exchange_rows = conn.execute(
                """
                SELECT
                    exchange_id,
                    source,
                    kind,
                    state,
                    created_at,
                    completed_at,
                    updated_at
                FROM conversation_exchanges
                ORDER BY sequence ASC
                """
            ).fetchall()

            return self._assemble_exchanges(
                conn,
                exchange_rows,
            )

        finally:
            conn.close()

    def load_recent_exchanges(
        self,
        limit,
    ):
        """
        Load only the newest bounded window of exchanges.

        Returns exchanges in authoritative repository chronology,
        oldest first, so callers can treat the result exactly like a
        tail slice of load_exchanges().
        """

        if (
            isinstance(
                limit,
                bool,
            )
            or not isinstance(
                limit,
                int,
            )
            or limit < 1
        ):
            raise ValueError(
                "limit must be a positive integer"
            )

        conn = self._connect()

        try:
            exchange_rows = conn.execute(
                """
                SELECT
                    exchange_id,
                    source,
                    kind,
                    state,
                    created_at,
                    completed_at,
                    updated_at
                FROM conversation_exchanges
                ORDER BY sequence DESC
                LIMIT ?
                """,
                (
                    limit,
                ),
            ).fetchall()

            exchange_rows.reverse()

            return self._assemble_exchanges(
                conn,
                exchange_rows,
            )

        finally:
            conn.close()

    def count_messages_before(
        self,
        message_id,
    ):
        """
        Count durable messages strictly older than one anchor message.

        Returns 0 for an unknown anchor rather than failing: callers
        use this for a has-more hint, and an unknown anchor simply
        means there is nothing known to scroll back to.
        """

        message_id = _clean_nonempty_text(
            message_id,
            label="message_id",
        )

        conn = self._connect()

        try:
            anchor = conn.execute(
                """
                SELECT sequence
                FROM conversation_messages
                WHERE message_id = ?
                """,
                (
                    message_id,
                ),
            ).fetchone()

            if anchor is None:
                return 0

            return conn.execute(
                """
                SELECT COUNT(*)
                FROM conversation_messages
                WHERE sequence < ?
                """,
                (
                    anchor[0],
                ),
            ).fetchone()[0]

        finally:
            conn.close()

    def load_messages_before(
        self,
        message_id,
        limit,
    ):
        """
        Load a bounded window of durable messages older than one
        anchor message.

        The anchor is identified by its durable message id. Results
        exclude the anchor and are returned oldest first. An unknown
        anchor id fails closed rather than silently returning an empty
        window.
        """

        message_id = _clean_nonempty_text(
            message_id,
            label="message_id",
        )

        if (
            isinstance(
                limit,
                bool,
            )
            or not isinstance(
                limit,
                int,
            )
            or limit < 1
        ):
            raise ValueError(
                "limit must be a positive integer"
            )

        conn = self._connect()

        try:
            anchor = conn.execute(
                """
                SELECT sequence
                FROM conversation_messages
                WHERE message_id = ?
                """,
                (
                    message_id,
                ),
            ).fetchone()

            if anchor is None:
                raise RuntimeConversationError(
                    "Scrollback anchor message does "
                    "not exist."
                )

            rows = conn.execute(
                """
                SELECT
                    m.message_id,
                    m.exchange_id,
                    m.role,
                    m.text,
                    m.ordinal,
                    m.created_at,
                    e.source,
                    e.kind
                FROM conversation_messages m
                JOIN conversation_exchanges e
                    ON e.exchange_id = m.exchange_id
                WHERE m.sequence < ?
                ORDER BY m.sequence DESC
                LIMIT ?
                """,
                (
                    anchor[0],
                    limit,
                ),
            ).fetchall()

        finally:
            conn.close()

        views = []

        for row in reversed(rows):
            views.append(
                ConversationMessageView(
                    message_id=row[0],
                    exchange_id=row[1],
                    role=row[2],
                    text=row[3],
                    ordinal=row[4],
                    created_at=_datetime_from_text(
                        row[5],
                        label="message created_at",
                    ),
                    exchange_source=row[6],
                    exchange_kind=row[7],
                )
            )

        return tuple(
            views
        )

    def load_messages_after(
        self,
        message_id,
        limit,
    ):
        """
        Load a bounded window of durable messages newer than one
        anchor message.

        The anchor is identified by its durable message id. Results
        exclude the anchor and are returned oldest first. An unknown
        anchor id fails closed rather than silently returning an empty
        window.
        """

        message_id = _clean_nonempty_text(
            message_id,
            label="message_id",
        )

        if (
            isinstance(
                limit,
                bool,
            )
            or not isinstance(
                limit,
                int,
            )
            or limit < 1
        ):
            raise ValueError(
                "limit must be a positive integer"
            )

        conn = self._connect()

        try:
            anchor = conn.execute(
                """
                SELECT sequence
                FROM conversation_messages
                WHERE message_id = ?
                """,
                (
                    message_id,
                ),
            ).fetchone()

            if anchor is None:
                raise RuntimeConversationError(
                    "Scrollback anchor message does "
                    "not exist."
                )

            rows = conn.execute(
                """
                SELECT
                    m.message_id,
                    m.exchange_id,
                    m.role,
                    m.text,
                    m.ordinal,
                    m.created_at,
                    e.source,
                    e.kind
                FROM conversation_messages m
                JOIN conversation_exchanges e
                    ON e.exchange_id = m.exchange_id
                WHERE m.sequence > ?
                ORDER BY m.sequence ASC
                LIMIT ?
                """,
                (
                    anchor[0],
                    limit,
                ),
            ).fetchall()

        finally:
            conn.close()

        views = []

        for row in rows:
            views.append(
                ConversationMessageView(
                    message_id=row[0],
                    exchange_id=row[1],
                    role=row[2],
                    text=row[3],
                    ordinal=row[4],
                    created_at=_datetime_from_text(
                        row[5],
                        label="message created_at",
                    ),
                    exchange_source=row[6],
                    exchange_kind=row[7],
                )
            )

        return tuple(
            views
        )

    def search_messages(
        self,
        query,
        limit=50,
    ):
        """
        Durable messages whose text contains the query, newest first.

        Case-insensitive substring match over the full transcript
        (personal-scale history; no separate index to keep in sync).
        LIKE wildcards in the query are escaped so users search for
        literal text. Returns ConversationMessageView tuples ordered
        newest first, each with a snippet window around the match.
        """

        query = _clean_nonempty_text(
            query,
            label="query",
        )

        if (
            isinstance(
                limit,
                bool,
            )
            or not isinstance(
                limit,
                int,
            )
            or limit < 1
            or limit > 100
        ):
            raise ValueError(
                "limit must be an integer between "
                "1 and 100"
            )

        escaped = (
            query
            .replace("\\", "\\\\")
            .replace("%", "\\%")
            .replace("_", "\\_")
        )

        conn = self._connect()

        try:
            rows = conn.execute(
                """
                SELECT
                    m.message_id,
                    m.exchange_id,
                    m.role,
                    m.text,
                    m.ordinal,
                    m.created_at,
                    e.source,
                    e.kind
                FROM conversation_messages m
                JOIN conversation_exchanges e
                    ON e.exchange_id = m.exchange_id
                WHERE lower(m.text) LIKE
                    lower(?) ESCAPE '\\'
                ORDER BY m.sequence DESC
                LIMIT ?
                """,
                (
                    f"%{escaped}%",
                    limit,
                ),
            ).fetchall()

        finally:
            conn.close()

        views = []

        for row in rows:
            views.append(
                ConversationMessageView(
                    message_id=row[0],
                    exchange_id=row[1],
                    role=row[2],
                    text=row[3],
                    ordinal=row[4],
                    created_at=_datetime_from_text(
                        row[5],
                        label="message created_at",
                    ),
                    exchange_source=row[6],
                    exchange_kind=row[7],
                )
            )

        return tuple(
            views
        )

    def message_view(
        self,
        message_id,
    ):
        """
        One durable message by id, or None when it does not exist.
        """

        message_id = _clean_nonempty_text(
            message_id,
            label="message_id",
        )

        conn = self._connect()

        try:
            row = conn.execute(
                """
                SELECT
                    m.message_id,
                    m.exchange_id,
                    m.role,
                    m.text,
                    m.ordinal,
                    m.created_at,
                    e.source,
                    e.kind
                FROM conversation_messages m
                JOIN conversation_exchanges e
                    ON e.exchange_id = m.exchange_id
                WHERE m.message_id = ?
                """,
                (
                    message_id,
                ),
            ).fetchone()

        finally:
            conn.close()

        if row is None:
            return None

        return ConversationMessageView(
            message_id=row[0],
            exchange_id=row[1],
            role=row[2],
            text=row[3],
            ordinal=row[4],
            created_at=_datetime_from_text(
                row[5],
                label="message created_at",
            ),
            exchange_source=row[6],
            exchange_kind=row[7],
        )

    def count_messages_after(
        self,
        message_id,
    ):
        """
        Count durable messages strictly newer than one anchor message.

        Returns 0 for an unknown anchor rather than failing: callers
        use this for a has-more hint, and an unknown anchor simply
        means there is nothing known to scroll forward to.
        """

        message_id = _clean_nonempty_text(
            message_id,
            label="message_id",
        )

        conn = self._connect()

        try:
            anchor = conn.execute(
                """
                SELECT sequence
                FROM conversation_messages
                WHERE message_id = ?
                """,
                (
                    message_id,
                ),
            ).fetchone()

            if anchor is None:
                return 0

            return conn.execute(
                """
                SELECT COUNT(*)
                FROM conversation_messages
                WHERE sequence > ?
                """,
                (
                    anchor[0],
                ),
            ).fetchone()[0]

        finally:
            conn.close()

    def first_message_at_or_after(
        self,
        target,
    ):
        """
        Return the oldest durable message at or after one instant.

        Timestamps are compared as datetimes rather than text: the
        stored format only keeps microsecond precision when present,
        so lexicographic comparison could mis-order "10:00:00" against
        "10:00:00.5". Returns None when the history ends before the
        target.
        """

        if not isinstance(
            target,
            datetime,
        ):
            raise TypeError(
                "target must be a datetime"
            )

        conn = self._connect()

        try:
            rows = conn.execute(
                """
                SELECT
                    m.message_id,
                    m.exchange_id,
                    m.role,
                    m.text,
                    m.ordinal,
                    m.created_at,
                    e.source,
                    e.kind
                FROM conversation_messages m
                JOIN conversation_exchanges e
                    ON e.exchange_id = m.exchange_id
                ORDER BY m.sequence ASC
                """
            ).fetchall()

        finally:
            conn.close()

        for row in rows:
            created_at = _datetime_from_text(
                row[5],
                label="message created_at",
            )

            if created_at >= target:
                return ConversationMessageView(
                    message_id=row[0],
                    exchange_id=row[1],
                    role=row[2],
                    text=row[3],
                    ordinal=row[4],
                    created_at=created_at,
                    exchange_source=row[6],
                    exchange_kind=row[7],
                )

        return None

    def last_message(
        self,
    ):
        """
        Return the newest durable message, or None when empty.
        """

        conn = self._connect()

        try:
            rows = conn.execute(
                """
                SELECT
                    m.message_id,
                    m.exchange_id,
                    m.role,
                    m.text,
                    m.ordinal,
                    m.created_at,
                    e.source,
                    e.kind
                FROM conversation_messages m
                JOIN conversation_exchanges e
                    ON e.exchange_id = m.exchange_id
                ORDER BY m.sequence DESC
                LIMIT 1
                """
            ).fetchall()

        finally:
            conn.close()

        if not rows:
            return None

        row = rows[0]

        return ConversationMessageView(
            message_id=row[0],
            exchange_id=row[1],
            role=row[2],
            text=row[3],
            ordinal=row[4],
            created_at=_datetime_from_text(
                row[5],
                label="message created_at",
            ),
            exchange_source=row[6],
            exchange_kind=row[7],
        )

    def message_dates(
        self,
    ):
        """
        Return the local calendar days that hold conversation messages.

        Days are returned as "YYYY-MM-DD" strings in ascending order,
        converted to the server's local time - the same local frame the
        date-jump route interprets a picked date in. The browser uses
        this facet to offer only days that actually hold data.
        """

        conn = self._connect()

        try:
            rows = conn.execute(
                """
                SELECT DISTINCT
                    date(created_at, 'localtime') AS day
                FROM conversation_messages
                WHERE day IS NOT NULL
                ORDER BY day ASC
                """
            ).fetchall()

        finally:
            conn.close()

        return tuple(row[0] for row in rows)

    def attach_message_image(
        self,
        message_id,
        artifact_id,
        caption=None,
    ):
        """
        Link one durable gallery artifact to one durable message.

        The link is idempotent: attaching the same artifact to the
        same message twice stores one row. The link cascades with
        its message, but the artifact itself lives in the companion
        gallery and is never deleted by conversation pruning.

        caption records the companion-authored photo marker text
        (schema v4) so model-facing history can reconstruct the
        marker the model actually wrote. It is optional: links made
        before v4, or without marker provenance, store NULL.

        Fails closed when either id does not identify an existing
        row, so a link can never point at a message or artifact that
        this companion does not own.
        """

        message_id = _clean_nonempty_text(
            message_id,
            label="message_id",
        )

        artifact_id = _clean_nonempty_text(
            artifact_id,
            label="artifact_id",
        )

        conn = self._connect()

        try:
            conn.execute(
                "BEGIN IMMEDIATE"
            )

            message_row = conn.execute(
                """
                SELECT 1
                FROM conversation_messages
                WHERE message_id = ?
                """,
                (
                    message_id,
                ),
            ).fetchone()

            if message_row is None:
                raise RuntimeConversationError(
                    "Message does not exist."
                )

            conn.execute(
                """
                INSERT OR IGNORE INTO conversation_message_images
                (
                    message_id,
                    artifact_id,
                    caption
                )
                VALUES (?, ?, ?)
                """,
                (
                    message_id,
                    artifact_id,
                    caption,
                ),
            )

            conn.commit()

        except Exception:
            conn.rollback()
            raise

        finally:
            conn.close()

    def load_message_images(
        self,
        message_id,
    ):
        """
        Load artifact ids linked to one message, oldest link first.
        """

        message_id = _clean_nonempty_text(
            message_id,
            label="message_id",
        )

        conn = self._connect()

        try:
            rows = conn.execute(
                """
                SELECT artifact_id
                FROM conversation_message_images
                WHERE message_id = ?
                ORDER BY sequence ASC
                """,
                (
                    message_id,
                ),
            ).fetchall()

        finally:
            conn.close()

        return tuple(
            row[0]
            for row in rows
        )

    def load_message_images_map(
        self,
        message_ids,
    ):
        """
        Load artifact ids for many messages in one query.

        Returns a mapping of message id to artifact id tuple. Only
        messages with at least one link appear in the mapping.
        """

        message_ids = [
            _clean_nonempty_text(
                message_id,
                label="message_id",
            )
            for message_id in message_ids
        ]

        if not message_ids:
            return {}

        conn = self._connect()

        try:
            placeholders = ", ".join(
                "?"
                for _ in message_ids
            )

            rows = conn.execute(
                f"""
                SELECT
                    message_id,
                    artifact_id
                FROM conversation_message_images
                WHERE message_id IN ({placeholders})
                ORDER BY sequence ASC
                """,
                message_ids,
            ).fetchall()

        finally:
            conn.close()

        images_by_message = {}

        for message_id, artifact_id in rows:
            images_by_message.setdefault(
                message_id,
                [],
            ).append(
                artifact_id
            )

        return {
            message_id: tuple(artifact_ids)
            for message_id, artifact_ids
            in images_by_message.items()
        }

    def load_message_images_with_captions(
        self,
        message_ids,
    ):
        """
        Load artifact ids and photo-marker captions for many messages.

        Returns a mapping of message id to a tuple of
        ``(artifact_id, caption)`` pairs in link order. Captions are
        ``None`` for links made before schema v4. Only messages with
        at least one link appear in the mapping.
        """

        message_ids = [
            _clean_nonempty_text(
                message_id,
                label="message_id",
            )
            for message_id in message_ids
        ]

        if not message_ids:
            return {}

        conn = self._connect()

        try:
            placeholders = ", ".join(
                "?"
                for _ in message_ids
            )

            rows = conn.execute(
                f"""
                SELECT
                    message_id,
                    artifact_id,
                    caption
                FROM conversation_message_images
                WHERE message_id IN ({placeholders})
                ORDER BY sequence ASC
                """,
                message_ids,
            ).fetchall()

        finally:
            conn.close()

        images_by_message = {}

        for message_id, artifact_id, caption in rows:
            images_by_message.setdefault(
                message_id,
                [],
            ).append(
                (artifact_id, caption)
            )

        return {
            message_id: tuple(pairs)
            for message_id, pairs
            in images_by_message.items()
        }

    def attach_message_speech(
        self,
        message_id,
        artifact_id,
    ):
        """
        Link one retained speech artifact to one durable message.

        One message owns at most one retained speech artifact:
        attaching a new artifact replaces the previous link
        (regeneration semantics). The link cascades with its
        message; the artifact file lives in the speech store with an
        independent lifecycle.

        Fails closed when the message does not exist, so a link can
        never point at a message this companion does not own.
        """

        message_id = _clean_nonempty_text(
            message_id,
            label="message_id",
        )

        artifact_id = _clean_nonempty_text(
            artifact_id,
            label="artifact_id",
        )

        conn = self._connect()

        try:
            conn.execute(
                "BEGIN IMMEDIATE"
            )

            message_row = conn.execute(
                """
                SELECT 1
                FROM conversation_messages
                WHERE message_id = ?
                """,
                (
                    message_id,
                ),
            ).fetchone()

            if message_row is None:
                raise RuntimeConversationError(
                    "Message does not exist."
                )

            conn.execute(
                """
                INSERT INTO conversation_message_speech
                (
                    message_id,
                    artifact_id
                )
                VALUES (?, ?)
                ON CONFLICT (message_id) DO UPDATE SET
                    artifact_id = excluded.artifact_id,
                    created_at = CURRENT_TIMESTAMP
                """,
                (
                    message_id,
                    artifact_id,
                ),
            )

            conn.commit()

        except Exception:
            conn.rollback()
            raise

        finally:
            conn.close()

    def load_message_speech(
        self,
        message_id,
    ):
        """
        Load the speech artifact id linked to one message, or None.
        """

        message_id = _clean_nonempty_text(
            message_id,
            label="message_id",
        )

        conn = self._connect()

        try:
            row = conn.execute(
                """
                SELECT artifact_id
                FROM conversation_message_speech
                WHERE message_id = ?
                """,
                (
                    message_id,
                ),
            ).fetchone()

        finally:
            conn.close()

        if row is None:
            return None

        return row[0]

    def load_message_speech_map(
        self,
        message_ids,
    ):
        """
        Load speech artifact ids for many messages in one query.

        Returns a mapping of message id to artifact id. Only
        messages with a speech link appear in the mapping.
        """

        message_ids = [
            _clean_nonempty_text(
                message_id,
                label="message_id",
            )
            for message_id in message_ids
        ]

        if not message_ids:
            return {}

        conn = self._connect()

        try:
            placeholders = ", ".join(
                "?"
                for _ in message_ids
            )

            rows = conn.execute(
                f"""
                SELECT
                    message_id,
                    artifact_id
                FROM conversation_message_speech
                WHERE message_id IN ({placeholders})
                ORDER BY sequence ASC
                """,
                message_ids,
            ).fetchall()

        finally:
            conn.close()

        return {
            message_id: artifact_id
            for message_id, artifact_id in rows
        }

    def load_visible_messages(
        self,
    ):
        return tuple(
            message
            for exchange in self.load_exchanges()
            for message in exchange.messages
        )

    def latest_completed_conversation_at(
        self,
    ):
        conn = self._connect()

        try:
            rows = conn.execute(
                """
                SELECT
                    sequence,
                    completed_at
                FROM conversation_exchanges
                WHERE state = 'complete'
                  AND kind = 'conversation'
                  AND completed_at IS NOT NULL
                """
            ).fetchall()

        finally:
            conn.close()

        if not rows:
            return None

        completed = [
            (
                _datetime_from_text(
                    completed_at,
                    label=(
                        "completed conversation time"
                    ),
                ),
                sequence,
            )
            for sequence, completed_at
            in rows
        ]

        return max(
            completed,
            key=lambda item: (
                item[0],
                item[1],
            ),
        )[0]
