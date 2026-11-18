"""Photo-event annotation in model-facing history.

The [photo:] marker is stripped before persistence, so durable
assistant text carries no trace of a sent photo. The context-history
adapter re-annotates photo-bearing assistant messages for the model
only: display, speech, and stored text stay untouched.
"""

from app.context_history import (
    PHOTO_EVENT_ANNOTATION,
    context_history_from_exchanges,
    load_context_history,
)
from app.runtime_conversation import RuntimeConversationStore


def test_photo_message_gets_annotation(tmp_path):
    store = RuntimeConversationStore(tmp_path / "runtime.db")

    exchange = store.save_completed_exchange(
        "send me a photo",
        "here you go!",
    )

    companion_message_id = [
        message.message_id
        for message in exchange.messages
        if message.role == "companion"
    ][0]

    store.attach_message_image(
        companion_message_id,
        "artifact-1",
    )

    history = load_context_history(store)

    assert len(history) == 1

    user_message, assistant_message = history[0].messages

    assert user_message.content == "send me a photo"
    assert assistant_message.content == (
        "here you go!" + PHOTO_EVENT_ANNOTATION
    )


def test_photo_annotation_survives_history_roundtrip(tmp_path):
    """Stored text stays clean; only the adapted view is annotated."""

    store = RuntimeConversationStore(tmp_path / "runtime.db")

    exchange = store.save_completed_exchange(
        "photo please",
        "say cheese",
    )

    companion_message_id = [
        message.message_id
        for message in exchange.messages
        if message.role == "companion"
    ][0]

    store.attach_message_image(
        companion_message_id,
        "artifact-1",
    )

    # Durable records remain exactly what was persisted.
    persisted = store.load_exchanges()[0]
    persisted_text = [
        message.text
        for message in persisted.messages
        if message.role == "companion"
    ][0]
    assert persisted_text == "say cheese"

    # The model-facing adaptation carries the note.
    history = load_context_history(store)
    assert history[0].messages[1].content.endswith(
        PHOTO_EVENT_ANNOTATION
    )


def test_no_photos_history_unchanged(tmp_path):
    store = RuntimeConversationStore(tmp_path / "runtime.db")

    store.save_completed_exchange("hello", "hi there")

    history = load_context_history(store)

    assert [
        message.content
        for message in history[0].messages
    ] == ["hello", "hi there"]


def test_user_message_never_annotated(tmp_path):
    """Only companion messages can carry photos; user text is exact."""

    store = RuntimeConversationStore(tmp_path / "runtime.db")

    exchange = store.save_completed_exchange(
        "look at my photo too",
        "nice one!",
    )

    user_message_id = [
        message.message_id
        for message in exchange.messages
        if message.role == "user"
    ][0]

    store.attach_message_image(user_message_id, "artifact-1")

    history = load_context_history(store)

    user_message, assistant_message = history[0].messages
    assert user_message.content == "look at my photo too"
    assert PHOTO_EVENT_ANNOTATION not in assistant_message.content


def test_converter_accepts_explicit_photo_message_ids():
    """The pure converter honors an injected id set without a store."""

    from tests.test_context_history import completed_conversation

    exchange = completed_conversation()

    history = context_history_from_exchanges(
        (exchange,),
        photo_message_ids=frozenset({"companion-message"}),
    )

    assert history[0].messages[1].content.endswith(
        PHOTO_EVENT_ANNOTATION
    )

    plain = context_history_from_exchanges((exchange,))
    assert plain[0].messages[1].content == "Hi"
