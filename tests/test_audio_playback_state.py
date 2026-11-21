import app.output as output

from app.audio import AudioPlaybackResult


def test_fallback_playback_state_is_recorded(
    monkeypatch,
):
    audio = output.CompanionAudioOutput(
        volume=0.9,
    )

    monkeypatch.setattr(
        output,
        "speak_companion",
        lambda text, volume, emotion=None, on_chunk=None, speech_seed=None, on_artifact=None, deliver=True: (
            AudioPlaybackResult(
                requested_output_device_id=(
                    "sink.missing"
                ),
                effective_output_device_id=None,
                requested_volume=volume,
                effective_volume=0.35,
                fallback=True,
                fallback_reason=(
                    "device is unavailable"
                ),
            )
        ),
    )

    assert audio.speak("Hello") is True

    state = audio.playback_state()

    assert state.fallback_active is True

    assert state.effective_volume == 0.35

    assert (
        state.requested_output_device_id
        == "sink.missing"
    )

    assert (
        state.fallback_reason
        == "device is unavailable"
    )


def test_playback_state_can_be_cleared(
    monkeypatch,
):
    audio = output.CompanionAudioOutput()

    monkeypatch.setattr(
        output,
        "speak_companion",
        lambda text, volume, emotion=None, on_chunk=None, speech_seed=None, on_artifact=None, deliver=True: (
            AudioPlaybackResult(
                requested_output_device_id=(
                    "sink.missing"
                ),
                effective_output_device_id=None,
                requested_volume=volume,
                effective_volume=0.35,
                fallback=True,
                fallback_reason=(
                    "device is unavailable"
                ),
            )
        ),
    )

    audio.speak("Hello")
    audio.clear_playback_state()

    state = audio.playback_state()

    assert state.fallback_active is False
    assert state.effective_volume is None

    assert (
        state.requested_output_device_id
        is None
    )

    assert state.fallback_reason is None
