from collections.abc import Callable
from dataclasses import dataclass


MODEL_ROLES = frozenset(
    {
        "system",
        "user",
        "assistant",
    }
)


class ContextBudgetError(ValueError):
    """
    Raised when mandatory model context cannot fit its declared budget.
    """


def _required_text(
    value,
    *,
    label,
):
    if not isinstance(value, str):
        raise TypeError(
            f"{label} must be a string"
        )

    if not value.strip():
        raise ValueError(
            f"{label} must not be blank"
        )

    # Preserve caller text exactly. Model context should not silently
    # rewrite visible conversation or authored prompt material.
    return value


def _identifier(
    value,
    *,
    label,
    optional=False,
):
    if value is None and optional:
        return None

    if not isinstance(value, str):
        raise TypeError(
            f"{label} must be a string"
        )

    cleaned = value.strip()

    if not cleaned:
        raise ValueError(
            f"{label} must not be blank"
        )

    return cleaned


def _nonnegative_integer(
    value,
    *,
    label,
):
    if (
        isinstance(value, bool)
        or not isinstance(value, int)
    ):
        raise TypeError(
            f"{label} must be an integer"
        )

    if value < 0:
        raise ValueError(
            f"{label} must not be negative"
        )

    return value


@dataclass(frozen=True)
class ContextMessage:
    """
    One model-bound message plus internal source identity.

    Only role/content are serialized to the provider. The remaining
    fields exist so context decisions remain testable and diagnosable
    without embedding bookkeeping into conversation text.
    """

    role: str
    content: str
    source: str
    exchange_id: str | None = None
    message_id: str | None = None

    def __post_init__(self):
        if self.role not in MODEL_ROLES:
            raise ValueError(
                "role must be system, user, or assistant"
            )

        _required_text(
            self.content,
            label="content",
        )

        object.__setattr__(
            self,
            "source",
            _identifier(
                self.source,
                label="source",
            ),
        )

        object.__setattr__(
            self,
            "exchange_id",
            _identifier(
                self.exchange_id,
                label="exchange_id",
                optional=True,
            ),
        )

        object.__setattr__(
            self,
            "message_id",
            _identifier(
                self.message_id,
                label="message_id",
                optional=True,
            ),
        )

    def to_provider_message(self):
        return {
            "role": self.role,
            "content": self.content,
        }


@dataclass(frozen=True)
class ContextSystemFragment:
    """
    Optional hidden runtime instruction.

    Examples include elapsed-time awareness or turn-specific guidance.
    These remain system context rather than fabricated visible dialogue.
    """

    source: str
    content: str

    def __post_init__(self):
        object.__setattr__(
            self,
            "source",
            _identifier(
                self.source,
                label="source",
            ),
        )

        _required_text(
            self.content,
            label="content",
        )


@dataclass(frozen=True)
class ContextHistoryMessage:
    role: str
    content: str
    message_id: str | None = None

    def __post_init__(self):
        if self.role not in {
            "user",
            "assistant",
        }:
            raise ValueError(
                "history role must be user or assistant"
            )

        _required_text(
            self.content,
            label="content",
        )

        object.__setattr__(
            self,
            "message_id",
            _identifier(
                self.message_id,
                label="message_id",
                optional=True,
            ),
        )


@dataclass(frozen=True)
class ContextHistoryExchange:
    """
    One eligible completed normal conversation exchange.

    The retrieval boundary decides which durable exchanges are eligible.
    The context builder requires each supplied history unit to be a
    complete user/assistant pair so budgeting can never orphan half of
    a conversation.
    """

    exchange_id: str
    messages: tuple[ContextHistoryMessage, ...]

    def __post_init__(self):
        object.__setattr__(
            self,
            "exchange_id",
            _identifier(
                self.exchange_id,
                label="exchange_id",
            ),
        )

        messages = tuple(
            self.messages
        )

        if (
            len(messages) != 2
            or not all(
                isinstance(
                    message,
                    ContextHistoryMessage,
                )
                for message in messages
            )
            or tuple(
                message.role
                for message in messages
            )
            != (
                "user",
                "assistant",
            )
        ):
            raise ValueError(
                "history exchange must contain exactly "
                "one user message followed by one "
                "assistant message"
            )

        object.__setattr__(
            self,
            "messages",
            messages,
        )


@dataclass(frozen=True)
class ContextBuildResult:
    messages: tuple[ContextMessage, ...]
    input_token_budget: int
    used_input_tokens: int
    included_history_exchange_ids: tuple[str, ...]
    omitted_history_exchange_ids: tuple[str, ...]
    included_system_sources: tuple[str, ...]
    omitted_system_sources: tuple[str, ...]

    @property
    def remaining_input_tokens(self):
        return (
            self.input_token_budget
            - self.used_input_tokens
        )

    def to_provider_messages(self):
        return tuple(
            message.to_provider_message()
            for message in self.messages
        )


def _count_context(
    counter,
    messages,
):
    value = counter(
        tuple(
            messages
        )
    )

    if (
        isinstance(value, bool)
        or not isinstance(value, int)
    ):
        raise TypeError(
            "count_context_tokens must return "
            "an integer"
        )

    if value < 0:
        raise ValueError(
            "count_context_tokens must not "
            "return a negative value"
        )

    return value


def _history_messages(
    exchange,
):
    return tuple(
        ContextMessage(
            role=message.role,
            content=message.content,
            source="recent_conversation",
            exchange_id=exchange.exchange_id,
            message_id=message.message_id,
        )
        for message in exchange.messages
    )


def _compose_context_messages(
    *,
    system_message,
    included_fragments,
    selected_history_reverse,
    current_user_message,
):
    emitted = [
        system_message,
    ]

    emitted.extend(
        included_fragments
    )

    for _exchange, messages in reversed(
        selected_history_reverse
    ):
        emitted.extend(
            messages
        )

    emitted.append(
        current_user_message
    )

    return tuple(
        emitted
    )


