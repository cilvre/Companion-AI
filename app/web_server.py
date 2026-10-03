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
from app.audio_devices import (
    discover_audio_output_devices,
)
from app.companion import discover_companions
from app.config import ACTIVE_COMPANION
from app.output import AUDIO_OUTPUT
from app.model_catalog import (
    ModelCatalog,
    ModelCatalogUnavailable,
)

from app.speech_provider_catalog import (
    SpeechProviderCatalog,
    SpeechProviderCatalogUnavailable,
)
from app.paths import PROJECT_ROOT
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


def _serialize_application_settings():
    return asdict(
        APPLICATION_SETTINGS.state()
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


def _speak_background_worker(text):
    try:
        AUDIO_OUTPUT.speak(text)
    except Exception as exc:
        print(
            f"\nTTS ERROR: {exc}\n"
        )


def _start_speech_background(text):
    thread = Thread(
        target=_speak_background_worker,
        args=(text,),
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
    ):
        self._send_json(
            {
                "error": message,
            },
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

    def _serve_models(self):
        catalog = getattr(
            self.server,
            "model_catalog",
            None,
        )

        if catalog is None:
            self._send_json_error(
                "Model discovery is not configured",
                status=503,
            )
            return

        try:
            models = catalog.list_models()
        except ModelCatalogUnavailable as exc:
            self._send_json_error(
                str(exc),
                status=503,
            )
            return

        self._send_json(
            {
                "models": [
                    asdict(model)
                    for model in models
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

        entries = ACTIVE_SESSION.entries_after(
            after
        )

        self._send_json(
            {
                "entries": [
                    _serialize_transcript_entry(
                        entry
                    )
                    for entry in entries
                ]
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
                turn.response_text
            )

        try:
            self._send_json(
                {
                    "turn": asdict(turn),
                }
            )
        finally:
            # Keep "thinking" true until the textual response has
            # actually been sent back to the browser. TTS continues
            # independently in its background thread.
            RUNTIME_STATE.end_turn()

    def _serve_speech_providers(
        self,
    ):
        catalog = (
            self.server
            .speech_provider_catalog
        )

        if catalog is None:
            self._send_json_error(
                "Speech provider catalog "
                "is unavailable",
                status=503,
            )
            return

        try:
            providers = tuple(
                catalog.list_providers()
            )
        except (
            SpeechProviderCatalogUnavailable
        ) as exc:
            self._send_json_error(
                str(exc),
                status=503,
            )
            return

        self._send_json(
            {
                "providers": [
                    asdict(provider)
                    for provider
                    in providers
                ],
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
                "settings": asdict(state),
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

        if path == "/api/models":
            self._serve_models()
            return

        if path == "/api/speech/providers":
            self._serve_speech_providers()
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

        self.send_error(404)

    def do_POST(self):
        parsed = urlparse(self.path)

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

        self.send_error(404)


class CompanionHTTPServer(
    ThreadingHTTPServer
):
    daemon_threads = True


def create_server(
    *,
    host="127.0.0.1",
    port=8765,
    model_catalog=None,
    speech_provider_catalog=None,
):
    if (
        model_catalog is not None
        and not isinstance(
            model_catalog,
            ModelCatalog,
        )
    ):
        raise TypeError(
            "model_catalog must implement "
            "ModelCatalog or be None"
        )

    if (
        speech_provider_catalog is not None
        and not isinstance(
            speech_provider_catalog,
            SpeechProviderCatalog,
        )
    ):
        raise TypeError(
            "speech_provider_catalog must "
            "implement SpeechProviderCatalog "
            "or be None"
        )

    server = CompanionHTTPServer(
        (host, port),
        CompanionRequestHandler,
    )

    server.model_catalog = (
        model_catalog
    )

    server.speech_provider_catalog = (
        speech_provider_catalog
    )

    return server
