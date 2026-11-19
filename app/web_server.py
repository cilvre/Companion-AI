from dataclasses import asdict
import json
import mimetypes
from pathlib import Path
import tempfile
from threading import RLock, Thread
from urllib.parse import parse_qs, urlparse
from http.server import (
    BaseHTTPRequestHandler,
    ThreadingHTTPServer,
)

from app.application_settings import (
    APPLICATION_SETTINGS,
)
from app.settings_scope import (
    blocked_runtime_application_settings,
    runtime_application_settings_payload,
)
from app.audio_devices import (
    discover_audio_output_devices,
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
    get_pending_memory_review_records,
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


def _photo_service():
    """Build a PhotoService from current application settings.

    Returns None when image generation is disabled.
    """

    settings = APPLICATION_SETTINGS.state()

    if not settings.image_enabled:
        return None

    config = ComfyUIConfig(
        endpoint=settings.image_endpoint,
        workflow_mode=QWEN_WORKFLOW_VERSION,
        unet=QWEN_UNET,
        clip=QWEN_CLIP,
        vae=QWEN_VAE,
        lora_name=settings.image_lora,
        lora_strength=settings.image_strength,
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

    service = _photo_service()

    if service is None:
        return {
            "ok": False,
            "error_code": "invalid_request",
            "detail": "image generation is disabled",
        }

    return service.request_photo(
        ACTIVE_COMPANION.id,
        description=description,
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
        result = _generate_photo(description)

        if result.get("ok"):
            try:
                ACTIVE_SESSION.attach_last_image_to_message(
                    result["artifact"]["artifact_id"],
                    caption=description,
                )
            except Exception:
                pass


def _start_photos_background(turn):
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


def _retain_speech_artifact(artifact_id):
    """Attach a freshly retained speech artifact to its message.

    Runs on the speech thread after playback. Attaching fails soft;
    the retention cap then prunes the oldest overflow so the store
    stays bounded without a separate maintenance pass.
    """

    try:
        ACTIVE_SESSION.attach_last_speech_to_message(
            artifact_id
        )
    except Exception as exc:
        print(f"Speech attach failed: {exc}")

    try:
        cap = APPLICATION_SETTINGS.state().retained_speech_cap
        SpeechArtifactStore(
            ACTIVE_COMPANION.id
        ).enforce_cap(cap)
    except Exception as exc:
        print(f"Speech cap enforcement failed: {exc}")


def _speak_background_worker(text, presentation=None, emotion=None):
    # Text success survives speech failure: the turn has already been
    # delivered, so a synthesis error is logged, never propagated.
    try:
        AUDIO_OUTPUT.speak(
            text,
            presentation=presentation,
            emotion=emotion,
            on_artifact=_retain_speech_artifact,
        )
    except Exception as exc:
        print(
            f"\nTTS ERROR: {exc}\n"
        )


def _start_speech_background(text, presentation=None, emotion=None):
    thread = Thread(
        target=_speak_background_worker,
        args=(text, presentation, emotion),
        daemon=True,
        name="companion-tts",
    )
    thread.start()


class CompanionRequestHandler(
    BaseHTTPRequestHandler
):
    server_version = "CompanionAI/0.1"

    def log_message(
        self,
        format,
        *args,
    ):
        # Keep the local companion console quiet.
        return

    def _send_bytes(
        self,
        content,
        *,
        content_type,
        status=200,
    ):
        self.send_response(status)
        self.send_header(
            "Content-Type",
            content_type,
        )
        self.send_header(
            "Content-Length",
            str(len(content)),
        )
        self.send_header(
            "Cache-Control",
            "no-store",
        )
        self.end_headers()
        self.wfile.write(content)

    def _send_json(
        self,
        payload,
        *,
        status=200,
    ):
        content = json.dumps(
            payload,
        ).encode("utf-8")

        self._send_bytes(
            content,
            content_type=(
                "application/json; charset=utf-8"
            ),
            status=status,
        )

    def _send_json_error(
        self,
        message,
        *,
        status=400,
        error_code=None,
    ):
        payload = {"error": message}

        if error_code:
            payload["error_code"] = error_code

        self._send_json(
            payload,
            status=status,
        )

    def _read_json(self):
        raw_length = self.headers.get(
            "Content-Length",
            "0",
        )

        try:
            length = int(raw_length)
        except ValueError as exc:
            raise ValueError(
                "Invalid Content-Length"
            ) from exc

        if length <= 0:
            raise ValueError(
                "Request body is required"
            )

        if length > MAX_REQUEST_BYTES:
            raise ValueError(
                "Request body is too large"
            )

        raw = self.rfile.read(length)

        try:
            return json.loads(
                raw.decode("utf-8")
            )
        except (
            UnicodeDecodeError,
            json.JSONDecodeError,
        ) as exc:
            raise ValueError(
                "Invalid JSON body"
            ) from exc

    def _read_wav(self):
        content_type = (
            self.headers.get(
                "Content-Type",
                "",
            )
            .split(";", 1)[0]
            .strip()
            .lower()
        )

        if content_type not in {
            "audio/wav",
            "audio/x-wav",
        }:
            raise ValueError(
                "Content-Type must be audio/wav"
            )

        raw_length = self.headers.get(
            "Content-Length",
            "0",
        )

        try:
            length = int(raw_length)
        except ValueError as exc:
            raise ValueError(
                "Invalid Content-Length"
            ) from exc

        if length <= 0:
            raise ValueError(
                "Audio body is required"
            )

        if length > MAX_AUDIO_REQUEST_BYTES:
            raise ValueError(
                "Audio recording is too large"
            )

        content = self.rfile.read(length)

        if (
            len(content) < 12
            or content[:4] != b"RIFF"
            or content[8:12] != b"WAVE"
        ):
            raise ValueError(
                "Audio body is not a WAV file"
            )

        return content

    def _serve_file(
        self,
        path,
        *,
        content_type=None,
    ):
        path = Path(path)

        if not path.is_file():
            self.send_error(404)
            return

        content = path.read_bytes()

        if content_type is None:
            content_type = (
                mimetypes.guess_type(path.name)[0]
                or "application/octet-stream"
            )

        if (
            content_type.startswith("text/")
            or content_type
            in {
                "application/javascript",
                "application/json",
            }
        ):
            content_type += "; charset=utf-8"

        self._send_bytes(
            content,
            content_type=content_type,
        )

    def _serve_pending_memories(self):
        records = (
            get_pending_memory_review_records()
        )

        self._send_json(
            {
                "pending": records,
                "count": len(records),
            }
        )

    def _handle_pending_memory_action(
        self,
        action,
    ):
        try:
            payload = self._read_json()
        except ValueError as exc:
            self._send_json_error(
                str(exc)
            )
            return

        if not isinstance(payload, dict):
            self._send_json_error(
                "JSON body must be an object"
            )
            return

        allowed = {
            "source",
            "memory_id",
        }

        unknown = set(payload) - allowed

        if unknown:
            self._send_json_error(
                "Unknown memory review field: "
                + sorted(unknown)[0]
            )
            return

        source = payload.get("source")
        memory_id = payload.get("memory_id")

        if source not in {
            "companion",
            "shared",
        }:
            self._send_json_error(
                "source must be companion or shared"
            )
            return

        if (
            isinstance(memory_id, bool)
            or not isinstance(memory_id, int)
            or memory_id <= 0
        ):
            self._send_json_error(
                "memory_id must be a positive integer"
            )
            return

        records = (
            get_pending_memory_review_records()
        )

        matches = [
            record
            for record in records
            if (
                record["source"] == source
                and record["memory_id"]
                == memory_id
            )
        ]

        if len(matches) != 1:
            self._send_json_error(
                "Pending memory not found",
                status=404,
            )
            return

        record = matches[0]

        if action == "approve":
            changed = approve_memory(
                record["category"],
                record["key"],
                record["value"],
                source=source,
                memory_id=memory_id,
            )

        elif action == "reject":
            changed = reject_memory(
                record["category"],
                record["key"],
                record["value"],
                source=source,
                memory_id=memory_id,
            )

        else:
            raise RuntimeError(
                "Unknown memory review action"
            )

        if not changed:
            self._send_json_error(
                "Pending memory changed before "
                "the review action completed",
                status=409,
            )
            return

        remaining = (
            get_pending_memory_review_records()
        )

        self._send_json(
            {
                "ok": True,
                "action": action,
                "memory": record,
                "pending_count": len(
                    remaining
                ),
            }
        )

    def _serve_state(self):
        audio_state = AUDIO_OUTPUT.state()

        playback_state = (
            AUDIO_OUTPUT.playback_state()
        )

        avatar = ACTIVE_COMPANION.avatar_for()

        avatar_available = bool(
            avatar is not None
            and avatar.is_file()
        )

        self._send_json(
            {
                "online": True,
                "status": RUNTIME_STATE.status(),
                "companion": {
                    "id": ACTIVE_COMPANION.id,
                    "display_name": (
                        ACTIVE_COMPANION.display_name
                    ),
                    "avatar_url": (
                        "/api/avatar"
                        if avatar_available
                        else None
                    ),
                },
                "audio": {
                    "voice_enabled": (
                        audio_state.voice_enabled
                    ),
                    "volume": audio_state.volume,
                    "playback": {
                        "fallback_active": (
                            playback_state
                            .fallback_active
                        ),
                        "effective_volume": (
                            playback_state
                            .effective_volume
                        ),
                        "requested_output_device_id": (
                            playback_state
                            .requested_output_device_id
                        ),
                        "fallback_reason": (
                            playback_state
                            .fallback_reason
                        ),
                    },
                },
                "settings": (
                    _serialize_application_settings()
                ),
            }
        )

    def _serve_audio_devices(self):
        try:
            devices = discover_audio_output_devices()
        except RuntimeError as exc:
            self._send_json_error(
                str(exc),
                status=503,
            )
            return

        self._send_json(
            {
                "devices": [
                    asdict(device)
                    for device in devices
                ],
            }
        )

    def _serve_companions(self):
        try:
            companions = discover_companions()
        except (
            OSError,
            ValueError,
        ) as exc:
            self._send_json_error(
                "Companion discovery failed: "
                f"{exc}",
                status=503,
            )
            return

        self._send_json(
            {
                "companions": [
                    {
                        "id": companion.id,
                        "display_name": (
                            companion.display_name
                        ),
                    }
                    for companion in companions
                ],
            }
        )


    def _serve_settings(self):
        self._send_json(
            {
                "settings": (
                    _serialize_application_settings()
                ),
            }
        )

    def _serve_transcript(
        self,
        parsed,
    ):
        query = parse_qs(parsed.query)

        raw_before = query.get(
            "before_message",
            [None],
        )[0]

        if raw_before is not None:
            self._serve_transcript_older(
                query,
                raw_before,
            )
            return

        raw_after = query.get(
            "after",
            ["0"],
        )[0]

        try:
            after = int(raw_after)
        except ValueError:
            self._send_json_error(
                "after must be an integer"
            )
            return

        if after < 0:
            self._send_json_error(
                "after must not be negative"
            )
            return

        # A small inclusive tail (since=last-2) lets the poll re-check
        # the newest rows for media that attached after they first
        # streamed; in-place media updates are idempotent.
        raw_since = query.get("since", [None])[0]

        if raw_since is not None:
            try:
                since = int(raw_since)
            except ValueError:
                self._send_json_error(
                    "since must be an integer"
                )
                return

            if since < 0:
                self._send_json_error(
                    "since must not be negative"
                )
                return

            entries = ACTIVE_SESSION.entries_at_or_after(
                since
            )
        else:
            entries = ACTIVE_SESSION.entries_after(
                after
            )

        payload = [
            _serialize_transcript_entry(entry)
            for entry in entries
        ]

        self._enrich_entries_with_images(payload)

        self._send_json(
            {
                "entries": payload,
                "older_available": (
                    ACTIVE_SESSION.older_available
                ),
            }
        )

    def _serve_transcript_older(
        self,
        query,
        before_message,
    ):
        raw_limit = query.get(
            "limit",
            ["100"],
        )[0]

        try:
            limit = int(raw_limit)
        except ValueError:
            self._send_json_error(
                "limit must be an integer"
            )
            return

        try:
            entries, has_more = (
                ACTIVE_SESSION.older_messages(
                    before_message,
                    limit=limit,
                )
            )
        except (
            RuntimeConversationError,
            ValueError,
        ) as exc:
            self._send_json_error(
                str(exc),
                status=400,
            )
            return

        payload = list(entries)

        self._enrich_entries_with_images(payload)

        self._send_json(
            {
                "entries": payload,
                "has_more": has_more,
            }
        )

    def _enrich_entries_with_images(self, entries):
        """Attach linked gallery artifact ids to transcript entries.

        Entries without a durable message id, or whose message has no
        linked images, get an empty images list. A lookup failure
        never breaks the transcript: entries simply carry no images.
        """

        message_ids = [
            entry["message_id"]
            for entry in entries
            if entry.get("message_id")
        ]

        images_by_message = {}

        if message_ids:
            lookup = getattr(
                ACTIVE_SESSION,
                "message_images_map",
                None,
            )

            if callable(lookup):
                try:
                    images_by_message = lookup(message_ids)
                except Exception:
                    images_by_message = {}

        speech_by_message = {}

        if message_ids:
            lookup = getattr(
                ACTIVE_SESSION,
                "message_speech_map",
                None,
            )

            if callable(lookup):
                try:
                    speech_by_message = lookup(message_ids)
                except Exception:
                    speech_by_message = {}

        for entry in entries:
            entry["images"] = list(
                images_by_message.get(
                    entry.get("message_id"),
                    (),
                )
            )
            entry["speech"] = speech_by_message.get(
                entry.get("message_id")
            )

    def _serve_speech(self, parsed):
        artifact_ids = parse_qs(parsed.query).get(
            "artifact_id",
            [],
        )

        artifact_id = (
            artifact_ids[0].strip()
            if artifact_ids
            else ""
        )

        if not artifact_id:
            self._send_json_error(
                "artifact_id is required"
            )
            return

        try:
            store = SpeechArtifactStore(
                ACTIVE_COMPANION.id
            )
            content = store.read_bytes(artifact_id)
        except SpeechArtifactError as exc:
            self._send_json_error(
                f"Speech could not be read: {exc}",
                status=404,
            )
            return

        self._send_bytes(
            content,
            content_type="audio/wav",
        )

    def _handle_speech_regenerate(self):
        """Re-synthesize one companion message's speech with a fresh take.

        Regeneration is an explicit new synthesis (new seed, so a
        genuinely different delivery); the stored original of the
        new take replaces the message's speech link. The browser
        plays the result from history rather than the host speaking
        it again, so this path synthesizes without host playback.
        """

        try:
            payload = self._read_json()
        except ValueError as exc:
            self._send_json_error(str(exc))
            return

        if not isinstance(payload, dict):
            self._send_json_error(
                "JSON body must be an object"
            )
            return

        message_id = str(
            payload.get("message_id") or ""
        ).strip()

        if not message_id:
            self._send_json_error(
                "message_id is required"
            )
            return

        text = ACTIVE_SESSION.companion_message_text(
            message_id
        )

        if text is None:
            self._send_json_error(
                "No companion message with that id",
                status=404,
            )
            return

        from app.presentation_state import (
            build_presentation_state,
        )
        from app.speech_output import _retain_speech

        state = build_presentation_state(None)

        # Synthesize without host playback: decline every chunk so
        # the provider returns one stitched file, then retain it and
        # replace this message's speech link.
        from app.application_settings import APPLICATION_SETTINGS as _AS
        from app.speech_provider import (
            resolve_runtime_speech_provider,
        )
        from app.speech_provider import SpeechSynthesisRequest
        from app.speech_text import prepare_text_for_speech

        settings = _AS.state()
        spoken_text = prepare_text_for_speech(text)

        if not spoken_text:
            self._send_json_error(
                "That message has no spoken content",
                status=400,
            )
            return

        try:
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
                emotion=state.emotion,
                speech_seed=state.speech_seed,
            )

            if hasattr(
                provider,
                "synthesize_streaming",
            ):
                host_output = (
                    provider.synthesize_streaming(
                        request,
                        lambda path: False,
                    )
                )
            else:
                host_output = provider.synthesize(request)
        except Exception as exc:
            print(f"\nREGENERATE ERROR: {exc}\n")
            self._send_json_error(
                "Speech could not be regenerated.",
                status=502,
            )
            return

        if not host_output:
            self._send_json_error(
                "Speech could not be regenerated.",
                status=502,
            )
            return

        artifact_id = _retain_speech(
            [],
            host_output,
            emotion=state.emotion,
            speech_seed=state.speech_seed,
            generation_seconds=None,
        )

        if not artifact_id:
            self._send_json_error(
                "Speech could not be retained.",
                status=500,
            )
            return

        ACTIVE_SESSION.attach_speech_to_message(
            message_id,
            artifact_id,
        )

        try:
            SpeechArtifactStore(
                ACTIVE_COMPANION.id
            ).enforce_cap(settings.retained_speech_cap)
        except Exception as exc:
            print(f"Speech cap enforcement failed: {exc}")

        self._send_json(
            {
                "speech": {
                    "artifact_id": artifact_id,
                    "message_id": message_id,
                }
            }
        )

    def _serve_avatar(self):
        avatar = ACTIVE_COMPANION.avatar_for()

        if (
            avatar is None
            or not avatar.is_file()
        ):
            self.send_error(404)
            return

        self._serve_file(avatar)

    def _serve_gallery(self):
        gallery = _active_gallery()

        try:
            images = gallery.list_images()
        except ImageArtifactError as exc:
            self._send_json_error(
                f"Gallery listing failed: {exc}",
                status=500,
            )
            return

        self._send_json(
            {
                "images": [
                    {
                        "artifact_id": image.artifact_id,
                        "filename": image.filename,
                        "format": image.format,
                        "width": image.width,
                        "height": image.height,
                        "byte_size": image.byte_size,
                        "created_at": (
                            image.created_at.isoformat()
                        ),
                        "prompt": image.provenance.prompt,
                        "url": (
                            "/api/gallery/image?artifact_id="
                            + image.artifact_id
                        ),
                    }
                    for image in images
                ],
            }
        )

    def _serve_gallery_image(self, parsed):
        artifact_ids = parse_qs(parsed.query).get(
            "artifact_id",
            [],
        )

        artifact_id = (
            artifact_ids[0].strip()
            if artifact_ids
            else ""
        )

        if not artifact_id:
            self._send_json_error(
                "artifact_id is required"
            )
            return

        gallery = _active_gallery()

        try:
            record = gallery.get_image(artifact_id)

            if record is None:
                self._send_json_error(
                    "Image not found",
                    status=404,
                )
                return

            content = gallery.read_image_bytes(artifact_id)
        except ImageArtifactError as exc:
            self._send_json_error(
                f"Image could not be read: {exc}",
                status=500,
            )
            return

        if content is None:
            self._send_json_error(
                "Image not found",
                status=404,
            )
            return

        self._send_bytes(
            content,
            content_type=(
                "image/png"
                if record.format == "png"
                else "image/jpeg"
            ),
        )

    def _handle_gallery_delete(self):
        try:
            payload = self._read_json()
        except ValueError as exc:
            self._send_json_error(str(exc))
            return

        if not isinstance(payload, dict):
            self._send_json_error(
                "JSON body must be an object"
            )
            return

        unknown = set(payload) - {"artifact_id"}

        if unknown:
            self._send_json_error(
                "Unknown gallery field: "
                + sorted(unknown)[0]
            )
            return

        artifact_id = payload.get("artifact_id")

        if (
            not isinstance(artifact_id, str)
            or not artifact_id.strip()
        ):
            self._send_json_error(
                "artifact_id must be a non-empty string"
            )
            return

        gallery = _active_gallery()

        try:
            deleted = gallery.delete_image(artifact_id)
        except ImageArtifactError as exc:
            self._send_json_error(
                f"Image could not be deleted: {exc}",
                status=500,
            )
            return

        if not deleted:
            self._send_json_error(
                "Image not found",
                status=404,
            )
            return

        self._send_json(
            {
                "ok": True,
                "artifact_id": artifact_id,
            }
        )

    def _handle_transcribe(self):
        try:
            audio = self._read_wav()
        except ValueError as exc:
            self._send_json_error(
                str(exc)
            )
            return

        temporary_path = None

        try:
            with tempfile.NamedTemporaryFile(
                suffix=".wav",
                delete=False,
            ) as handle:
                handle.write(audio)
                temporary_path = Path(
                    handle.name
                )

            text = transcribe_audio(
                temporary_path
            ).strip()

        except Exception as exc:
            print(
                f"\nWEB TRANSCRIPTION ERROR: {exc}\n"
            )

            self._send_json_error(
                "The recording could not "
                "be transcribed.",
                status=500,
            )
            return

        finally:
            if temporary_path is not None:
                temporary_path.unlink(
                    missing_ok=True
                )

        if not text:
            self._send_json_error(
                "No speech was recognized.",
                status=422,
            )
            return

        self._send_json(
            {
                "text": text,
            }
        )

    def _handle_message(self):
        try:
            payload = self._read_json()
        except ValueError as exc:
            self._send_json_error(str(exc))
            return

        if not isinstance(payload, dict):
            self._send_json_error(
                "JSON body must be an object"
            )
            return

        text = payload.get("text")
        source = payload.get(
            "source",
            "text",
        )

        if source not in {
            "text",
            "voice",
        }:
            self._send_json_error(
                "source must be text or voice"
            )
            return

        if not isinstance(text, str):
            self._send_json_error(
                "text must be a string"
            )
            return

        text = text.strip()

        if not text:
            self._send_json_error(
                "text must not be empty"
            )
            return

        RUNTIME_STATE.begin_turn()

        try:
            turn = ACTIVE_SESSION.submit(
                text,
                source=source,
            )
        except Exception as exc:
            RUNTIME_STATE.end_turn()

            print(
                f"\nWEB TURN ERROR: {exc}\n"
            )

            self._send_json_error(
                "The companion could not "
                "complete that turn.",
                status=500,
            )
            return

        if turn.response_text:
            _start_speech_background(
                turn.response_text,
                presentation=getattr(turn, "presentation", None),
                emotion=getattr(turn, "emotion", None),
            )

        presentation = getattr(turn, "presentation", None)
        photo_requests = (
            presentation.photo_requests
            if presentation is not None
            else getattr(turn, "photo_requests", ())
        )
        if photo_requests:
            _start_photos_background(turn)

        try:
            self._send_json(
                {
                    "turn": _turn_payload(turn),
                }
            )
        finally:
            # Keep "thinking" true until the textual response has
            # actually been sent back to the browser. TTS continues
            # independently in its background thread.
            RUNTIME_STATE.end_turn()


    def _handle_gallery_generate(self):
        try:
            payload = self._read_json()
        except ValueError as exc:
            self._send_json_error(str(exc))
            return

        if not isinstance(payload, dict):
            self._send_json_error(
                "JSON body must be an object"
            )
            return

        description = payload.get("description")

        if description is not None and not isinstance(
            description,
            str,
        ):
            self._send_json_error(
                "description must be a string or null"
            )
            return

        result = _generate_photo(description)

        if not result.get("ok"):
            self._send_json_error(
                result.get("detail", "photo generation failed"),
                error_code=result.get("error_code"),
                status=502,
            )
            return

        self._send_json(
            {
                "photo": result["artifact"],
                "prompt": result["prompt"],
                "seed": result["seed"],
            }
        )

    def _handle_settings(self):
        try:
            payload = self._read_json()
        except ValueError as exc:
            self._send_json_error(str(exc))
            return

        if not isinstance(payload, dict):
            self._send_json_error(
                "JSON body must be an object"
            )
            return

        blocked = (
            blocked_runtime_application_settings(
                payload
            )
        )

        if blocked:
            self._send_json_error(
                "Preflight-only application "
                "settings cannot be changed while "
                "a companion is active: "
                + ", ".join(blocked),
                status=409,
            )
            return

        if (
            "startup_companion_mode" in payload
            or "default_companion_id" in payload
        ):
            current = APPLICATION_SETTINGS.state()

            startup_mode = payload.get(
                "startup_companion_mode",
                current.startup_companion_mode,
            )

            default_companion_id = payload.get(
                "default_companion_id",
                current.default_companion_id,
            )

            if (
                startup_mode == "default"
                and isinstance(
                    default_companion_id,
                    str,
                )
                and default_companion_id.strip()
            ):
                try:
                    companions = discover_companions()
                except (
                    OSError,
                    ValueError,
                ) as exc:
                    self._send_json_error(
                        "Companion discovery failed: "
                        f"{exc}",
                        status=503,
                    )
                    return

                available_ids = {
                    companion.id
                    for companion in companions
                }

                if (
                    default_companion_id
                    not in available_ids
                ):
                    self._send_json_error(
                        "default_companion_id does "
                        "not identify an available "
                        "companion"
                    )
                    return

        try:
            state = APPLICATION_SETTINGS.update(
                **payload
            )
        except (
            TypeError,
            ValueError,
        ) as exc:
            self._send_json_error(str(exc))
            return

        if "output_device_id" in payload:
            AUDIO_OUTPUT.clear_playback_state()

        self._send_json(
            {
                "settings": (
                    runtime_application_settings_payload(
                        state
                    )
                ),
            }
        )

    def _handle_audio(self):
        try:
            payload = self._read_json()
            update = _audio_update_from_payload(
                payload
            )
        except ValueError as exc:
            self._send_json_error(str(exc))
            return

        # Validation completed before any setting is changed, so a bad
        # request can never partially mutate output state.
        if "voice_enabled" in update:
            AUDIO_OUTPUT.set_voice_enabled(
                update["voice_enabled"]
            )

        if "volume" in update:
            AUDIO_OUTPUT.set_volume(
                update["volume"]
            )

        AUDIO_OUTPUT.clear_playback_state()

        state = AUDIO_OUTPUT.state()

        self._send_json(
            {
                "audio": {
                    "voice_enabled": (
                        state.voice_enabled
                    ),
                    "volume": state.volume,
                }
            }
        )

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/":
            self._serve_file(
                WEB_ROOT / "index.html"
            )
            return

        if path == "/settings":
            self._serve_file(
                WEB_ROOT / "settings.html"
            )
            return

        if path == "/styles.css":
            self._serve_file(
                WEB_ROOT / "styles.css",
                content_type="text/css",
            )
            return

        if path == "/app.js":
            self._serve_file(
                WEB_ROOT / "app.js",
                content_type=(
                    "application/javascript"
                ),
            )
            return

        if path == "/settings.js":
            self._serve_file(
                WEB_ROOT / "settings.js",
                content_type=(
                    "application/javascript"
                ),
            )
            return

        if path == "/api/memory/pending":
            self._serve_pending_memories()
            return

        if path == "/api/state":
            self._serve_state()
            return

        if path == "/api/settings":
            self._serve_settings()
            return

        if path == "/api/companions":
            self._serve_companions()
            return

        if path == "/api/audio/devices":
            self._serve_audio_devices()
            return

        if path == "/api/transcript":
            self._serve_transcript(parsed)
            return

        if path == "/api/avatar":
            self._serve_avatar()
            return

        if path == "/api/gallery":
            self._serve_gallery()
            return

        if path == "/api/gallery/image":
            self._serve_gallery_image(parsed)
            return

        if path == "/api/speech":
            self._serve_speech(parsed)
            return

        self.send_error(404)

    def do_POST(self):
        parsed = urlparse(self.path)

        if parsed.path == "/api/speech/regenerate":
            self._handle_speech_regenerate()
            return

        if (
            parsed.path
            == "/api/memory/pending/approve"
        ):
            self._handle_pending_memory_action(
                "approve"
            )
            return

        if (
            parsed.path
            == "/api/memory/pending/reject"
        ):
            self._handle_pending_memory_action(
                "reject"
            )
            return

        if parsed.path == "/api/transcribe":
            self._handle_transcribe()
            return

        if parsed.path == "/api/message":
            self._handle_message()
            return

        if parsed.path == "/api/audio":
            self._handle_audio()
            return

        if parsed.path == "/api/settings":
            self._handle_settings()
            return

        if parsed.path == "/api/gallery/generate":
            self._handle_gallery_generate()
            return

        if parsed.path == "/api/gallery/delete":
            self._handle_gallery_delete()
            return

        self.send_error(404)


class CompanionHTTPServer(
    ThreadingHTTPServer
):
    daemon_threads = True


def create_server(
    *,
    host="127.0.0.1",
    port=8765,
):
    # Crash-safe filesystem ownership (milestone 1 pattern): speech
    # stores commit bytes before records, so leftovers here can only
    # be crash debris. Idempotent and failure-tolerant.
    try:
        if ACTIVE_COMPANION is not None:
            SpeechArtifactStore(
                ACTIVE_COMPANION.id
            ).reconcile_orphans()
    except Exception as exc:
        print(f"Speech orphan reconcile skipped: {exc}")

    server = CompanionHTTPServer(
        (host, port),
        CompanionRequestHandler,
    )

    return server
