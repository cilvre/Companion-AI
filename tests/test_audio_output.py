import subprocess

import pytest

import app.audio as audio
import app.output as output


def test_play_audio_passes_volume_to_pw_play(
    monkeypatch,
):
    calls = []

    monkeypatch.setattr(
        subprocess,
        "run",
        lambda command, check: calls.append(
            (command, check)
        ),
    )

    audio.play_audio(
        "/tmp/example.wav",
        volume=0.75,
    )

    assert calls == [
        (
            [
                "pw-play",
                "--volume=0.750",
                "/tmp/example.wav",
            ],
            True,
        )
    ]


@pytest.mark.parametrize(
    "volume",
    [
        -0.01,
        1.01,
    ],
)
def test_play_audio_rejects_invalid_volume(
    volume,
):
    with pytest.raises(
        ValueError,
        match="between 0.0 and 1.0",
    ):
        audio.play_audio(
            "/tmp/example.wav",
            volume=volume,
        )


def test_voice_output_disabled_still_generates_without_delivery(
    monkeypatch,
):
    # Punch #31: the toggle gates playback, never generation. A muted
    # turn must still synthesize + retain so the message keeps its
    # speech artifact for replay, but nothing may be delivered.
    controller = output.CompanionAudioOutput(
        voice_enabled=False,
        volume=0.75,
    )

    spoken = []

    monkeypatch.setattr(
        output,
        "speak_companion",
        lambda text, volume, emotion=None, on_chunk=None, speech_seed=None, on_artifact=None, deliver=True: spoken.append(
            (text, volume, deliver)
        ),
    )

    assert controller.speak("Hello") is True
    assert spoken == [("Hello", 0.75, False)]


def test_voice_output_can_be_enabled_for_any_text(
    monkeypatch,
):
    controller = output.CompanionAudioOutput(
        voice_enabled=True,
        volume=0.75,
    )

    spoken = []

    monkeypatch.setattr(
        output,
        "speak_companion",
        lambda text, volume, emotion=None, on_chunk=None, speech_seed=None, on_artifact=None, deliver=True: spoken.append(
            (text, volume, emotion)
        ),
    )

    assert controller.speak("Typed reply") is True

    assert spoken == [
        (
            "Typed reply",
            0.75,
            None,
        )
    ]


def test_live_toggle_does_not_change_volume():
    controller = output.CompanionAudioOutput(
        voice_enabled=True,
        volume=0.42,
    )

    controller.set_voice_enabled(False)

    state = controller.state()

    assert state.voice_enabled is False
    assert state.volume == 0.42

    controller.set_voice_enabled(True)

    state = controller.state()

    assert state.voice_enabled is True
    assert state.volume == 0.42


def test_volume_can_change_independently():
    controller = output.CompanionAudioOutput(
        voice_enabled=True,
        volume=1.0,
    )

    controller.set_volume(0.35)

    state = controller.state()

    assert state.voice_enabled is True
    assert state.volume == 0.35


def test_empty_text_does_not_speak(
    monkeypatch,
):
    controller = output.CompanionAudioOutput()

    def unexpected(*args, **kwargs):
        pytest.fail(
            "empty text must not reach speech output"
        )

    monkeypatch.setattr(
        output,
        "speak_companion",
        unexpected,
    )

    assert controller.speak("   ") is False
