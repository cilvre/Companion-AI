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


# ============================================================
# Helper: Trim conversation history to preserve complete pairs
# ============================================================

def trim_conversation_history(history, max_messages):
    """
    Trim the conversation history to keep at most `max_messages` messages,
    while preserving complete user/assistant pairs.

    If trimming would split a pair, remove the older complete pair instead
    of returning an incomplete one.

    Returns:
        A new list with the most recent complete pairs, up to max_messages.
    """
    if not history:
        return []

    # Work backwards to preserve the most recent messages
    trimmed = []
    i = len(history) - 1

    # We'll build the result from most recent to least, then reverse
    # to maintain chronological order in the final list
    temp = []

    # Process messages in reverse order
    while i >= 0:
        # Must have at least one message to start a pair
        if i == 0:
            # Only one message left — it's incomplete, so skip it
            break

        # Check if current message is "assistant" and previous is "user"
        # or vice versa
        if history[i]["role"] == "assistant" and history[i-1]["role"] == "user":
            # This is a complete pair
            temp.append(history[i])
            temp.append(history[i-1])
            i -= 2
        elif history[i]["role"] == "user" and history[i-1]["role"] == "assistant":
            # This is a complete pair
            temp.append(history[i])
            temp.append(history[i-1])
            i -= 2
        else:
            # Incomplete pair — skip this message and move on
            # (this should not happen in valid history, but safe to skip)
            i -= 1

    # Now reverse to get chronological order
    temp.reverse()

    # Now, we have a list of complete pairs in chronological order
    # We need to take only the most recent ones, up to max_messages
    # But we must not break a pair
    result = []
    for msg in temp:
        if len(result) >= max_messages:
            break
        result.append(msg)

    # Reverse to get most recent at the end
    result.reverse()

    return result


# ============================================================
# Ava conversation
# ============================================================

def ask_ava(user_text):

    global conversation_history

    print("\nThinking...")

    one_sentence_mode = is_conversation_mode_enabled("one_sentence_mode")

    messages = [
        {
            "role": "system",
            "content": build_system_prompt(one_sentence_mode),
        }
    ]

    # Use the new helper to trim history
    trimmed_history = trim_conversation_history(conversation_history, MAX_HISTORY_MESSAGES)
    messages.extend(trimmed_history)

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

    # Update history with new complete pair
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

    # Trim history to max size using the helper
    conversation_history = trim_conversation_history(conversation_history, MAX_HISTORY_MESSAGES)

    return answer
