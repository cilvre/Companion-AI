from app.application_settings import (
    APPLICATION_SETTINGS,
)
from app.config import (
    ACTIVE_COMPANION,
    COMPANION_DISPLAY_NAME,
)
from app.audio import play_audio
from app.speech_health import SPEECH_HEALTH
from app.speech_provider import (
    SpeechSynthesisRequest,
    resolve_runtime_speech_provider,
)
from app.speech_text import prepare_text_for_speech
from app.streaming_playback import ChunkedAudioPlayer
from app.speech_artifacts import (
    SpeechArtifactStore,
    SpeechProvenance,
)
from app.qwen_speech_provider import _concat_wav_chunks


def _retain_speech(chunk_paths, stitched_path, *, emotion, speech_seed, generation_seconds, gap_seconds=None):
    """Stitch played chunks into one WAV and store it as a retained artifact.

    Returns the stored artifact id, or None when nothing could be
    retained. Retention failure never breaks speech: the audio has
    already played, and the text turn stands on its own.

    gap_seconds overrides the inter-chunk breath; token-level
    streaming passes 0.0 because its fragments are one continuous
    generation and any inserted silence cuts the utterance apart.
    """

    try:
        if stitched_path is not None:
            with open(stitched_path, "rb") as handle:
                data = handle.read()
        else:
            chunks = []
            for chunk_path in chunk_paths:
                try:
                    with open(chunk_path, "rb") as handle:
                        chunks.append(handle.read())
                except OSError:
                    continue
            if not chunks:
                return None
            if len(chunks) == 1:
                data = chunks[0]
            elif gap_seconds is None:
                data = _concat_wav_chunks(chunks)
            else:
                data = _concat_wav_chunks(
                    chunks,
                    gap_seconds=gap_seconds,
                )

        store = SpeechArtifactStore(ACTIVE_COMPANION.id)
        record = store.store(
            data=data,
            provenance=SpeechProvenance(
                provider_id=(
                    ACTIVE_COMPANION.voice_provider
                    or "unknown"
                ),
                model=(
                    ACTIVE_COMPANION.voice_name
                    or "unknown"
                ),
                voice_id=(
                    ACTIVE_COMPANION.voice_name
                    or "unknown"
                ),
                emotion=emotion,
                seed=speech_seed,
                generation_seconds=generation_seconds,
            ),
        )
        return record.artifact_id
    except Exception as exc:
        print(f"Speech retention skipped: {exc}")
        return None


def speak_companion(
    text: str,
    *,
    volume: float = 1.0,
    emotion: str | None = None,
    speech_seed: int | None = None,
    on_chunk=None,
    on_artifact=None,
    deliver: bool = True,
):
    """
    Synthesize and play one companion reply.

    ``deliver=False`` keeps the whole synthesis-and-retain pipeline but
    suppresses every playback path: streamed chunks are claimed (so no
    stitched fallback plays) without reaching a player, and the
    blocking contract skips ``play_audio``. The artifact is still
    retained, so the transcript message keeps its speech link and ▶
    replay works once voice output is re-enabled.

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
            fast_speech=settings.fast_speech,
        )
    )

    from app.speech_text import speech_emotion

    emotion = speech_emotion(text, emotion)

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

    retained_chunks = []

    def _tee_chunk(path):
        retained_chunks.append(path)
        return chunk_callback(path)

    if chunk_callback is None and not deliver:
        # Voice output is off: claim every chunk (returns True, so the
        # provider never falls back to stitched playback) but deliver
        # nothing to a player.
        chunk_callback = lambda path: True

    if (
        chunk_callback is None
        and supports_streaming
    ):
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
        tee = _tee_chunk  # chunk_callback is final here (player or caller)
        try:
            import time as _time

            synth_started = _time.monotonic()
            host_output = (
                provider.synthesize_streaming(
                    request,
                    tee,
                )
            )
            synth_seconds = (
                _time.monotonic() - synth_started
            )
        except Exception:
            SPEECH_HEALTH.record_failure()
            raise
        else:
            SPEECH_HEALTH.record_success()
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
            if deliver:
                result = play_audio(
                    host_output,
                    volume=volume,
                    output_device_id=(
                        settings.output_device_id
                    ),
                )
            else:
                result = None
            if on_artifact is not None:
                artifact_id = _retain_speech(
                    [],
                    host_output,
                    emotion=emotion,
                    speech_seed=speech_seed,
                    generation_seconds=synth_seconds,
                )
                if artifact_id:
                    on_artifact(artifact_id)
            return result

        if on_artifact is not None and retained_chunks:
            artifact_id = _retain_speech(
                retained_chunks,
                None,
                emotion=emotion,
                speech_seed=speech_seed,
                generation_seconds=synth_seconds,
                gap_seconds=(
                    0.0
                    if getattr(
                        provider,
                        "last_stream_continuous",
                        False,
                    )
                    else None
                ),
            )
            if artifact_id:
                on_artifact(artifact_id)

        return streamed_result

    import time as _time

    synth_started = _time.monotonic()
    try:
        host_output = provider.synthesize(
            request
        )
    except Exception:
        SPEECH_HEALTH.record_failure()
        raise
    else:
        SPEECH_HEALTH.record_success()
    synth_seconds = _time.monotonic() - synth_started

    if not host_output:
        print("TTS skipped: empty response.")
        return None

    if deliver:
        result = play_audio(
            host_output,
            volume=volume,
            output_device_id=(
                settings.output_device_id
            ),
        )
    else:
        result = None

    if on_artifact is not None:
        artifact_id = _retain_speech(
            [],
            host_output,
            emotion=emotion,
            speech_seed=speech_seed,
            generation_seconds=synth_seconds,
        )
        if artifact_id:
            on_artifact(artifact_id)

    return result
