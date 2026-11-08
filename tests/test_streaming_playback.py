"""Tests for chunk-by-chunk streaming playback."""

from app.streaming_playback import ChunkedAudioPlayer


class FakePlaybackResult:
    def __init__(self, path):
        self.path = path


def make_play(recorded, *, fail_on=None):
    def play(path, *, volume, output_device_id):
        if fail_on is not None and path == fail_on:
            raise RuntimeError("pw-play exploded")
        recorded.append((path, volume, output_device_id))
        return FakePlaybackResult(path)

    return play


def test_player_plays_chunks_in_order():
    recorded = []
    player = ChunkedAudioPlayer(
        volume=0.8,
        output_device_id="device-1",
        play=make_play(recorded),
    )
    player.start()

    assert player.enqueue("/tmp/a.wav") is True
    assert player.enqueue("/tmp/b.wav") is True
    assert player.enqueue("/tmp/c.wav") is True

    player.finish()
    player.join(timeout=5)

    assert [path for path, _, _ in recorded] == [
        "/tmp/a.wav",
        "/tmp/b.wav",
        "/tmp/c.wav",
    ]
    assert all(volume == 0.8 for _, volume, _ in recorded)
    assert all(
        device == "device-1" for _, _, device in recorded
    )
    assert player.error is None
    assert player.result.path == "/tmp/a.wav"


def test_player_stops_at_first_playback_error():
    recorded = []
    player = ChunkedAudioPlayer(
        play=make_play(recorded, fail_on="/tmp/b.wav"),
    )
    player.start()

    player.enqueue("/tmp/a.wav")
    player.enqueue("/tmp/b.wav")
    player.enqueue("/tmp/c.wav")

    player.finish()
    player.join(timeout=5)

    # c.wav is dropped: once output fails, remaining chunks are abandoned.
    assert [path for path, _, _ in recorded] == ["/tmp/a.wav"]
    assert isinstance(player.error, RuntimeError)
    assert player.result.path == "/tmp/a.wav"


def test_enqueue_after_finish_is_refused():
    recorded = []
    player = ChunkedAudioPlayer(play=make_play(recorded))
    player.start()

    player.finish()
    player.join(timeout=5)

    assert player.enqueue("/tmp/late.wav") is False
    assert recorded == []


def test_finish_is_idempotent():
    recorded = []
    player = ChunkedAudioPlayer(play=make_play(recorded))
    player.start()

    player.enqueue("/tmp/a.wav")
    player.finish()
    player.finish()
    player.join(timeout=5)

    assert [path for path, _, _ in recorded] == ["/tmp/a.wav"]
