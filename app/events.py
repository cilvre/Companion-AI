"""Thread-safe event hub bridging background workers to SSE subscribers.

Background threads (TTS attach, photo fulfillment) and request handlers
publish named wake-up events; SSE subscribers on the asyncio loop receive
them and re-read the authoritative state (transcript entries). Events
are signals first: a missed signal degrades to the next poll/reconnect
rather than to lost content. One event (speech_chunk) carries an
optional payload string for streaming delivery; every other publisher
stays signal-only.
"""

import asyncio
from threading import Lock

_loop = None
_loop_lock = Lock()
_subscribers = set()
_subscribers_lock = Lock()


def register_loop(loop):
    """Bind the asyncio loop that SSE subscribers run on (app startup)."""
    global _loop
    with _loop_lock:
        _loop = loop


def publish(name, data=None):
    """Signal an event from any thread. No-op when nothing listens.

    ``data`` is an optional payload string carried to subscribers
    (used by streaming speech chunks). The signal-only contract
    still holds for every other event: subscribers must never treat
    a payload as the source of truth.
    """
    with _loop_lock:
        loop = _loop
    if loop is None:
        return
    with _subscribers_lock:
        targets = list(_subscribers)
    if not targets:
        return

    def deliver():
        for queue in targets:
            try:
                queue.put_nowait((name, data))
            except asyncio.QueueFull:
                # Subscriber is slow; it re-reads state on its next
                # event anyway, so dropping a duplicate signal is safe.
                pass

    try:
        loop.call_soon_threadsafe(deliver)
    except RuntimeError:
        # Loop already closed (shutdown race).
        pass


def subscribe():
    """Return an asyncio.Queue receiving (name, data) tuples."""
    queue = asyncio.Queue(maxsize=64)
    with _subscribers_lock:
        _subscribers.add(queue)
    return queue


def unsubscribe(queue):
    with _subscribers_lock:
        _subscribers.discard(queue)


def has_subscribers():
    """True when at least one SSE stream is open (a browser is watching).

    The proactive scheduler defers while this is false: no push
    notifications exist at this stage, so a message generated with no
    listener would be invisible anyway.
    """
    with _subscribers_lock:
        return bool(_subscribers)