def build_context(
    *,
    system_prompt: str,
    current_user_text: str,
    history_exchanges=(),
    system_fragments=(),
    context_window_tokens: int,
    reserved_response_tokens: int,
    safety_tokens: int,
    count_context_tokens: Callable[
        [tuple[ContextMessage, ...]],
        int,
    ],
) -> ContextBuildResult:
    """
    Deterministically assemble model input under an explicit budget.

    history_exchanges must be ordered oldest to newest.

    Mandatory:
      - base system prompt
      - current user turn

    Optional priority:
      1. hidden system fragments, in caller order
      2. most recent complete conversation exchanges

    Every budget decision counts the complete ordered candidate model
    context. This allows provider-specific prompt templates and message
    boundary overhead to be represented exactly.

    History is admitted newest-first but emitted chronologically.
    If one older exchange does not fit, selection stops there rather
    than skipping around it to insert even older conversation.
    """

    if not callable(
        count_context_tokens
    ):
        raise TypeError(
            "count_context_tokens must be callable"
        )

    context_window_tokens = (
        _nonnegative_integer(
            context_window_tokens,
            label="context_window_tokens",
        )
    )

    reserved_response_tokens = (
        _nonnegative_integer(
            reserved_response_tokens,
            label="reserved_response_tokens",
        )
    )

    safety_tokens = (
        _nonnegative_integer(
            safety_tokens,
            label="safety_tokens",
        )
    )

    input_budget = (
        context_window_tokens
        - reserved_response_tokens
        - safety_tokens
    )

    if input_budget <= 0:
        raise ContextBudgetError(
            "No model-input budget remains after "
            "response and safety reservations."
        )

    system_message = ContextMessage(
        role="system",
        content=_required_text(
            system_prompt,
            label="system_prompt",
        ),
        source="system_prompt",
    )

    current_user_message = ContextMessage(
        role="user",
        content=_required_text(
            current_user_text,
            label="current_user_text",
        ),
        source="current_user",
    )

    required_messages = (
        system_message,
        current_user_message,
    )

    required_tokens = _count_context(
        count_context_tokens,
        required_messages,
    )

    if required_tokens > input_budget:
        raise ContextBudgetError(
            "Mandatory system prompt and current user "
            "turn exceed the available model-input budget."
        )

    fragments = tuple(
        system_fragments
    )

    if not all(
        isinstance(
            fragment,
            ContextSystemFragment,
        )
        for fragment in fragments
    ):
        raise TypeError(
            "system_fragments must contain "
            "ContextSystemFragment records"
        )

    history = tuple(
        history_exchanges
    )

    if not all(
        isinstance(
            exchange,
            ContextHistoryExchange,
        )
        for exchange in history
    ):
        raise TypeError(
            "history_exchanges must contain "
            "ContextHistoryExchange records"
        )

    exchange_ids = [
        exchange.exchange_id
        for exchange in history
    ]

    if len(exchange_ids) != len(
        set(exchange_ids)
    ):
        raise ValueError(
            "history exchange ids must be unique"
        )

    used_tokens = required_tokens

    included_fragments = []
    omitted_fragment_sources = []

    for fragment in fragments:
        message = ContextMessage(
            role="system",
            content=fragment.content,
            source=fragment.source,
        )

        candidate_fragments = (
            *included_fragments,
            message,
        )

        candidate_messages = (
            _compose_context_messages(
                system_message=system_message,
                included_fragments=(
                    candidate_fragments
                ),
                selected_history_reverse=(),
                current_user_message=(
                    current_user_message
                ),
            )
        )

        candidate_tokens = _count_context(
            count_context_tokens,
            candidate_messages,
        )

        if candidate_tokens <= input_budget:
            included_fragments.append(
                message
            )
            used_tokens = candidate_tokens
        else:
            omitted_fragment_sources.append(
                fragment.source
            )

    selected_history_reverse = []

    for exchange in reversed(
        history
    ):
        messages = _history_messages(
            exchange
        )

        candidate_history_reverse = (
            *selected_history_reverse,
            (
                exchange,
                messages,
            ),
        )

        candidate_messages = (
            _compose_context_messages(
                system_message=system_message,
                included_fragments=(
                    included_fragments
                ),
                selected_history_reverse=(
                    candidate_history_reverse
                ),
                current_user_message=(
                    current_user_message
                ),
            )
        )

        candidate_tokens = _count_context(
            count_context_tokens,
            candidate_messages,
        )

        if candidate_tokens > input_budget:
            break

        selected_history_reverse.append(
            (
                exchange,
                messages,
            )
        )

        used_tokens = candidate_tokens

    selected_history = tuple(
        reversed(
            selected_history_reverse
        )
    )

    selected_count = len(
        selected_history
    )

    omitted_history = (
        history[
            : len(history)
            - selected_count
        ]
        if selected_count
        else history
    )

    emitted = _compose_context_messages(
        system_message=system_message,
        included_fragments=(
            included_fragments
        ),
        selected_history_reverse=(
            selected_history_reverse
        ),
        current_user_message=(
            current_user_message
        ),
    )

    return ContextBuildResult(
        messages=emitted,
        input_token_budget=input_budget,
        used_input_tokens=used_tokens,
        included_history_exchange_ids=tuple(
            exchange.exchange_id
            for exchange, _messages
            in selected_history
        ),
        omitted_history_exchange_ids=tuple(
            exchange.exchange_id
            for exchange in omitted_history
        ),
        included_system_sources=tuple(
            message.source
            for message
            in included_fragments
        ),
        omitted_system_sources=tuple(
            omitted_fragment_sources
        ),
    )
