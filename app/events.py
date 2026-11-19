"""Thread-safe event hub bridging background workers to SSE subscribers.

Background threads (TTS attach, photo fulfillment) and request handlers
publish named wake-up events; SSE subscribers on the asyncio loop receive
them and re-read the authoritative state (transcript entries). The hub
never carries payload data — events are signals, the transcript is the
source of truth, so a missed event degrades to the next poll/reconnect
rather than to lost content.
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


def publish(name):
    """Signal an event from any thread. No-op when nothing listens."""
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
                queue.put_nowait(name)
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
    """Return an asyncio.Queue receiving event names."""
    queue = asyncio.Queue(maxsize=64)
    with _subscribers_lock:
        _subscribers.add(queue)
    return queue


def unsubscribe(queue):
    with _subscribers_lock:
        _subscribers.discard(queue)
