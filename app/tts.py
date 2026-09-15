import os
import requests

from app.config import (
    COMPANION_ID,
    TTS_URL,
    VOICE,
)


def generate_voice(text):
    if not text or not text.strip():
        return None

    response = requests.post(
        TTS_URL,
        data={
            "text_input": text,
            "text_filtering": "standard",
            "character_voice_gen": VOICE,
            "language": "en",
            "output_file_name": f"{COMPANION_ID}_conversation",
        },
        timeout=180,
    )

    response.raise_for_status()

    result = response.json()

    print("AllTalk response:")
    print(result)

    # AllTalk returns output_file_path.
    container_output = result.get(
        "output_file_path"
    )

    if not container_output:
        raise RuntimeError(
            "AllTalk did not return an output file path."
        )

    filename = os.path.basename(
        container_output
    )

    # Host-side directory used by the working AllTalk installation.
    host_output = os.path.expanduser(
        os.path.join(
            "~/alltalk/outputs",
            filename,
        )
    )

    if not os.path.isfile(host_output):
        raise FileNotFoundError(
            f"Audio file not found on host: "
            f"{host_output}"
        )

    return host_output
