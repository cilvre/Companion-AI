from app.application_settings import (
    APPLICATION_SETTINGS,
)
from app.config import (
    CHAT_PROVIDER_ID,
    LLM_CONTEXT_SAFETY_TOKENS,
    LLM_MAX_RESPONSE_TOKENS,
    LM_MODEL,
    LM_STUDIO_URL,
    MAX_HISTORY_MESSAGES,
)
from app.context_accounting import (
    build_context_accountant,
)
from app.context_assembly import (
    build_conversation_context,
)
from app.llm import generate_response
from app.lmstudio_context import (
    LMStudioContextAdapter,
    lmstudio_api_host_from_url,
    serialize_lmstudio_context,
)
from app.message_images import image_data_url
from app.prompt import build_system_prompt

# ============================================================
# Conversation state
# ============================================================

conversation_history = []


def trim_conversation_history(history, max_messages):
    """
    Trims the conversation history to the most recent complete user/assistant pairs.
    - max_messages is the maximum number of messages to retain.
    - If max_messages is odd, the largest even number below it is used.
    - Incomplete trailing messages are always removed.
    - The input history list is not mutated.
    """
    limit = max_messages if max_messages % 2 == 0 else max_messages - 1
    # Find the end of the last complete pair (remove trailing message if it exists)
    end = len(history) // 2 * 2
    num_to_keep = min(end, limit)
    return history[end - num_to_keep : end]


# ============================================================
# Companion conversation
# ============================================================

def attach_image_to_messages(messages, image):
    """Rewrite the final user message into OpenAI content parts.

    ``image`` is {"data": bytes, "mime": str}. Returns
    (messages, attached) where attached is False when no user message
    exists to carry the image. Only the current turn is rewritten;
    history messages stay plain strings.
    """
    messages = list(messages)
    for index in range(len(messages) - 1, -1, -1):
        message = messages[index]
        if message.get("role") != "user":
            continue
        text = message.get("content")
        if not isinstance(text, str):
            text = ""
        messages[index] = {
            **message,
            "content": [
                {"type": "text", "text": text},
                {
                    "type": "image_url",
                    "image_url": {
                        "url": image_data_url(
                            image["mime"], image["data"]
                        )
                    },
                },
            ],
        }
        return messages, True
    return messages, False


def image_context_note(attached):
    """Visible line telling the UI what happened to an attachment."""
    if attached:
        return "Image attached: the model received your image."
    return (
        "Image not sent: the chat model is not confirmed for images, "
        "so only your text was delivered."
    )


def _generate_durable_response(
    user_text,
    *,
    turn_guidance,
    runtime_store,
    include_temporal_context=False,
    current_at=None,
    image=None,
):
    if CHAT_PROVIDER_ID == "lmstudio":
        api_host = (
            lmstudio_api_host_from_url(
                LM_STUDIO_URL
            )
        )

        with LMStudioContextAdapter(
            api_host=api_host,
            model_key=LM_MODEL,
        ) as adapter:
            context = (
                build_conversation_context(
                    store=runtime_store,
                    current_user_text=user_text,
                    turn_guidance=turn_guidance,
                    include_temporal_context=(
                        include_temporal_context
                    ),
                    current_at=current_at,
                    max_history_exchanges=(
                        APPLICATION_SETTINGS.state()
                        .context_max_history_exchanges
                    ),
                    context_window_tokens=(
                        adapter.get_context_length()
                    ),
                    reserved_response_tokens=(
                        LLM_MAX_RESPONSE_TOKENS
                    ),
                    safety_tokens=(
                        LLM_CONTEXT_SAFETY_TOKENS
                    ),
                    count_context_tokens=(
                        adapter.count_context_tokens
                    ),
                )
            )
    else:
        # OpenAI-compatible providers (llamacpp/vllm) expose no exact
        # token surface; the heuristic accountant over-counts so the
        # durable budget never under-reserves.
        accountant = build_context_accountant(
            CHAT_PROVIDER_ID,
            endpoint_url=LM_STUDIO_URL,
            model_name=LM_MODEL,
        )

        context = (
            build_conversation_context(
                store=runtime_store,
                current_user_text=user_text,
                turn_guidance=turn_guidance,
                include_temporal_context=(
                    include_temporal_context
                ),
                current_at=current_at,
                max_history_exchanges=(
                    APPLICATION_SETTINGS.state()
                    .context_max_history_exchanges
                ),
                context_window_tokens=(
                    accountant.get_context_length()
                ),
                reserved_response_tokens=(
                    LLM_MAX_RESPONSE_TOKENS
                ),
                safety_tokens=(
                    LLM_CONTEXT_SAFETY_TOKENS
                ),
                count_context_tokens=(
                    accountant.count_context_tokens
                ),
            )
        )

    messages = list(
        serialize_lmstudio_context(
            context.messages
        )
    )

    if image is not None:
        selection = APPLICATION_SETTINGS.state().chat_model
        if selection is not None and selection.accepts_images is True:
            messages, _attached = attach_image_to_messages(
                messages, image
            )
        # When the model is not confirmed for images the request
        # proceeds text-only; the caller reports the drop visibly.

    return generate_response(
        messages
    )


def ask_companion(
    user_text,
    *,
    turn_guidance=None,
    runtime_store=None,
    include_temporal_context=False,
    current_at=None,
    image=None,
):

    global conversation_history

    print("\nThinking...")

    if runtime_store is None:
        system_prompt = build_system_prompt(user_text)

        if turn_guidance:
            system_prompt += (
                "\n\n"
                "TURN-SPECIFIC GUIDANCE:\n"
                f"{turn_guidance}"
            )

        messages = [
            {
                "role": "system",
                "content": system_prompt,
            }
        ]

        messages.extend(
            conversation_history
        )

        messages.append(
            {
                "role": "user",
                "content": user_text,
            }
        )

        if image is not None:
            selection = APPLICATION_SETTINGS.state().chat_model
            if (
                selection is not None
                and selection.accepts_images is True
            ):
                messages, _attached = attach_image_to_messages(
                    messages, image
                )

        answer, reasoning = (
            generate_response(
                messages
            )
        )

    else:
        answer, reasoning = (
            _generate_durable_response(
                user_text,
                turn_guidance=turn_guidance,
                runtime_store=runtime_store,
                include_temporal_context=(
                    include_temporal_context
                ),
                current_at=current_at,
                image=image,
            )
        )

    if not answer:

        print(
            "WARNING: LM Studio returned no response text."
        )

        if reasoning:
            print(
                "LM Studio reasoning:",
                reasoning[:500]
            )

        return None

    # Legacy/direct callers retain their existing in-memory history.
    # Persistent sessions use runtime.db as inference-history authority.
    if runtime_store is None:
        conversation_history.append(
            {
                "role": "user",
                "content": user_text,
            }
        )

        conversation_history.append(
            {
                "role": "assistant",
                "content": answer,
            }
        )

        if len(
            conversation_history
        ) > MAX_HISTORY_MESSAGES:
            conversation_history = (
                trim_conversation_history(
                    conversation_history,
                    MAX_HISTORY_MESSAGES,
                )
            )

    return answer
