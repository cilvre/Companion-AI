from dataclasses import asdict
import base64
import json
import mimetypes
from pathlib import Path
import tempfile
from threading import Lock, RLock, Thread
from urllib.parse import parse_qs, urlparse

from app import events as event_hub
from app.application_settings import (
    APPLICATION_SETTINGS,
)
from app.companion import effective_image_identity
from app.settings_scope import (
    blocked_runtime_application_settings,
    runtime_application_settings_payload,
)
from app.companion import discover_companions
from app.config import ACTIVE_COMPANION
from app.image_generation.artifacts import ImageArtifactError
from app.image_generation.comfyui import (
    ComfyUIConfig,
    ComfyUIProvider,
    QWEN_WORKFLOW_VERSION,
)
from app.image_generation.gallery import CompanionGallery
from app.image_generation.service import PhotoService
from app.speech_artifacts import (
    SpeechArtifactError,
    SpeechArtifactStore,
)
from app.output import AUDIO_OUTPUT
from app.paths import PROJECT_ROOT
from app.runtime_conversation import (
    RuntimeConversationError,
)
from app.session import ACTIVE_SESSION
from app.transcription import (
    has_speech_signal,
    transcribe_audio,
)


from app.memory import (
    approve_memory,
    delete_memory_by_id,
    delete_user_memory_by_id,
    get_pending_memory_review_records,
    list_all_memories,
    list_user_memories,
    reject_memory,
)

WEB_ROOT = PROJECT_ROOT / "web"
MAX_REQUEST_BYTES = 64 * 1024
MAX_AUDIO_REQUEST_BYTES = 5 * 1024 * 1024


class CompanionRuntimeState:
    """
    Small presentation/runtime state for the web interface.

    This is not companion emotion or conversation state. It exists only
    to tell presentation layers whether a turn is currently being
    generated.
    """

    def __init__(self):
        self._lock = RLock()
        self._active_turns = 0
        # Punch #35: photo renders run on a background thread after
        # the reply is sent, so the browser needs its own signal that
        # a photo is still on the way. The counter is the number of
        # renders in flight; failures are counted so the placeholder
        # can say "didn't come out" instead of vanishing silently.
        self._pending_photos = 0
        self._photo_failures = 0
        # Milestone-13 punch: speech synthesis runs on a background
        # thread and can lag the reply text badly on cold models (MPS
        # first-synthesis). The browser needs to tell "still cooking"
        # from "failed" so it shows a pending hint instead of an
        # immediate retry affordance. Mirrors the photo counters.
        self._pending_speech = 0
        # T6: the most recent emotion the companion declared this
        # session, so the avatar can follow the mood. None until the
        # first tagged reply; a missing tag keeps the previous value
        # rather than snapping back to neutral.
        self._emotion = None

    def begin_turn(self):
        with self._lock:
            self._active_turns += 1

    def end_turn(self):
        with self._lock:
            self._active_turns = max(
                0,
                self._active_turns - 1,
            )

    def status(self) -> str:
        with self._lock:
            if self._active_turns:
                return "thinking"

            return "ready"

    def begin_photos(self, count):
        with self._lock:
            self._pending_photos = max(0, int(count))
            self._photo_failures = 0

    def end_photo(self, failed=False):
        with self._lock:
            self._pending_photos = max(
                0,
                self._pending_photos - 1,
            )
            if failed:
                self._photo_failures += 1

    def photo_status(self):
        with self._lock:
            return {
                "pending": self._pending_photos,
                "failed": self._photo_failures,
            }

    def begin_speech(self):
        with self._lock:
            self._pending_speech += 1

    def end_speech(self):
        with self._lock:
            self._pending_speech = max(0, self._pending_speech - 1)

    def speech_status(self):
        with self._lock:
            return {"pending": self._pending_speech}

    def set_emotion(self, emotion):
        if emotion is None:
            return
        with self._lock:
            self._emotion = emotion

    def emotion(self):
        with self._lock:
            return self._emotion


RUNTIME_STATE = CompanionRuntimeState()


