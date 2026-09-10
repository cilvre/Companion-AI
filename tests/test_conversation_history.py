import pytest
from app.conversation import trim_conversation_history

def test_trim_empty_history():
    history = []
    result = trim_conversation_history(history, 10)
    assert result == []
    assert result is not history

def test_trim_already_short_complete_history():
    history = [
        {"role": "user", "content": "Hi"},
        {"role": "assistant", "content": "Hello!"},
    ]
    result = trim_conversation_history(history, 10)
    assert result == history
    assert result is not history

def test_trim_even_max_messages_requiring_trimming():
    history = [
        {"role": "user", "content": "1"},
        {"role": "assistant", "content": "A"},
        {"role": "user", "content": "2"},
        {"role": "assistant", "content": "B"},
        {"role": "user", "content": "3"},
        {"role": "assistant", "content": "C"},
    ]
    # Max 4 messages should keep the last 2 pairs
    result = trim_conversation_history(history, 4)
    assert len(result) == 4
    assert result[0]["content"] == "2"
    assert result[-1]["content"] == "C"

def test_trim_odd_max_messages():
    history = [
        {"role": "user", "content": "1"},
        {"role": "assistant", "content": "A"},
        {"role": "user", "content": "2"},
        {"role": "assistant", "content": "B"},
        {"role": "user", "content": "3"},
        {"role": "assistant", "content": "C"},
    ]
    # Max 5 messages should treat as max 4
    result = trim_conversation_history(history, 5)
    assert len(result) == 4
    assert result[0]["content"] == "2"
    assert result[-1]["content"] == "C"

def test_trim_incomplete_trailing_message():
    history = [
        {"role": "user", "content": "1"},
        {"role": "assistant", "content": "A"},
        {"role": "user", "content": "2"},
        {"role": "assistant", "content": "B"},
        {"role": "user", "content": "3"},
    ]
    # Should remove the trailing "3" regardless of max_messages
    result = trim_conversation_history(history, 10)
    assert len(result) == 4
    assert result[-1]["content"] == "B"

def test_trim_chronological_ordering():
    history = [
        {"role": "user", "content": "1"},
        {"role": "assistant", "content": "A"},
        {"role": "user", "content": "2"},
        {"role": "assistant", "content": "B"},
    ]
    result = trim_conversation_history(history, 2)
    assert len(result) == 2
    assert result[0]["content"] == "2"
    assert result[1]["content"] == "B"

def test_trim_no_mutation():
    history = [
        {"role": "user", "content": "1"},
        {"role": "assistant", "content": "A"},
        {"role": "user", "content": "2"},
        {"role": "assistant", "content": "B"},
    ]
    original_history = list(history)
    trim_conversation_history(history, 2)
    assert history == original_history
