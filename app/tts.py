import os
import re

import requests

from app.config import (
    COMPANION_ID,
    TTS_URL,
    VOICE,
)


def _alltalk_output_file_name(
    companion_id,
):
    """
    Build an AllTalk-safe output stem.

    Companion IDs may contain characters such as hyphens that
    are valid for Companion AI but rejected by AllTalk's
    output_file_name field.
    """
    safe_id = re.sub(
        r"[^A-Za-z0-9_]+",
        "_",
        companion_id,
    ).strip("_")

    if not safe_id:
        safe_id = "companion"

    return f"{safe_id}_conversation"


def _raise_for_tts_error(
    response,
):
    try:
        response.raise_for_status()
    except requests.HTTPError as exc:
        detail = response.text.strip()

        message = (
            f"AllTalk TTS request failed: {exc}"
        )

        if detail:
            message += (
                f" Response: {detail[:1000]}"
            )

        raise RuntimeError(
            message
        ) from exc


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
            "output_file_name": (
                _alltalk_output_file_name(
                    COMPANION_ID
                )
            ),
        },
        timeout=180,
    )

    _raise_for_tts_error(
        response
    )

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
