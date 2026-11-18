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
from app.streaming_playback import ChunkedAudioPlayer


def speak_companion(
    text: str,
    *,
    volume: float = 1.0,
    emotion: str | None = None,
    speech_seed: int | None = None,
    on_chunk=None,
):
    """
    Synthesize and play one companion reply.

    When the resolved provider supports streaming synthesis, the
    reply is played chunk-by-chunk as audio becomes ready
    (ChunkedAudioPlayer), so time-to-first-audio is one chunk rather
    than the whole reply. A caller-supplied on_chunk replaces the
    default player (the callback takes playback ownership of each
    chunk path and returns True to confirm). Providers without
    streaming keep the blocking synthesize-then-play contract.
    """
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
        speech_seed=speech_seed,
    )

    print(
        f"\nGenerating "
        f"{COMPANION_DISPLAY_NAME}'s voice..."
    )

    supports_streaming = hasattr(
        provider,
        "synthesize_streaming",
    )

    player = None
    chunk_callback = on_chunk

    if chunk_callback is None and supports_streaming:
        player = ChunkedAudioPlayer(
            volume=volume,
            output_device_id=(
                settings.output_device_id
            ),
            play=lambda audio_file, **kwargs: play_audio(
                audio_file, **kwargs
            ),
        )
        player.start()
        chunk_callback = player.enqueue

    if supports_streaming and chunk_callback is not None:
        try:
            host_output = (
                provider.synthesize_streaming(
                    request,
                    chunk_callback,
                )
            )
        finally:
            if player is not None:
                player.finish()
                player.join()

        streamed_result = (
            player.result if player is not None else None
        )

        if (
            player is not None
            and player.error is not None
        ):
            print(
                "TTS playback stopped: "
                f"{player.error}"
            )

        if host_output:
            # The callback never took ownership; play the stitched
            # fallback like the blocking contract does.
            return play_audio(
                host_output,
                volume=volume,
                output_device_id=(
                    settings.output_device_id
                ),
            )

        return streamed_result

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
