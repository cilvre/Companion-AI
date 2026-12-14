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
from app.photo_markers import (
    reconstruct_photo_marker,
)
from app.runtime_conversation import (
    RuntimeConversationError,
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
    created_at: str | None = None


# Bounded startup restore window. Durable text history is retained
# indefinitely, so opening a companion loads only the newest exchanges
# and older history is fetched on scroll instead of all at once.
DEFAULT_RESTORE_EXCHANGE_LIMIT = 100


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
        restore_exchange_limit=(
            DEFAULT_RESTORE_EXCHANGE_LIMIT
        ),
    ):
        if (
            isinstance(
                restore_exchange_limit,
                bool,
            )
            or not isinstance(
                restore_exchange_limit,
                int,
            )
            or restore_exchange_limit < 1
        ):
            raise ValueError(
                "restore_exchange_limit must be "
                "a positive integer"
            )

        self._lock = RLock()
        self._transcript = []
        self._next_entry_id = 1
        self._runtime_db = runtime_db
        self._runtime_store = None
        self._runtime_opened = (
            runtime_db is None
        )
        self._restore_exchange_limit = (
            restore_exchange_limit
        )
        self._older_available = False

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

        exchanges = store.load_recent_exchanges(
            self._restore_exchange_limit
        )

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
                        created_at=(
                            message.created_at.isoformat()
                        ),
                    )
                )

                next_entry_id += 1

        self._older_available = self._compute_older_available(
            store,
            restored,
        )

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

    @staticmethod
    def _compute_older_available(
        store,
        restored_entries,
    ):
        if not restored_entries:
            return False

        first_message_id = next(
            (
                entry.message_id
                for entry in restored_entries
                if entry.message_id is not None
            ),
            None,
        )

        if first_message_id is None:
            return False

        return (
            store.count_messages_before(
                first_message_id
            )
            > 0
        )

    @property
    def older_available(self) -> bool:
        with self._lock:
            self._ensure_runtime_opened()
            return self._older_available

    def older_messages(
        self,
        before_message_id,
        *,
        limit=100,
    ):
        """
        Load a bounded window of durable messages older than the
        given anchor message.

        Returns (entries, has_more). Entries are oldest first and are
        plain presentation dictionaries; they do not consume or affect
        the local presentation cursor used by entries_after().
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
            or limit > 200
        ):
            raise ValueError(
                "limit must be an integer between "
                "1 and 200"
            )

        with self._lock:
            self._ensure_runtime_opened()

            if self._runtime_store is None:
                return (), False

            views = (
                self._runtime_store
                .load_messages_before(
                    before_message_id,
                    limit,
                )
            )

            if not views:
                return (), False

            has_more = (
                self._runtime_store
                .count_messages_before(
                    views[0].message_id
                )
                > 0
            )

            entries = tuple(
                {
                    "message_id": view.message_id,
                    "exchange_id": view.exchange_id,
                    "role": view.role,
                    "text": view.text,
                    "turn_source": view.exchange_source,
                    "kind": view.exchange_kind,
                    "created_at": (
                        view.created_at.isoformat()
                    ),
                }
                for view in views
            )

            return entries, has_more

    def _append_entry(
        self,
        *,
        role: str,
        text: str,
        turn_source: str,
        kind: str,
        message_id: str | None = None,
        exchange_id: str | None = None,
        created_at: str | None = None,
    ) -> TranscriptEntry:
        entry = TranscriptEntry(
            id=self._next_entry_id,
            role=role,
            text=text,
            turn_source=turn_source,
            kind=kind,
            message_id=message_id,
            exchange_id=exchange_id,
            created_at=(
                created_at
                if created_at is not None
                else datetime.now(
                    timezone.utc
                ).isoformat()
            ),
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
        # Durable text history is retained indefinitely, so a completed
        # or terminal exchange only ever adds messages. Append the new
        # messages directly instead of reloading the whole durable
        # transcript after every turn. Duplicate message ids are
        # skipped so a message already present from restore or an
        # earlier partial record is never added twice.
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
                created_at=(
                    message.created_at.isoformat()
                ),
            )

            existing_message_ids.add(
                message.message_id
            )

    @property
    def runtime_store(self):
        """Durable store once opened (None in legacy in-memory mode)."""
        with self._lock:
            self._ensure_runtime_opened()
            return self._runtime_store

    def append_proactive_message(self, text, completed_at=None):
        """Persist + transcript-append a companion-initiated message.

        Used by the proactive scheduler. Returns the durable exchange
        record (its message id feeds speech attachment), or None when
        the durable store is unavailable (legacy mode is unsupported
        for proactive turns: the scheduler never starts there).
        """

        with self._lock:
            self._ensure_runtime_opened()

            if self._runtime_store is None:
                return None

            exchange = (
                self._runtime_store
                .append_companion_message(
                    text,
                    source="proactive",
                    kind="proactive",
                    completed_at=completed_at,
                )
            )

            self._append_exchange_record(exchange)

            return exchange

    def submit(
        self,
        user_text: str,
        *,
        source: str = "text",
        image=None,
    ) -> CompanionTurn:
        with self._lock:
            self._ensure_runtime_opened()

            if self._runtime_store is None:
                legacy_kwargs = {}
                if image is not None:
                    legacy_kwargs["image"] = image
                turn = process_companion_turn(
                    user_text,
                    source=source,
                    **legacy_kwargs,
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

            if image is not None:
                processing_kwargs["image"] = image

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
                    "photo",
                    "no_response",
                }
            ):
                self._restored_temporal_pending = False

            companion_text = turn.response_text

            if (
                companion_text is None
                and turn.kind == "photo"
                and turn.photo_requests
            ):
                # A photo-only turn has no prose, but the images need
                # a companion message to live on. The reconstructed
                # markers become that message's durable text: the web
                # strips them for display, model-facing history shows
                # the mechanism verbatim, and the photo thread finally
                # has something to attach to.
                companion_text = "\n".join(
                    marker
                    for marker in (
                        reconstruct_photo_marker(description)
                        for description in turn.photo_requests
                    )
                    if marker is not None
                ) or None

            completed = (
                self._runtime_store
                .complete_exchange(
                    begun.exchange_id,
                    companion_text,
                    kind=turn.kind,
                )
            )

            self._append_exchange_record(
                completed
            )

            return turn

    def attach_last_image_to_message(self, artifact_id, caption=None):
        """Link a gallery artifact to the newest durable companion message.

        Used by the photo path right after a turn completes: the
        artifact is attached to the companion message that just
        landed, so the transcript's image enrichment picks it up on
        the browser's next poll. Fails soft (returns False) when no
        durable store or no durable companion message exists.
        """

        with self._lock:
            self._ensure_runtime_opened()

            if self._runtime_store is None:
                return False

            message_id = None

            for entry in reversed(self._transcript):
                if (
                    entry.role == "companion"
                    and entry.message_id is not None
                ):
                    message_id = entry.message_id
                    break

            if message_id is None:
                return False

            try:
                self._runtime_store.attach_message_image(
                    message_id,
                    artifact_id,
                    caption=caption,
                )
            except Exception:
                return False

            return True

    def attach_image_to_last_user_message(
        self,
        artifact_id,
        caption=None,
    ):
        """Link an uploaded image to the newest durable user message.

        Mirror of attach_last_image_to_message for user-attached
        images (M14 F2): the upload belongs to the turn the user just
        sent, so the transcript shows it on their own bubble. Fails
        soft like its companion method.
        """

        with self._lock:
            self._ensure_runtime_opened()

            if self._runtime_store is None:
                return False

            message_id = None

            for entry in reversed(self._transcript):
                if (
                    entry.role == "user"
                    and entry.message_id is not None
                ):
                    message_id = entry.message_id
                    break

            if message_id is None:
                return False

            try:
                self._runtime_store.attach_message_image(
                    message_id,
                    artifact_id,
                    caption=caption,
                )
            except Exception:
                return False

            return True

    def message_images_map(self, message_ids):
        """
        Map message id to linked gallery artifact ids.

        Returns an empty mapping when no durable store exists or no
        message carries a link. Only messages with at least one link
        appear in the mapping.
        """

        with self._lock:
            self._ensure_runtime_opened()

            if self._runtime_store is None:
                return {}

            return self._runtime_store.load_message_images_map(
                message_ids
            )

    def attach_last_speech_to_message(self, artifact_id):
        """Link a retained speech artifact to the newest durable companion message.

        Used by the speech path right after a turn's audio is stored:
        the artifact is attached to the companion message that just
        landed, so the transcript's speech enrichment picks it up on
        the browser's next poll. Fails soft (returns False) when no
        durable store or no durable companion message exists.
        """

        with self._lock:
            self._ensure_runtime_opened()

            if self._runtime_store is None:
                return False

            message_id = None

            for entry in reversed(self._transcript):
                if (
                    entry.role == "companion"
                    and entry.message_id is not None
                ):
                    message_id = entry.message_id
                    break

            if message_id is None:
                return False

            try:
                self._runtime_store.attach_message_speech(
                    message_id,
                    artifact_id,
                )
            except Exception:
                return False

            return True

    def last_companion_message_id(self):
        """Message id of the newest durable companion transcript entry.

        Used to bind a turn's speech to its own message at synthesis
        start: by synthesis end a newer turn may already have landed,
        and "newest companion message" would then point at the wrong
        one (live-test finding: an interrupted reply's audio attached
        to the following message and was replaced there).
        """

        with self._lock:
            self._ensure_runtime_opened()

            for entry in reversed(self._transcript):
                if (
                    entry.role == "companion"
                    and entry.message_id is not None
                ):
                    return entry.message_id
            return None

    def attach_speech_to_message(self, message_id, artifact_id):
        """Link a retained speech artifact to one specific durable message.

        Used by regeneration: the new artifact replaces the link on
        the message the user regenerated, whatever its position in
        the transcript. Fails soft when no durable store exists.
        """

        with self._lock:
            self._ensure_runtime_opened()

            if self._runtime_store is None:
                return False

            try:
                self._runtime_store.attach_message_speech(
                    message_id,
                    artifact_id,
                )
            except Exception:
                return False

            return True

    def companion_message_text(self, message_id):
        """Text of one durable companion message, or None if absent.

        Regeneration re-synthesizes the message the user chose, so
        the handler needs its stored text and must confirm the
        message belongs to the companion (not the user).
        """

        with self._lock:
            self._ensure_runtime_opened()

            if self._runtime_store is None:
                return None

            try:
                messages = (
                    self._runtime_store.load_visible_messages()
                )
            except Exception:
                return None

        for message in messages:
            if (
                message.message_id == message_id
                and message.role == "companion"
            ):
                return message.text

        return None

    def message_speech_map(self, message_ids):
        """
        Map message id to its linked speech artifact id.

        Returns an empty mapping when no durable store exists or no
        message carries a speech link. Only messages with a link
        appear in the mapping.
        """

        with self._lock:
            self._ensure_runtime_opened()

            if self._runtime_store is None:
                return {}

            return self._runtime_store.load_message_speech_map(
                message_ids
            )

    def transcript(self) -> tuple[TranscriptEntry, ...]:
        with self._lock:
            self._ensure_runtime_opened()
            return tuple(self._transcript)

    def newer_messages(
        self,
        after_message_id,
        *,
        limit=100,
    ):
        """
        Load a bounded window of durable messages newer than the
        given anchor message.

        Returns (entries, has_more). Entries are oldest first and are
        plain presentation dictionaries; they do not consume or affect
        the local presentation cursor used by entries_after().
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
            or limit > 200
        ):
            raise ValueError(
                "limit must be an integer between "
                "1 and 200"
            )

        with self._lock:
            self._ensure_runtime_opened()

            if self._runtime_store is None:
                return (), False

            views = (
                self._runtime_store
                .load_messages_after(
                    after_message_id,
                    limit,
                )
            )

            if not views:
                return (), False

            has_more = (
                self._runtime_store
                .count_messages_after(
                    views[-1].message_id
                )
                > 0
            )

            entries = tuple(
                {
                    "message_id": view.message_id,
                    "exchange_id": view.exchange_id,
                    "role": view.role,
                    "text": view.text,
                    "turn_source": view.exchange_source,
                    "kind": view.exchange_kind,
                    "created_at": (
                        view.created_at.isoformat()
                    ),
                }
                for view in views
            )

            return entries, has_more

    def jump_to_time(
        self,
        target,
        *,
        limit=100,
    ):
        """
        Load a bounded transcript window around one instant.

        The window starts at the oldest message at or after the
        target and extends forward up to the limit; when fewer
        messages exist after the target, the window reaches backwards
        so a jump near the newest history still fills the screen.
        A target past the newest message lands on the newest window.

        Returns (entries, has_older, has_newer). Entries are oldest
        first presentation dictionaries and do not affect the live
        presentation cursor.
        """

        if not isinstance(
            target,
            datetime,
        ):
            raise TypeError(
                "target must be a datetime"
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
            or limit > 200
        ):
            raise ValueError(
                "limit must be an integer between "
                "1 and 200"
            )

        target = target.astimezone(timezone.utc)

        with self._lock:
            self._ensure_runtime_opened()

            if self._runtime_store is None:
                return (), False, False

            anchor = (
                self._runtime_store
                .first_message_at_or_after(
                    target
                )
            )

            if anchor is None:
                anchor = (
                    self._runtime_store
                    .last_message()
                )

                if anchor is None:
                    return (), False, False

                views = [
                    *self._runtime_store
                    .load_messages_before(
                        anchor.message_id,
                        limit - 1,
                    ),
                    anchor,
                ]
            else:
                views = [
                    anchor,
                    *self._runtime_store
                    .load_messages_after(
                        anchor.message_id,
                        limit - 1,
                    ),
                ]

                if len(views) < limit:
                    earlier = (
                        self._runtime_store
                        .load_messages_before(
                            anchor.message_id,
                            limit - len(views),
                        )
                    )

                    views = [*earlier, *views]

            has_older = (
                self._runtime_store
                .count_messages_before(
                    views[0].message_id
                )
                > 0
            )

            has_newer = (
                self._runtime_store
                .count_messages_after(
                    views[-1].message_id
                )
                > 0
            )

            entries = tuple(
                {
                    "message_id": view.message_id,
                    "exchange_id": view.exchange_id,
                    "role": view.role,
                    "text": view.text,
                    "turn_source": view.exchange_source,
                    "kind": view.exchange_kind,
                    "created_at": (
                        view.created_at.isoformat()
                    ),
                }
                for view in views
            )

            return entries, has_older, has_newer

    def search_messages(
        self,
        query,
        *,
        limit=50,
    ):
        """
        Transcript messages containing the query, newest first.

        Returns presentation dicts (message_id, role, created_at,
        snippet) where snippet is a short window of the message text
        centered on the first case-insensitive match, so the UI can
        show context without shipping whole messages.
        """

        if not query or not query.strip():
            return ()

        with self._lock:
            self._ensure_runtime_opened()

            if self._runtime_store is None:
                return ()

            views = self._runtime_store.search_messages(
                query.strip(),
                limit=limit,
            )

        needle = query.strip().lower()

        results = []

        for view in views:
            text = view.text
            lowered = text.lower()
            position = lowered.find(needle)

            if position < 0:
                snippet = text[:160]
            else:
                start = max(0, position - 60)
                end = min(len(text), position + len(needle) + 100)
                snippet = (
                    ("..." if start > 0 else "")
                    + text[start:end]
                    + ("..." if end < len(text) else "")
                )

            results.append(
                {
                    "message_id": view.message_id,
                    "role": view.role,
                    "created_at": view.created_at.isoformat(),
                    "snippet": snippet,
                }
            )

        return tuple(results)

    def jump_to_message(
        self,
        message_id,
        *,
        limit=100,
    ):
        """
        Load a bounded transcript window centered on one message.

        The hit sits at the window center so users land inside the
        surrounding conversation, not at its edge. Returns
        (entries, has_older, has_newer) like jump_to_time; raises
        RuntimeConversationError for an unknown message id.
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
            or limit > 200
        ):
            raise ValueError(
                "limit must be an integer between "
                "1 and 200"
            )

        with self._lock:
            self._ensure_runtime_opened()

            if self._runtime_store is None:
                raise RuntimeConversationError(
                    "No durable conversation is available."
                )

            anchor = self._runtime_store.message_view(
                message_id
            )

            if anchor is None:
                raise RuntimeConversationError(
                    "That message no longer exists."
                )

            before = (limit - 1) // 2
            after = limit - 1 - before

            earlier = self._runtime_store.load_messages_before(
                anchor.message_id,
                before,
            )
            later = self._runtime_store.load_messages_after(
                anchor.message_id,
                after,
            )

            # Fill the unused side so a hit near either end still
            # fills the screen.
            if len(earlier) < before:
                later = [
                    *later,
                    *self._runtime_store.load_messages_after(
                        later[-1].message_id if later
                        else anchor.message_id,
                        before - len(earlier),
                    ),
                ]
            elif len(later) < after:
                earlier = [
                    *self._runtime_store.load_messages_before(
                        earlier[0].message_id if earlier
                        else anchor.message_id,
                        after - len(later),
                    ),
                    *earlier,
                ]

            views = [*earlier, anchor, *later]

            has_older = (
                self._runtime_store.count_messages_before(
                    views[0].message_id
                )
                > 0
            )

            has_newer = (
                self._runtime_store.count_messages_after(
                    views[-1].message_id
                )
                > 0
            )

            entries = tuple(
                {
                    "message_id": view.message_id,
                    "exchange_id": view.exchange_id,
                    "role": view.role,
                    "text": view.text,
                    "turn_source": view.exchange_source,
                    "kind": view.exchange_kind,
                    "created_at": (
                        view.created_at.isoformat()
                    ),
                }
                for view in views
            )

            return entries, has_older, has_newer

    def available_dates(self):
        """
        Return the local calendar days that hold durable messages.

        Returns a tuple of "YYYY-MM-DD" strings in ascending order,
        or an empty tuple when no durable history exists. The
        date-jump calendar uses this to highlight only days with data.
        """

        with self._lock:
            self._ensure_runtime_opened()

            if self._runtime_store is None:
                return ()

            return self._runtime_store.message_dates()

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

    def entries_at_or_after(
        self,
        entry_id: int,
    ) -> tuple[TranscriptEntry, ...]:
        """Entries with id >= entry_id (inclusive window).

        Used by the transcript poll's media re-check: a message's
        images or speech can attach seconds after the entry first
        streamed, so the poll re-reads a small inclusive tail to
        catch late media on rows it already rendered.
        """

        if not isinstance(entry_id, int):
            raise TypeError(
                "entry_id must be an integer"
            )

        with self._lock:
            self._ensure_runtime_opened()

            return tuple(
                entry
                for entry in self._transcript
                if entry.id >= entry_id
            )


ACTIVE_SESSION = CompanionSession(
    runtime_db=(
        ACTIVE_COMPANION.runtime_db_path
    ),
)
