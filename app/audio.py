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


def play_audio(audio_file):
    if not audio_file:
        return

    print(
        f"Playing: {audio_file}"
    )

    subprocess.run(
        ["pw-play", audio_file],
        check=True,
    )
