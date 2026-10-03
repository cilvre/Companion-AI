from app.application_settings import (
    APPLICATION_SETTINGS,
)
from app.config import (
    ACTIVE_COMPANION,
    COMPANION_DISPLAY_NAME,
)
from app.tts import generate_voice
from app.audio import play_audio
from app.speech_text import prepare_text_for_speech


def speak_companion(
    text: str,
    *,
    volume: float = 1.0,
):
    if not text or not text.strip():
        print("TTS skipped: empty response.")
        return None

    if ACTIVE_COMPANION.voice_name is None:
        print(
            "TTS skipped: active companion has "
            "no configured voice."
        )
        return None

    spoken_text = prepare_text_for_speech(
        text
    )

    if not spoken_text:
        print(
            "TTS skipped: response contains "
            "no spoken content."
        )
        return None

    print(
        f"\nGenerating "
        f"{COMPANION_DISPLAY_NAME}'s voice..."
    )

    host_output = generate_voice(
        spoken_text
    )

    if not host_output:
        print("TTS skipped: empty response.")
        return None

    output_device_id = (
        APPLICATION_SETTINGS
        .state()
        .output_device_id
    )

    return play_audio(
        host_output,
        volume=volume,
        output_device_id=output_device_id,
    )
