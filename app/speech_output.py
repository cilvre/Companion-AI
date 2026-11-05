from app.application_settings import (
    APPLICATION_SETTINGS,
)
from app.config import (
    ACTIVE_COMPANION,
    COMPANION_DISPLAY_NAME,
)
from app.audio import play_audio
from app.speech_provider import (
    SpeechSynthesisRequest,
    resolve_runtime_speech_provider,
)
from app.speech_text import prepare_text_for_speech


def speak_companion(
    text: str,
    *,
    volume: float = 1.0,
    emotion: str | None = None,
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

    settings = (
        APPLICATION_SETTINGS.state()
    )

    provider = (
        resolve_runtime_speech_provider(
            ACTIVE_COMPANION.voice_provider,
            settings.speech_provider,
        )
    )

    request = SpeechSynthesisRequest(
        text=spoken_text,
        companion_id=ACTIVE_COMPANION.id,
        voice_id=ACTIVE_COMPANION.voice_name,
        emotion=emotion,
    )

    print(
        f"\nGenerating "
        f"{COMPANION_DISPLAY_NAME}'s voice..."
    )

    host_output = provider.synthesize(
        request
    )

    if not host_output:
        print("TTS skipped: empty response.")
        return None

    return play_audio(
        host_output,
        volume=volume,
        output_device_id=(
            settings.output_device_id
        ),
    )
