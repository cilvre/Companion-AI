from app.context_builder import (
    ContextHistoryExchange,
    ContextHistoryMessage,
)
from app.speech_text import (
    sanitize_text_for_model_history,
)
from app.runtime_conversation import (
    ConversationExchangeRecord,
    RuntimeConversationStore,
)


class ContextHistoryError(RuntimeError):
    """
    Eligible durable conversation data is malformed for inference use.
    """


def _eligible_conversation(
    exchange,
):
    return (
        exchange.state == "complete"
        and exchange.kind == "conversation"
    )


# The note must name the MECHANISM, not just the outcome: models
# imitate their own history, and history shows photo claims without
# the marker that produced them (the marker is stripped at parse
# time). Without the reminder, models copy the claim and skip the
# marker. The wording deliberately avoids literal [photo: ...]
# brackets so an echoed note can never be parsed as a real marker.
PHOTO_EVENT_ANNOTATION = (
    "\n\n[Note: you sent a photo with this message by writing "
    "a photo marker (the word photo, a colon, and a short "
    "caption inside square brackets). The marker was stripped "
    "from this message after sending, so it does not appear in "
    "your history - that is the system working, not you "
    "imagining it. The photo was real and the user received it. "
    "To send another photo, write the marker again.]"
)


def reconstruct_photo_marker(caption):
    """
    Rebuild the literal photo marker the companion originally wrote.

    The marker is stripped from stored text at parse time, so durable
    history shows the companion claiming a photo without the syntax
    that made it real. Models imitate their own history: they copy the
    claim and skip the mechanism. Restoring the marker in model-facing
    history teaches the cause, not just the outcome.

    Returns None for a missing or blank caption so callers can fall
    back to the outcome-only annotation.
    """

    if not isinstance(caption, str):
        return None

    caption = caption.strip()

    if not caption:
        return None

    return f"[photo: {caption}]"


def _adapt_conversation_exchange(
    exchange,
    photo_message_ids=frozenset(),
    photo_captions=None,
):
    if exchange.completed_at is None:
        raise ContextHistoryError(
            "Completed conversation is missing "
            "completed_at."
        )

    messages = tuple(
        exchange.messages
    )

    if len(messages) != 2:
        raise ContextHistoryError(
            "Completed conversation must contain "
            "exactly two messages."
        )

    user_message, companion_message = (
        messages
    )

    if (
        user_message.role != "user"
        or user_message.ordinal != 0
        or companion_message.role != "companion"
        or companion_message.ordinal != 1
    ):
        raise ContextHistoryError(
            "Completed conversation must contain "
            "ordinal-0 user and ordinal-1 companion "
            "messages."
        )

    if (
        user_message.exchange_id
        != exchange.exchange_id
        or companion_message.exchange_id
        != exchange.exchange_id
    ):
        raise ContextHistoryError(
            "Conversation message exchange identity "
            "does not match its owning exchange."
        )

    if (
        user_message.message_id
        == companion_message.message_id
    ):
        raise ContextHistoryError(
            "Conversation message ids must be distinct."
        )

    # The model must not see its own emotes: history imitation
    # amplifies them turn over turn. Display keeps the original;
    # only this model-facing view is sanitized.
    companion_content = sanitize_text_for_model_history(
        companion_message.text
    )

    if companion_message.message_id in photo_message_ids:
        marker = reconstruct_photo_marker(
            (photo_captions or {}).get(
                companion_message.message_id
            )
        )

        if marker is not None:
            # The restored marker is self-evident in history, so the
            # outcome-only note is deliberately not added on top: it
            # would contradict the marker it describes.
            companion_content += marker
        else:
            # Legacy link (pre-v4) or no marker provenance.
            companion_content += PHOTO_EVENT_ANNOTATION

    try:
        return ContextHistoryExchange(
            exchange_id=exchange.exchange_id,
            messages=(
                ContextHistoryMessage(
                    role="user",
                    content=user_message.text,
                    message_id=(
                        user_message.message_id
                    ),
                ),
                ContextHistoryMessage(
                    role="assistant",
                    content=companion_content,
                    message_id=(
                        companion_message.message_id
                    ),
                ),
            ),
        )
    except (
        TypeError,
        ValueError,
    ) as exc:
        raise ContextHistoryError(
            "Completed conversation contains "
            "invalid context data."
        ) from exc


def context_history_from_exchanges(
    exchanges,
    photo_message_ids=None,
    photo_captions=None,
):
    """
    Convert retained durable records into eligible inference history.

    Input order is authoritative repository chronology and is preserved.
    Only completed normal conversations become model dialogue.
    """

    exchanges = tuple(
        exchanges
    )

    if not all(
        isinstance(
            exchange,
            ConversationExchangeRecord,
        )
        for exchange in exchanges
    ):
        raise TypeError(
            "exchanges must contain "
            "ConversationExchangeRecord records"
        )

    history = []
    seen_exchange_ids = set()

    for exchange in exchanges:
        if not _eligible_conversation(
            exchange
        ):
            continue

        if exchange.exchange_id in (
            seen_exchange_ids
        ):
            raise ContextHistoryError(
                "Eligible conversation exchange ids "
                "must be unique."
            )

        adapted = (
            _adapt_conversation_exchange(
                exchange,
                photo_message_ids=(
                    photo_message_ids
                    or frozenset()
                ),
                photo_captions=photo_captions,
            )
        )

        history.append(
            adapted
        )

        seen_exchange_ids.add(
            exchange.exchange_id
        )

    return tuple(
        history
    )


def load_context_history(
    store,
    max_exchanges=None,
):
    """
    Load retained durable exchanges and adapt eligible conversation
    pairs for deterministic model-context assembly.

    max_exchanges bounds the window to the most recent N exchanges
    (None = unbounded). The slice happens before eligibility filtering,
    so the cap counts stored exchanges, not adapted ones.
    """

    if not isinstance(
        store,
        RuntimeConversationStore,
    ):
        raise TypeError(
            "store must be a "
            "RuntimeConversationStore"
        )

    exchanges = store.load_exchanges()

    if max_exchanges is not None:
        max_exchanges = int(max_exchanges)

        if max_exchanges < 0:
            raise ValueError(
                "max_exchanges must not be negative"
            )

        exchanges = exchanges[-max_exchanges:] if max_exchanges else ()

    companion_message_ids = [
        companion_message.message_id
        for exchange in exchanges
        if _eligible_conversation(exchange)
        for companion_message in exchange.messages
        if companion_message.role == "companion"
        and companion_message.message_id is not None
    ]

    images_by_message = store.load_message_images_with_captions(
        companion_message_ids
    )

    photo_captions = {
        message_id: next(
            (
                caption
                for _artifact_id, caption in pairs
                if caption
            ),
            None,
        )
        for message_id, pairs in images_by_message.items()
    }

    return context_history_from_exchanges(
        exchanges,
        photo_message_ids=frozenset(images_by_message),
        photo_captions=photo_captions,
    )
