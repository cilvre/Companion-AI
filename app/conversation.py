from app.config import MAX_HISTORY_MESSAGES
from app.prompt import build_system_prompt
from app.llm import generate_response

# ============================================================
# Conversation state
# ============================================================

conversation_history = []

conversation_state = {
    "one_sentence_mode": False,
}


def set_conversation_mode(mode, enabled):
    conversation_state[mode] = enabled


def is_conversation_mode_enabled(mode):
    return conversation_state.get(mode, False)


def process_conversation_command(user_text):
    command = user_text.strip().lower().rstrip(".!?")

    if command == "one sentence mode":
        set_conversation_mode("one_sentence_mode", True)
        return "one_sentence_mode_enabled"

    if command == "normal mode":
        set_conversation_mode("one_sentence_mode", False)
        return "one_sentence_mode_disabled"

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

def ask_companion(
    user_text,
    *,
    turn_guidance=None,
):

    global conversation_history

    print("\nThinking...")

    one_sentence_mode = is_conversation_mode_enabled("one_sentence_mode")
#
#    print(f"DEBUG: one_sentence_mode = {one_sentence_mode}")
#
    system_prompt = build_system_prompt(
        one_sentence_mode
    )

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

    messages.extend(conversation_history)

    messages.append(
        {
            "role": "user",
            "content": user_text,
        }
    )

    answer, reasoning = generate_response(messages)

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

    # Keep short-term conversation history.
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

    if len(conversation_history) > MAX_HISTORY_MESSAGES:
        conversation_history = trim_conversation_history(
            conversation_history, MAX_HISTORY_MESSAGES
        )

    return answer
