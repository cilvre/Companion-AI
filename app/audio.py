import queue
import subprocess

import sounddevice as sd


audio_queue = queue.Queue()


def microphone_callback(indata, frames, time_info, status):
    if status:
        print(status)

    audio_queue.put(
        indata.copy()
    )


def play_audio(
    audio_file,
    *,
    volume=1.0,
):
    if not audio_file:
        return

    if isinstance(volume, bool) or not isinstance(
        volume,
        (int, float),
    ):
        raise TypeError(
            "volume must be a number"
        )

    volume = float(volume)

    if not 0.0 <= volume <= 1.0:
        raise ValueError(
            "volume must be between 0.0 and 1.0"
        )

    print(
        f"Playing: {audio_file}"
    )

    subprocess.run(
        [
            "pw-play",
            f"--volume={volume:.3f}",
            audio_file,
        ],
        check=True,
    )
