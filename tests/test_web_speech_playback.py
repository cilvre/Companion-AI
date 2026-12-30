"""Streamed speech playback must queue, not truncate.

Regression for the punch #34 overreach: stopOtherSpeechExcept() also
cleared speechChunkQueue and paused the active chunk, so every streamed
chunk arrival cut off the chunk already playing and discarded the rest
of the reply (live repro 2026-12-28 on macOS: one reply synthesized 31
chunks, each truncated by the next). The chunk player must pass the
keepSpeechQueue flag; history-replay call sites must keep the clearing
behavior so replays still take over cleanly.
"""

from pathlib import Path

APP_JS = Path(__file__).resolve().parent.parent / "web" / "app.js"


def _source():
    return APP_JS.read_text(encoding="utf-8")


def test_chunk_player_keeps_the_speech_queue():
    source = _source()
    assert 'stopOtherSpeechExcept(handle, true);' in source, (
        "playNextSpeechChunk must pass keepSpeechQueue=true so queued"
        " chunks of the same reply survive each chunk handoff"
    )


def test_queue_clear_is_gated_on_the_flag():
    source = _source()
    assert "if (!keepSpeechQueue && keep !== speechActiveChunk)" in source, (
        "queue clearing must be gated on !keepSpeechQueue"
    )


def test_history_replay_still_clears_the_queue():
    source = _source()
    # Replay call sites (history clip play, regenerate take) keep the
    # two-argument-less form: they must still take over from streamed
    # speech by clearing the queue (punch #34 intent).
    replay_calls = [
        line.strip()
        for line in source.splitlines()
        if line.strip().startswith("stopOtherSpeechExcept(")
        and not line.strip().startswith("stopOtherSpeechExcept(handle, true")
        and "function" not in line
    ]
    assert replay_calls, "expected history/regenerate call sites"
    for call in replay_calls:
        assert call == "stopOtherSpeechExcept(take);" or call == "stopOtherSpeechExcept(audio);", call