def _serialize_transcript_entry(entry):
    return asdict(entry)


def _active_gallery():
    """Gallery for the active companion.

    Gallery endpoints always operate on the active companion only:
    there is no companion selector in the API, which keeps gallery
    access user-only and scoped to one companion by construction.
    """

    return CompanionGallery(ACTIVE_COMPANION.id)


# Qwen-Image model file names as installed on the image box. These
# are fixed deployment facts of the 3090box ComfyUI install, not
# user-facing settings; the user-facing settings are endpoint, lora,
# and strength.
QWEN_UNET = "split_files/diffusion_models/qwen_image_fp8_e4m3fn.safetensors"
QWEN_CLIP = "qwen_2.5_vl_7b_fp8_scaled.safetensors"
QWEN_VAE = "qwen_image_vae.safetensors"


def _photo_service(identity=None):
    """Build a PhotoService from current application settings.

    ``identity`` is the active companion's ImageIdentity: its LoRA
    file and strength win over the app-global settings, which remain
    the fallback. Returns None when image generation is disabled.
    """

    settings = APPLICATION_SETTINGS.state()

    if not settings.image_enabled:
        return None

    lora_name = (
        identity.lora
        if identity is not None and identity.lora
        else settings.image_lora
    )
    lora_strength = (
        identity.strength
        if identity is not None and identity.strength is not None
        else settings.image_strength
    )

    config = ComfyUIConfig(
        endpoint=settings.image_endpoint,
        workflow_mode=QWEN_WORKFLOW_VERSION,
        unet=QWEN_UNET,
        clip=QWEN_CLIP,
        vae=QWEN_VAE,
        lora_name=lora_name,
        lora_strength=lora_strength,
        steps=25,
        cfg=3.1,
        sampler_name="euler",
        scheduler="simple",
        request_timeout=15.0,
    )

    return PhotoService(ComfyUIProvider(config))


def _generate_photo(description):
    """One shared photo call for both triggers.

    Returns the PhotoService result dict, or a truthful failure dict
    when image generation is disabled.
    """

    identity = effective_image_identity(ACTIVE_COMPANION)

    if identity is None:
        # Punch #39: never silently render a companion as someone
        # else. Without an image identity this companion simply
        # cannot take photos yet.
        return {
            "ok": False,
            "error_code": "invalid_request",
            "detail": (
                f"{ACTIVE_COMPANION.display_name} can't take "
                "photos yet: their photo identity isn't set up. "
                "Add a trained image model in their settings."
            ),
        }

    service = _photo_service(identity)

    if service is None:
        return {
            "ok": False,
            "error_code": "invalid_request",
            "detail": "image generation is disabled",
        }

    # Friendly missing-LoRA check: a named file that isn't on the
    # image server fails here with setup guidance, not as a raw
    # provider error or a wrong-face render. An unreadable listing
    # is treated as "unknown" and lets the request through.
    available = service.list_loras()

    if available is not None and identity.lora not in available:
        return {
            "ok": False,
            "error_code": "invalid_request",
            "detail": (
                "Photo setup isn't complete yet: the image model "
                f"file '{identity.lora}' wasn't found on the image "
                "server. Check the companion's photo settings."
            ),
        }

    return service.request_photo(
        ACTIVE_COMPANION.id,
        description=description,
        identity=identity,
    )


