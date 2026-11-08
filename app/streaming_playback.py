"""
Sequential playback of audio chunks as they are produced.

Streaming playback exists to cut time-to-first-audio: the synthesis
provider hands each finished chunk WAV to a ChunkedAudioPlayer the
moment it is ready, and the player starts playing chunk 1 while the
provider is still synthesizing chunk 2.

The player consumes chunk paths from a queue on a daemon thread and
plays them one at a time with play_audio (a blocking pw-play call),
so chunks never overlap. Because each pw-play invocation carries its
own process startup, chunk boundaries land as a short natural breath
rather than a hard cut; the explicit 0.3 s gap is only inserted by the
concatenation fallback in the Qwen provider.

Playback is failure-tolerant by design: if a chunk fails to play, the
player stops (there is no point queueing more audio into a broken
output), records the error for the producer to report, and leaves any
already-played audio as delivered.
"""

from queue import Queue
import threading

from app.audio import play_audio


_DONE = object()


class ChunkedAudioPlayer:
    """
    Play WAV chunk paths in arrival order on a background thread.

    Lifecycle: start(), then enqueue(path) once per finished chunk
    (each call returns True to confirm the player took playback
    ownership), then finish() when no more chunks are coming, then
    join() to wait for playback to drain.

    result holds the AudioPlaybackResult of the first chunk that
    played (device resolution and volume are identical across chunks,
    so the first is representative). error holds the first playback
    exception, if any.
    """

    def __init__(
        self,
        *,
        volume: float = 1.0,
        output_device_id: str | None = None,
        play=None,
    ):
        self._volume = volume
        self._output_device_id = output_device_id
        self._play = play if play is not None else play_audio

        self._queue: Queue = Queue()
        self._thread: threading.Thread | None = None
        self._finished = False

        self.result = None
        self.error: Exception | None = None

    def start(self) -> None:
        """Start the consumer thread. Safe to call once."""
        if self._thread is not None:
            raise RuntimeError("ChunkedAudioPlayer already started")

        self._thread = threading.Thread(
            target=self._run,
            name="chunked-audio-playback",
            daemon=True,
        )
        self._thread.start()

    def enqueue(self, path) -> bool:
        """
        Hand one finished chunk WAV to the player.

        Returning True is the callback contract the synthesis provider
        relies on to know playback ownership was taken.
        """
        if self._finished:
            return False

        self._queue.put(str(path))
        return True

    def finish(self) -> None:
        """Signal that no more chunks will arrive."""
        if self._finished:
            return

        self._finished = True
        self._queue.put(_DONE)

    def join(self, timeout: float | None = None) -> None:
        if self._thread is not None:
            self._thread.join(timeout=timeout)

    def _run(self) -> None:
        while True:
            item = self._queue.get()

            if item is _DONE:
                return

            try:
                played = self._play(
                    item,
                    volume=self._volume,
                    output_device_id=self._output_device_id,
                )
            except Exception as exc:
                # Output is broken; stop rather than replay the same
                # failure for every remaining chunk.
                self.error = exc
                return

            if self.result is None:
                self.result = played
