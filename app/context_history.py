from app.context_builder import (
    ContextHistoryExchange,
    ContextHistoryMessage,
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


def _adapt_conversation_exchange(
    exchange,
    photo_message_ids=frozenset(),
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

    companion_content = companion_message.text

    if companion_message.message_id in photo_message_ids:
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

    images_by_message = store.load_message_images_map(
        companion_message_ids
    )

    return context_history_from_exchanges(
        exchanges,
        photo_message_ids=frozenset(images_by_message),
    )