def _fulfill_turn_photos(turn):
    """Generate and attach companion-authored photos for a turn.

    Runs on a background thread after the turn response has been
    sent: a slow render never delays the reply. Each artifact is
    attached to the newest durable companion message, which is the
    turn's own reply, so the browser's transcript poll picks the
    image up as soon as it lands.
    """

    for description in getattr(turn, "photo_requests", ()):
        rendered = False
        attached = False
        try:
            result = _generate_photo(description)

            if result.get("ok"):
                rendered = True
                try:
                    attached = ACTIVE_SESSION.attach_last_image_to_message(
                        result["artifact"]["artifact_id"],
                        caption=description,
                    )
                    if attached:
                        event_hub.publish("media_attached")
                except Exception as exc:
                    print(f"Photo attach failed: {exc}")

                if not attached:
                    # A rendered photo with no message to host it is
                    # an orphan, not a failed render: the file is in
                    # the gallery and the user should not be told the
                    # photo "didn't come out". A photo-only turn (the
                    # companion wrote only a marker) produces no
                    # companion message, so there is nothing to attach
                    # to. Logged loudly because it is a real defect.
                    print(
                        "Photo rendered but could not attach to a "
                        f"message (orphaned in gallery): "
                        f"{result['artifact']['artifact_id']}"
                    )
        finally:
            # Punch #35: every render clears the placeholder whether
            # it landed, failed, or threw — the counter can never leak.
            # Only a render that never produced a file counts as a
            # failure; an orphaned success is not one.
            RUNTIME_STATE.end_photo(failed=not rendered)


def _start_photos_background(turn):
    # Punch #35: register the pending count before the thread starts
    # so the browser's next /api/state poll already sees it.
    RUNTIME_STATE.begin_photos(
        len(getattr(turn, "photo_requests", ()))
    )
    thread = Thread(
        target=_fulfill_turn_photos,
        args=(turn,),
        daemon=True,
        name="companion-photo",
    )
    thread.start()


def _serialize_application_settings():
    return (
        runtime_application_settings_payload(
            APPLICATION_SETTINGS.state()
        )
    )


def _audio_update_from_payload(payload):
    if not isinstance(payload, dict):
        raise ValueError(
            "JSON body must be an object"
        )

    allowed = {
        "voice_enabled",
        "volume",
    }

    unknown = set(payload) - allowed

    if unknown:
        raise ValueError(
            "Unsupported audio setting: "
            + ", ".join(sorted(unknown))
        )

    if not payload:
        raise ValueError(
            "No audio setting was provided"
        )

    update = {}

    if "voice_enabled" in payload:
        enabled = payload["voice_enabled"]

        if not isinstance(enabled, bool):
            raise ValueError(
                "voice_enabled must be a boolean"
            )

        update["voice_enabled"] = enabled

    if "volume" in payload:
        volume = payload["volume"]

        if (
            isinstance(volume, bool)
            or not isinstance(
                volume,
                (int, float),
            )
        ):
            raise ValueError(
                "volume must be a number"
            )

        volume = float(volume)

        if not 0.0 <= volume <= 1.0:
            raise ValueError(
                "volume must be between 0.0 and 1.0"
            )

        update["volume"] = volume

    return update


def _turn_payload(turn):
    """Serialize a turn for the browser.

    The presentation state is deliberately hidden: it is the runtime's
    internal delivery decision, not conversation content. The browser
    sees the same turn payload it saw before the state existed.
    """

    payload = asdict(turn)
    payload.pop("presentation", None)
    return payload


def _retain_speech_artifact(artifact_id, message_id=None):
    """Attach a freshly retained speech artifact to its message.

    Runs on the speech thread after playback. When `message_id` is
    given the artifact is bound to that exact message (captured at
    synthesis start); the newest-companion-message fallback is only
    for callers without a binding, and races a newer turn landing
    mid-synthesis. Attaching fails soft; the retention cap then
    prunes the oldest overflow so the store stays bounded without a
    separate maintenance pass.
    """

    try:
        if message_id is not None:
            ACTIVE_SESSION.attach_speech_to_message(
                message_id,
                artifact_id,
            )
        else:
            ACTIVE_SESSION.attach_last_speech_to_message(
                artifact_id
            )
        event_hub.publish("media_attached")
    except Exception as exc:
        print(f"Speech attach failed: {exc}")

    try:
        cap = APPLICATION_SETTINGS.state().retained_speech_cap
        SpeechArtifactStore(
            ACTIVE_COMPANION.id
        ).enforce_cap(cap)
    except Exception as exc:
        print(f"Speech cap enforcement failed: {exc}")


