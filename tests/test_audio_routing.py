import subprocess

import pytest

from app.audio import (
    FALLBACK_OUTPUT_VOLUME_CAP,
    play_audio,
)
from app.audio_devices import (
    AudioOutputDevice,
)


def device(device_id):
    return AudioOutputDevice(
        id=device_id,
        display_name="Test Output",
        description="Test Output",
        is_virtual=False,
    )


def test_system_default_uses_normal_volume():
    calls = []

    def fake_run(command, *, check):
        calls.append(command)

    play_audio(
        "/tmp/test.wav",
        volume=0.72,
        output_device_id=None,
        run=fake_run,
    )

    assert calls == [
        [
            "pw-play",
            "--volume=0.720",
            "/tmp/test.wav",
        ]
    ]


def test_selected_available_device_is_targeted():
    calls = []

    def fake_run(command, *, check):
        calls.append(command)

    play_audio(
        "/tmp/test.wav",
        volume=0.62,
        output_device_id="sink.usb",
        discover=lambda: (
            device("sink.usb"),
        ),
        run=fake_run,
    )

    assert calls == [
        [
            "pw-play",
            "--volume=0.620",
            "--target=sink.usb",
            "/tmp/test.wav",
        ]
    ]


def test_missing_device_falls_back_with_volume_cap():
    calls = []

    def fake_run(command, *, check):
        calls.append(command)

    play_audio(
        "/tmp/test.wav",
        volume=0.80,
        output_device_id="sink.missing",
        discover=lambda: (
            device("sink.other"),
        ),
        run=fake_run,
    )

    assert calls == [
        [
            "pw-play",
            "--volume=0.350",
            "/tmp/test.wav",
        ]
    ]


def test_fallback_does_not_raise_low_volume():
    calls = []

    def fake_run(command, *, check):
        calls.append(command)

    play_audio(
        "/tmp/test.wav",
        volume=0.18,
        output_device_id="sink.missing",
        discover=lambda: (),
        run=fake_run,
    )

    assert calls == [
        [
            "pw-play",
            "--volume=0.180",
            "/tmp/test.wav",
        ]
    ]


def test_discovery_failure_falls_back_safely():
    calls = []

    def fail_discovery():
        raise RuntimeError(
            "PipeWire discovery failed"
        )

    def fake_run(command, *, check):
        calls.append(command)

    play_audio(
        "/tmp/test.wav",
        volume=1.0,
        output_device_id="sink.usb",
        discover=fail_discovery,
        run=fake_run,
    )

    assert calls == [
        [
            "pw-play",
            "--volume=0.350",
            "/tmp/test.wav",
        ]
    ]


def test_selected_playback_failure_falls_back():
    calls = []

    def fake_run(command, *, check):
        calls.append(command)

        if "--target=sink.usb" in command:
            raise subprocess.CalledProcessError(
                1,
                command,
            )

    play_audio(
        "/tmp/test.wav",
        volume=0.75,
        output_device_id="sink.usb",
        discover=lambda: (
            device("sink.usb"),
        ),
        run=fake_run,
    )

    assert calls == [
        [
            "pw-play",
            "--volume=0.750",
            "--target=sink.usb",
            "/tmp/test.wav",
        ],
        [
            "pw-play",
            "--volume=0.350",
            "/tmp/test.wav",
        ],
    ]


def test_invalid_output_device_is_rejected():
    with pytest.raises(
        ValueError,
        match="output_device_id",
    ):
        play_audio(
            "/tmp/test.wav",
            output_device_id="   ",
            run=lambda *args, **kwargs: None,
        )


def test_fallback_cap_is_conservative():
    assert FALLBACK_OUTPUT_VOLUME_CAP == 0.35
