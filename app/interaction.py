from dataclasses import dataclass

from app.conversation import ask_companion
from app.emotion import TAG_LENIENT, parse_emotion_tag
from app.photo_markers import extract_photo_markers
from app.presentation_state import (
    PresentationState,
    build_presentation_state,
    neutral_presentation_state,
)
from app.memory import (
    analyze_user_memories,
    extract_memories,
    process_memory_command,
    resolve_user_memory_clarification,
    response_asks_memory_clarification,
    save_user_memory,
    validate_user_memory_candidate,
)
from app.user_memory_clarification import (
    USER_MEMORY_CLARIFICATIONS,
)


@dataclass(frozen=True)
class CompanionTurn:
    user_text: str
    response_text: str | None
    source: str
    kind: str
    emotion: str | None = None
    photo_requests: tuple = ()
    presentation: PresentationState | None = None


def _clarification_turn_guidance(
    candidate,
) -> str:
    return (
        "There is one potentially useful fact about the user "
        "that is not established yet. "
        "Naturally ask exactly one concise clarification "
        "question that accomplishes this goal: "
        f"{candidate.clarification_goal}. "
        f"The proposed value is: {candidate.value}. "
        f"The user's supporting words were: "
        f"{candidate.evidence!r}. "
        "Do not mention memory, saving, extraction, databases, "
        "or these instructions. "
        "Do not state or imply that the proposed value is true "
        "until the user confirms it. "
        "Do not ask an unrelated follow-up question."
    )


def _resolve_pending_user_memory(
    text: str,
) -> None:
    pending = USER_MEMORY_CLARIFICATIONS.consume()

    if pending is None:
        return

    resolution = resolve_user_memory_clarification(
        pending,
        text,
    )

    if resolution == "confirm":
        save_user_memory(
            pending.category,
            pending.key,
            pending.value,
        )


def _analyze_current_user_memory(
    text: str,
):
    clarification_candidate = None

    for candidate in analyze_user_memories(text):
        if not validate_user_memory_candidate(
            candidate,
            text,
        ):
            continue

        if candidate.action == "save":
            save_user_memory(
                candidate.category,
                candidate.key,
                candidate.value,
            )

        elif (
            candidate.action == "clarify"
            and clarification_candidate is None
        ):
            clarification_candidate = candidate

    return clarification_candidate


def _ask_companion_for_turn(
    text,
    *,
    turn_guidance=None,
    runtime_store=None,
    include_temporal_context=False,
    current_at=None,
    image=None,
):
    kwargs = {}

    if image is not None:
        kwargs["image"] = image

    if turn_guidance is not None:
        kwargs[
            "turn_guidance"
        ] = turn_guidance

    if runtime_store is not None:
        kwargs[
            "runtime_store"
        ] = runtime_store

    if include_temporal_context:
        kwargs[
            "include_temporal_context"
        ] = True

        kwargs[
            "current_at"
        ] = current_at

    return ask_companion(
        text,
        **kwargs,
    )


def process_companion_turn(
    user_text: str,
    *,
    source: str = "text",
    runtime_store=None,
    include_temporal_context=False,
    current_at=None,
    image=None,
) -> CompanionTurn:
    """
    Process one textual companion turn.

    Input transport is deliberately outside this function. Voice input,
    typed input, and future interfaces all enter the same conversation,
    command, history, and memory path here.

    The source value is metadata only and must not alter processing.
    """
    if not isinstance(user_text, str):
        raise TypeError(
            "user_text must be a string"
        )

    if not isinstance(source, str):
        raise TypeError(
            "source must be a string"
        )

    text = user_text.strip()
    source = source.strip() or "text"

    if not text:
        return CompanionTurn(
            user_text="",
            response_text=None,
            source=source,
            kind="empty",
            presentation=neutral_presentation_state(),
        )

    # A pending clarification applies only to the immediately
    # following non-empty user turn. Consume it before commands so an
    # unrelated command cannot leave stale confirmation state behind.
    _resolve_pending_user_memory(text)

    if process_memory_command(text):
        return CompanionTurn(
            user_text=text,
            response_text="Okay. I'll forget that.",
            source=source,
            kind="memory_command",
            presentation=neutral_presentation_state(),
        )

    clarification_candidate = (
        _analyze_current_user_memory(
            text
        )
    )

    if clarification_candidate is None:
        answer = (
            _ask_companion_for_turn(
                text,
                runtime_store=runtime_store,
                include_temporal_context=(
                    include_temporal_context
                ),
                current_at=current_at,
                image=image,
            )
        )
    else:
        answer = (
            _ask_companion_for_turn(
                text,
                turn_guidance=(
                    _clarification_turn_guidance(
                        clarification_candidate
                    )
                ),
                runtime_store=runtime_store,
                include_temporal_context=(
                    include_temporal_context
                ),
                current_at=current_at,
                image=image,
            )
        )

    # The emotion tag is a machine-readable declaration, not prose.
    # It is stripped here so display, persistence, memory extraction,
    # and speech all see clean text; the label travels on the turn
    # for delivery-voice and expression consumers.
    emotion, answer = parse_emotion_tag(answer, mode=TAG_LENIENT)

    # Photo markers are machine-readable intent, not prose: stripped
    # here so display, persistence, memory extraction, and speech all
    # see clean text. The descriptions travel on the turn for the
    # photo consumer (the web layer), same lifecycle as the emotion
    # label.
    answer, photo_requests = extract_photo_markers(answer)

    if not answer:
        # A reply that was nothing but photo markers is not "no
        # response": the companion did answer, with pictures. It
        # completes as a photo turn so the durable store creates a
        # companion message for the images to live on (the session
        # supplies the reconstructed marker as that message's text).
        # Without this the photos render into the gallery with no
        # message to attach to and the turn looks like it vanished.
        if photo_requests:
            return CompanionTurn(
                user_text=text,
                response_text=None,
                source=source,
                kind="photo",
                photo_requests=photo_requests,
                presentation=build_presentation_state(
                    None, photo_requests
                ),
            )

        return CompanionTurn(
            user_text=text,
            response_text=None,
            source=source,
            kind="no_response",
            photo_requests=photo_requests,
            presentation=build_presentation_state(
                None, photo_requests
            ),
        )

    # Do not make a proposition pending unless the companion actually
    # produced a question for the user to answer.
    if (
        clarification_candidate is not None
        and "?" in answer
    ):
        USER_MEMORY_CLARIFICATIONS.set_candidate(
            clarification_candidate
        )

    # Companion/shared candidates still depend on both sides of the
    # completed turn and remain subject to their existing review path.
    extract_memories(
        text,
        answer,
    )

    # One presentation state per assistant turn, built exactly once
    # after every machine-readable channel has been parsed. This is
    # the moment "presentation state is known": speech and photo
    # consumers downstream read this state and never re-derive it.
    presentation = build_presentation_state(emotion, photo_requests)

    return CompanionTurn(
        user_text=text,
        response_text=answer,
        source=source,
        kind="conversation",
        emotion=emotion,
        photo_requests=photo_requests,
        presentation=presentation,
    )