# Speech generation token (milestone 7, increment 1): every new user turn
# bumps the generation, and a synthesis worker only retains its artifact
# while its captured generation is still current. This cancels queued or
# in-flight speech from an obsolete turn once a newer turn arrives — the
# server-side half of barge-in. The browser stops local playback and calls
# POST /api/speech/cancel for turns that arrive without a new synthesis.
_SPEECH_GENERATION = 0
_SPEECH_GENERATION_LOCK = Lock()


def _current_speech_generation():
    with _SPEECH_GENERATION_LOCK:
        return _SPEECH_GENERATION


def _next_speech_generation():
    global _SPEECH_GENERATION
    with _SPEECH_GENERATION_LOCK:
        _SPEECH_GENERATION += 1
        return _SPEECH_GENERATION


def cancel_speech():
    """Invalidate queued/in-flight speech from earlier turns."""
    return _next_speech_generation()


def make_browser_chunk_publisher(generation):
    """Build an on_chunk callback that streams each WAV to the browser.

    Milestone 7 browser-playback refactor: companion speech is played
    by the browser (not by pw-play on the server), so stop/cancel and
    barge-in work through the same client-side handle as every other
    audio element. Each finished chunk is base64-encoded into a
    speech_chunk SSE event carrying its generation, so the client can
    drop chunks from superseded turns.

    The callback claims ownership of every chunk — even a stale one —
    so the provider never falls back to stitched server-side playback
    for a cancelled turn.
    """
    seq = [0]

    def publish_chunk(path):
        if generation is not None and (
            generation != _current_speech_generation()
        ):
            # Stale turn: claim the chunk (no fallback playback) but
            # deliver nothing.
            return True
        try:
            raw = Path(path).read_bytes()
        except OSError as exc:
            print(f"Speech chunk delivery skipped: {exc}")
            return True
        seq[0] += 1
        event_hub.publish(
            "speech_chunk",
            json.dumps(
                {
                    "seq": seq[0],
                    "generation": generation,
                    "audio_b64": base64.b64encode(raw).decode(
                        "ascii"
                    ),
                }
            ),
        )
        return True

    return publish_chunk


def _speak_background_worker(
    text,
    presentation=None,
    emotion=None,
    generation=None,
    message_id=None,
):
    # Text success survives speech failure: the turn has already been
    # delivered, so a synthesis error is logged, never propagated.
    if generation is not None and generation != _current_speech_generation():
        # A newer turn started while this synthesis was queued.
        return

    def retain_if_current(artifact_id):
        if generation is not None and (
            generation != _current_speech_generation()
        ):
            # A newer turn started mid-synthesis. The reply text is
            # already in the transcript, so the audio still belongs
            # to that message: link it (playable from the transcript)
            # but never auto-play - the streaming chunk path drops
            # stale generations independently. Dropping the link
            # instead left messages with an existing-but-orphaned WAV
            # (live-test finding C5).
            event_hub.publish("speech_discarded")
        _retain_speech_artifact(artifact_id, message_id)

    try:
        AUDIO_OUTPUT.speak(
            text,
            presentation=presentation,
            emotion=emotion,
            on_chunk=make_browser_chunk_publisher(generation),
            on_artifact=retain_if_current,
        )
    except Exception as exc:
        print(
            f"\nTTS ERROR: {exc}\n"
        )
    finally:
        # Pre-buffer gate opener: the browser may hold streamed
        # playback until speech_prebuffer_seconds of audio is queued;
        # this says no more chunks are coming for this generation, so
        # short replies start immediately instead of waiting forever.
        event_hub.publish(
            "speech_end",
            json.dumps({"generation": generation}),
        )
        RUNTIME_STATE.end_speech()


def _start_speech_background(
    text,
    presentation=None,
    emotion=None,
    message_id=None,
):
    # Register the pending count before the thread starts so the
    # browser's next /api/state poll already sees it (same ordering
    # guarantee as begin_photos).
    RUNTIME_STATE.begin_speech()
    thread = Thread(
        target=_speak_background_worker,
        args=(
            text,
            presentation,
            emotion,
            _current_speech_generation(),
            message_id,
        ),
        daemon=True,
        name="companion-tts",
    )
    thread.start()
