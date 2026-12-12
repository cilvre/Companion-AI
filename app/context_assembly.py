from app.context_builder import (
    build_context,
)
from app.context_history import (
    load_context_history,
)
from app.prompt import (
    build_system_prompt,
)
from app.temporal_context import (
    DEFAULT_MINIMUM_ELAPSED_SECONDS,
    build_elapsed_time_fragment,
)


def _required_turn_guidance(
    value,
):
    if value is None:
        return None

    if not isinstance(
        value,
        str,
    ):
        raise TypeError(
            "turn_guidance must be a string or None"
        )

    if not value.strip():
        raise ValueError(
            "turn_guidance must not be blank"
        )

    # Preserve the authored guidance exactly. This is instruction
    # material, not user-visible text to normalize or rewrite.
    return value


def _system_prompt_with_guidance(
    system_prompt,
    turn_guidance,
):
    if turn_guidance is None:
        return system_prompt

    return (
        system_prompt
        + "\n\n"
        + "TURN-SPECIFIC GUIDANCE:\n"
        + turn_guidance
    )


def build_conversation_context(
    *,
    store,
    current_user_text,
    turn_guidance=None,
    include_temporal_context=False,
    current_at=None,
    minimum_gap_seconds=(
        DEFAULT_MINIMUM_ELAPSED_SECONDS
    ),
    max_history_exchanges=None,
    context_window_tokens,
    reserved_response_tokens,
    safety_tokens,
    count_context_tokens,
):
    """
    Compose all current runtime context into one deterministic build.

    This coordinator owns composition, not provider transport or mutable
    session policy.

    Required model context:
      - companion system prompt, including approved memory/canon
      - any turn-specific guidance
      - current user turn

    Optional model context:
      - elapsed-time awareness when the caller says this restored turn
        is eligible

    Durable completed normal conversations are supplied to the builder
    as recent history and remain subject to its deterministic budget.
    """

    turn_guidance = (
        _required_turn_guidance(
            turn_guidance
        )
    )

    system_prompt = build_system_prompt(
        current_user_text
    )

    system_prompt = (
        _system_prompt_with_guidance(
            system_prompt,
            turn_guidance,
        )
    )

    history = load_context_history(
        store,
        max_exchanges=max_history_exchanges,
    )

    system_fragments = []

    if include_temporal_context:
        if current_at is None:
            raise ValueError(
                "current_at is required when "
                "include_temporal_context is true"
            )

        fragment = build_elapsed_time_fragment(
            store.latest_completed_conversation_at(),
            current_at,
            minimum_gap_seconds=(
                minimum_gap_seconds
            ),
        )

        if fragment is not None:
            system_fragments.append(
                fragment
            )

    return build_context(
        system_prompt=system_prompt,
        current_user_text=current_user_text,
        history_exchanges=history,
        system_fragments=tuple(
            system_fragments
        ),
        context_window_tokens=(
            context_window_tokens
        ),
        reserved_response_tokens=(
            reserved_response_tokens
        ),
        safety_tokens=safety_tokens,
        count_context_tokens=(
            count_context_tokens
        ),
    )
