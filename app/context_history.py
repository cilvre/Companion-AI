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


def _adapt_conversation_exchange(
    exchange,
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
                    content=companion_message.text,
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
                exchange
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
):
    """
    Load retained durable exchanges and adapt eligible conversation
    pairs for deterministic model-context assembly.
    """

    if not isinstance(
        store,
        RuntimeConversationStore,
    ):
        raise TypeError(
            "store must be a "
            "RuntimeConversationStore"
        )

    return context_history_from_exchanges(
        store.load_exchanges()
    )
