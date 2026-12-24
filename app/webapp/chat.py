"""FastAPI port of the chat server (milestone 7, increment 1).

Byte-exact reproduction of the stdlib chat server's frozen JSON contract
(docs/INCREMENT7-PLAN.md). Handlers read app.web_server module attributes
at request time - never import-time bindings - so the same singletons and
the same test doubles the contract harness monkeypatches back both
servers.

The golden replay suites are the proof: tests/test_contract_replay.py
(stdlib) and tests/test_contract_replay_fastapi.py (this port) assert
the same fixtures.
"""

import asyncio
import json
from datetime import datetime
import mimetypes
import os
import tempfile
from pathlib import Path
from urllib.parse import parse_qs

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response, StreamingResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.capability_probe import CAPABILITY
from app.vision_probe import VISION_PROBE
from app.conversation import image_context_note
from app.message_images import (
    MessageImageError,
    MessageImageStore,
    decode_upload,
)
from app.webapp.shared_routes import mount_capability_route
from app.speech_health import SPEECH_HEALTH

import app.web_server as web_server
from app import portrait
from app.emotion import EMOTION_LABELS
from app.companion import (
    effective_image_identity,
    write_image_identity_overlay,
)
from app import events as event_hub
from app.webapp.auth import install_token_auth

def _json_response(payload, *, status=200):
    # stdlib json.dumps defaults (ensure_ascii=True, ", " / ": "
    # separators) match the frozen contract byte-for-byte; FastAPI's
    # JSONResponse would serialize differently.
    content = json.dumps(payload).encode("utf-8")
    return Response(
        content=content,
        status_code=status,
        media_type="application/json; charset=utf-8",
        headers={"Cache-Control": "no-store"},
    )


def _json_error(message, *, status=400, error_code=None):
    payload = {"error": message}
    if error_code:
        payload["error_code"] = error_code
    return _json_response(payload, status=status)


def _bytes_response(content, *, content_type, status=200):
    return Response(
        content=content,
        status_code=status,
        media_type=content_type,
        headers={"Cache-Control": "no-store"},
    )


def _not_found():
    # App JSON error taxonomy; the byte-exact stdlib send_error HTML was
    # dropped after the stdlib server deletion (no longer a contract).
    return _json_response({"error": "Not Found"}, status=404)


async def _read_json(request):
    """Mirror the stdlib _read_json contract (raises ValueError)."""
    raw_length = request.headers.get("Content-Length", "0")
    try:
        length = int(raw_length)
    except ValueError as exc:
        raise ValueError("Invalid Content-Length") from exc
    if length <= 0:
        raise ValueError("Request body is required")
    if length > web_server.MAX_REQUEST_BYTES:
        raise ValueError("Request body is too large")
    raw = await request.body()
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("Invalid JSON body") from exc


def _serve_file(path, *, content_type=None):
    path = Path(path)
    if not path.is_file():
        return _not_found()
    content = path.read_bytes()
    if content_type is None:
        content_type = (
            mimetypes.guess_type(path.name)[0]
            or "application/octet-stream"
        )
    if content_type.startswith("text/") or content_type in {
        "application/javascript",
        "application/json",
    }:
        content_type += "; charset=utf-8"
    return _bytes_response(content, content_type=content_type)


def _enrich_entries_with_images(entries):
    """Mirror the stdlib transcript media enrichment (images + speech)."""
    message_ids = [
        entry["message_id"]
        for entry in entries
        if entry.get("message_id")
    ]

    images_by_message = {}
    if message_ids:
        lookup = getattr(
            web_server.ACTIVE_SESSION, "message_images_map", None
        )
        if callable(lookup):
            try:
                images_by_message = lookup(message_ids)
            except Exception:
                images_by_message = {}

    speech_by_message = {}
    if message_ids:
        lookup = getattr(
            web_server.ACTIVE_SESSION, "message_speech_map", None
        )
        if callable(lookup):
            try:
                speech_by_message = lookup(message_ids)
            except Exception:
                speech_by_message = {}

    for entry in entries:
        entry["images"] = list(
            images_by_message.get(entry.get("message_id"), ())
        )
        entry["speech"] = speech_by_message.get(entry.get("message_id"))


def _handle_speech_regenerate(payload):
    """Port of the stdlib regenerate handler; returns a Response."""
    if not isinstance(payload, dict):
        return _json_error("JSON body must be an object")

    message_id = str(payload.get("message_id") or "").strip()
    if not message_id:
        return _json_error("message_id is required")

    text = web_server.ACTIVE_SESSION.companion_message_text(message_id)
    if text is None:
        return _json_error("No companion message with that id", status=404)

    from app.presentation_state import build_presentation_state
    from app.speech_output import _retain_speech
    from app.application_settings import APPLICATION_SETTINGS as _AS
    from app.speech_provider import (
        SpeechSynthesisRequest,
        resolve_runtime_speech_provider,
    )
    from app.speech_text import prepare_text_for_speech

    state = build_presentation_state(None)
    settings = _AS.state()
    spoken_text = prepare_text_for_speech(text)

    if not spoken_text:
        return _json_error("That message has no spoken content", status=400)

    try:
        provider = resolve_runtime_speech_provider(
            web_server.ACTIVE_COMPANION.voice_provider,
            settings.speech_provider,
            fast_speech=settings.fast_speech,
        )
        request = SpeechSynthesisRequest(
            text=spoken_text,
            companion_id=web_server.ACTIVE_COMPANION.id,
            voice_id=web_server.ACTIVE_COMPANION.voice_name,
            emotion=state.emotion,
            speech_seed=state.speech_seed,
        )
        if hasattr(provider, "synthesize_streaming"):
            host_output = provider.synthesize_streaming(
                request, lambda path: False
            )
        else:
            host_output = provider.synthesize(request)
    except Exception as exc:
        SPEECH_HEALTH.record_failure()
        print(f"\nREGENERATE ERROR: {exc}\n")
        return _json_error("Speech could not be regenerated.", status=502)

    if host_output:
        SPEECH_HEALTH.record_success()

    if not host_output:
        return _json_error("Speech could not be regenerated.", status=502)

    artifact_id = _retain_speech(
        [],
        host_output,
        emotion=state.emotion,
        speech_seed=state.speech_seed,
        generation_seconds=None,
    )

    if not artifact_id:
        return _json_error("Speech could not be retained.", status=500)

    web_server.ACTIVE_SESSION.attach_speech_to_message(
        message_id, artifact_id
    )

    try:
        web_server.SpeechArtifactStore(
            web_server.ACTIVE_COMPANION.id
        ).enforce_cap(settings.retained_speech_cap)
    except Exception as exc:
        print(f"Speech cap enforcement failed: {exc}")

    return _json_response(
        {"speech": {"artifact_id": artifact_id, "message_id": message_id}}
    )


def create_chat_app(lan_enabled_provider=None):
    """Build the FastAPI chat app reproducing the stdlib contract.

    ``lan_enabled_provider`` is wired ONLY by the production entry point
    (run_web.py). Tests that build the app directly leave the module
    default in place (gate inactive), so a developer's live
    lan_access_enabled setting can never 401 an in-process test.
    """
    app = FastAPI()

    if lan_enabled_provider is not None:
        from app import network_access

        network_access.set_lan_enabled_provider(lan_enabled_provider)

    install_token_auth(app)

    @app.exception_handler(StarletteHTTPException)
    async def _http_exception_handler(request, exc):
        # Unknown paths answer with the app JSON taxonomy (the old
        # stdlib HTML body was retired with the stdlib servers).
        if exc.status_code == 404:
            return _not_found()
        return _json_error(str(exc.detail), status=exc.status_code)

    # ---- static ----
    @app.get("/")
    async def _root():
        return _serve_file(web_server.WEB_ROOT / "index.html")

    @app.get("/settings")
    async def _settings_page():
        return _serve_file(web_server.WEB_ROOT / "settings.html")

    @app.get("/styles.css")
    async def _styles():
        return _serve_file(
            web_server.WEB_ROOT / "styles.css", content_type="text/css"
        )

    @app.get("/app.js")
    async def _app_js():
        return _serve_file(
            web_server.WEB_ROOT / "app.js",
            content_type="application/javascript",
        )

    @app.get("/voice-mode.js")
    async def _voice_mode_js():
        return _serve_file(
            web_server.WEB_ROOT / "voice-mode.js",
            content_type="application/javascript",
        )

    @app.get("/settings-tabs.js")
    async def _settings_tabs_js():
        return _serve_file(
            web_server.WEB_ROOT / "settings-tabs.js",
            content_type="application/javascript",
        )

    @app.get("/settings.js")
    async def _settings_js():
        return _serve_file(
            web_server.WEB_ROOT / "settings.js",
            content_type="application/javascript",
        )

    @app.get("/gallery")
    async def _gallery_page():
        return _serve_file(web_server.WEB_ROOT / "gallery.html")

    @app.get("/gallery.js")
    async def _gallery_js():
        return _serve_file(
            web_server.WEB_ROOT / "gallery.js",
            content_type="application/javascript",
        )

    # ---- JSON GET ----
    @app.get("/api/memory/pending")
    async def _memory_pending():
        records = web_server.get_pending_memory_review_records()
        return _json_response({"pending": records, "count": len(records)})

    @app.get("/api/memory/user")
    async def _memory_user_list():
        memories = web_server.list_user_memories()
        return _json_response(
            {"memories": memories, "count": len(memories)}
        )

    @app.get("/api/state")
    async def _state():
        # Milestone 13: first poll kicks off the one-shot capability
        # probe in the background; it never blocks this endpoint.
        CAPABILITY.set_settings_provider(
            lambda: web_server.APPLICATION_SETTINGS.state()
        )
        CAPABILITY.ensure_started()
        # M14 F2: seed the per-model vision setting once, in the
        # background; the stored boolean is the source of truth.
        VISION_PROBE.set_settings_provider(
            lambda: web_server.APPLICATION_SETTINGS.state()
        )
        VISION_PROBE.ensure_started()
        audio_state = web_server.AUDIO_OUTPUT.state()
        avatar = web_server.ACTIVE_COMPANION.avatar_for()
        avatar_available = bool(avatar is not None and avatar.is_file())
        return _json_response(
            {
                "online": True,
                "status": web_server.RUNTIME_STATE.status(),
                # Punch #35: photo renders outlive the turn, so the
                # state poll carries their progress.
                "photos": web_server.RUNTIME_STATE.photo_status(),
                # Milestone-13 punch: speech synthesis outlives the
                # turn the same way on slow/cold models; the browser
                # shows a pending hint instead of an instant retry.
                "speech": web_server.RUNTIME_STATE.speech_status(),
                "companion": {
                    "id": web_server.ACTIVE_COMPANION.id,
                    "display_name": (
                        web_server.ACTIVE_COMPANION.display_name
                    ),
                    "avatar_url": (
                        "/api/avatar" if avatar_available else None
                    ),
                    # T6: the avatar follows the companion's mood.
                    "emotion": web_server.RUNTIME_STATE.emotion(),
                },
                "audio": {
                    "voice_enabled": audio_state.voice_enabled,
                    "volume": audio_state.volume,
                },
                "settings": web_server._serialize_application_settings(),
                # Milestone 12: a wedged voice service surfaces here
                # instead of degrading silently.
                "speech_advisory": SPEECH_HEALTH.advisory,
                # Milestone 13: hardware/endpoint probe result, once
                # available (None until the background probe lands).
                "capability_advisory": CAPABILITY.advisory,
                # M14 F2: attach button renders only when the ACTIVE
                # model's stored setting is true (never on probe
                # verdict alone).
                "vision_attach_enabled": bool(
                    web_server.APPLICATION_SETTINGS.state().chat_model
                    and web_server.APPLICATION_SETTINGS.state().chat_model.accepts_images
                ),
                "vision_probe": VISION_PROBE.result,
            }
        )

    def _capability_probe():
        CAPABILITY.set_settings_provider(
            lambda: web_server.APPLICATION_SETTINGS.state()
        )
        return CAPABILITY.refresh()

    mount_capability_route(app, _capability_probe)

    @app.post("/api/vision-probe")
    async def _vision_probe():
        """Synchronous vision re-probe of the active chat model.

        Returns the verdict only; storing it as the model's
        accepts_images setting is the user's explicit choice via
        POST /api/settings (approved design: probe seeds, user
        confirms).
        """
        result = await run_in_threadpool(VISION_PROBE.refresh)
        return _json_response(result or {})

    @app.get("/api/settings")
    async def _settings():
        return _json_response(
            {"settings": web_server._serialize_application_settings()}
        )

    @app.get("/api/companions")
    async def _companions():
        try:
            companions = web_server.discover_companions()
        except (OSError, ValueError) as exc:
            return _json_error(
                f"Companion discovery failed: {exc}", status=503
            )
        return _json_response(
            {
                "companions": [
                    {"id": c.id, "display_name": c.display_name}
                    for c in companions
                ]
            }
        )

    @app.get("/api/events")
    async def _events(request: Request):
        # Milestone 7 increment 2: server-sent events replace the 1 s
        # transcript poll. Events are signals only; the client re-reads
        # /api/transcript as the source of truth, so a dropped event
        # costs latency, never content.
        event_hub.register_loop(asyncio.get_running_loop())

        async def stream():
            queue = event_hub.subscribe()
            try:
                yield "event: hello\ndata: connected\n\n"
                while True:
                    if await request.is_disconnected():
                        break
                    try:
                        name, data = await asyncio.wait_for(
                            queue.get(), timeout=15
                        )
                    except asyncio.TimeoutError:
                        yield ": keep-alive\n\n"
                        continue
                    # Payload-carrying events (speech_chunk) ship their
                    # data inline; signal-only events keep the tick.
                    payload = data if data is not None else "tick"
                    yield f"event: {name}\ndata: {payload}\n\n"
            finally:
                event_hub.unsubscribe(queue)

        return StreamingResponse(
            stream(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-store",
                "X-Accel-Buffering": "no",
            },
        )

    @app.get("/api/transcript")
    async def _transcript(request: Request):
        query = parse_qs(str(request.url.query))

        raw_before = query.get("before_message", [None])[0]
        if raw_before is not None:
            raw_limit = query.get("limit", ["100"])[0]
            try:
                limit = int(raw_limit)
            except ValueError:
                return _json_error("limit must be an integer")
            try:
                entries, has_more = (
                    web_server.ACTIVE_SESSION.older_messages(
                        raw_before, limit=limit
                    )
                )
            except (web_server.RuntimeConversationError, ValueError) as exc:
                return _json_error(str(exc), status=400)
            payload = list(entries)
            _enrich_entries_with_images(payload)
            return _json_response({"entries": payload, "has_more": has_more})

        raw_after_message = query.get("after_message", [None])[0]
        if raw_after_message is not None:
            raw_limit = query.get("limit", ["100"])[0]
            try:
                limit = int(raw_limit)
            except ValueError:
                return _json_error("limit must be an integer")
            try:
                entries, has_more = (
                    web_server.ACTIVE_SESSION.newer_messages(
                        raw_after_message, limit=limit
                    )
                )
            except (web_server.RuntimeConversationError, ValueError) as exc:
                return _json_error(str(exc), status=400)
            payload = list(entries)
            _enrich_entries_with_images(payload)
            return _json_response({"entries": payload, "has_more": has_more})

        raw_after = query.get("after", ["0"])[0]
        try:
            after = int(raw_after)
        except ValueError:
            return _json_error("after must be an integer")
        if after < 0:
            return _json_error("after must not be negative")

        raw_since = query.get("since", [None])[0]
        if raw_since is not None:
            try:
                since = int(raw_since)
            except ValueError:
                return _json_error("since must be an integer")
            if since < 0:
                return _json_error("since must not be negative")
            entries = web_server.ACTIVE_SESSION.entries_at_or_after(since)
        else:
            entries = web_server.ACTIVE_SESSION.entries_after(after)

        payload = [
            web_server._serialize_transcript_entry(entry)
            for entry in entries
        ]
        _enrich_entries_with_images(payload)
        return _json_response(
            {
                "entries": payload,
                "older_available": web_server.ACTIVE_SESSION.older_available,
            }
        )

    @app.get("/api/transcript/jump")
    async def _transcript_jump(request: Request):
        """Load a transcript window around one calendar date.

        The date is interpreted as midnight in the server's local
        time - the same local time the browser's date picker shows -
        and the window is anchored at the oldest message at or after
        that instant, reaching backwards when the tail runs short.
        """

        query = parse_qs(str(request.url.query))

        raw_date = query.get("date", [None])[0]
        if raw_date is None:
            return _json_error("date is required")

        try:
            local_zone = datetime.now().astimezone().tzinfo
            target = datetime.strptime(
                raw_date, "%Y-%m-%d"
            ).replace(tzinfo=local_zone)
        except ValueError:
            return _json_error(
                "date must be formatted YYYY-MM-DD", status=400
            )

        raw_limit = query.get("limit", ["100"])[0]
        try:
            limit = int(raw_limit)
        except ValueError:
            return _json_error("limit must be an integer")

        try:
            entries, has_older, has_newer = (
                web_server.ACTIVE_SESSION.jump_to_time(
                    target, limit=limit
                )
            )
        except (web_server.RuntimeConversationError, ValueError) as exc:
            return _json_error(str(exc), status=400)

        payload = list(entries)
        _enrich_entries_with_images(payload)
        return _json_response(
            {
                "entries": payload,
                "has_older": has_older,
                "has_newer": has_newer,
            }
        )

    @app.get("/api/transcript/search")
    async def _transcript_search(request: Request):
        """Search the durable transcript for a text query.

        Returns matching messages newest-first with a short snippet
        centered on the match, so the chat's history search can list
        hits and deep-link to a window around any of them.
        """

        query = parse_qs(str(request.url.query))

        raw_query = query.get("q", [""])[0]
        if not raw_query.strip():
            return _json_error("q is required")

        raw_limit = query.get("limit", ["50"])[0]
        try:
            limit = int(raw_limit)
        except ValueError:
            return _json_error("limit must be an integer")

        try:
            results = web_server.ACTIVE_SESSION.search_messages(
                raw_query,
                limit=limit,
            )
        except (web_server.RuntimeConversationError, ValueError) as exc:
            return _json_error(str(exc), status=400)

        return _json_response({"results": list(results)})

    @app.get("/api/transcript/jump-message")
    async def _transcript_jump_message(request: Request):
        """Load a transcript window centered on one message id.

        The deep-link target for history search results: the hit sits
        at the window center so users land inside the surrounding
        conversation.
        """

        query = parse_qs(str(request.url.query))

        message_id = query.get("message_id", [None])[0]
        if message_id is None:
            return _json_error("message_id is required")

        raw_limit = query.get("limit", ["100"])[0]
        try:
            limit = int(raw_limit)
        except ValueError:
            return _json_error("limit must be an integer")

        try:
            entries, has_older, has_newer = (
                web_server.ACTIVE_SESSION.jump_to_message(
                    message_id, limit=limit
                )
            )
        except (web_server.RuntimeConversationError, ValueError) as exc:
            return _json_error(str(exc), status=400)

        payload = list(entries)
        _enrich_entries_with_images(payload)
        return _json_response(
            {
                "entries": payload,
                "has_older": has_older,
                "has_newer": has_newer,
                "anchor_message_id": message_id,
            }
        )

    @app.get("/api/transcript/dates")
    async def _transcript_dates():
        """List the local calendar days that hold conversation history.

        The chat's date-jump calendar uses this facet to highlight the
        days that actually have messages and to clamp its month
        navigation between the oldest and newest day, so users never
        page through empty months.
        """

        try:
            dates = web_server.ACTIVE_SESSION.available_dates()
        except web_server.RuntimeConversationError as exc:
            return _json_error(str(exc), status=400)

        return _json_response({"dates": list(dates)})

    @app.get("/api/avatar")
    async def _avatar(request: Request):
        # T6: ?e=<emotion> serves the companion's variant photo for
        # that mood when one exists; the canonical portrait otherwise.
        query = parse_qs(str(request.url.query))
        emotion = query.get("e", [None])[0]

        if emotion is not None:
            variant = portrait.find_emotion_variant(
                web_server.ACTIVE_COMPANION.data_dir,
                emotion,
            )
            if variant is not None and variant.is_file():
                return _serve_file(variant)

        avatar = web_server.ACTIVE_COMPANION.avatar_for()
        if avatar is None or not avatar.is_file():
            return _not_found()
        return _serve_file(avatar)

    @app.get("/api/image-identity")
    async def _image_identity_status():
        # Per-companion photo identity (punch #39) plus the LoRAs the
        # image server can actually load, so the settings card can
        # offer them as choices.
        identity = effective_image_identity(
            web_server.ACTIVE_COMPANION
        )

        loras = None
        service = web_server._photo_service(identity)
        if service is not None:
            loras = service.list_loras()

        return _json_response(
            {
                "configured": identity is not None,
                "lora": identity.lora if identity else None,
                "trigger": identity.trigger if identity else None,
                "strength": (
                    identity.strength if identity else None
                ),
                "hair": identity.hair if identity else None,
                "wardrobe": identity.wardrobe if identity else None,
                "available_loras": loras,
            }
        )

    @app.post("/api/image-identity")
    async def _image_identity_save(request: Request):
        try:
            payload = await _read_json(request)
        except ValueError as exc:
            return _json_error(str(exc), status=400)

        if not isinstance(payload, dict):
            return _json_error("Invalid payload")

        if payload.get("clear"):
            write_image_identity_overlay(
                web_server.ACTIVE_COMPANION.data_dir, None
            )
            return _json_response({"ok": True, "configured": False})

        lora = payload.get("lora")
        trigger = payload.get("trigger")

        if not isinstance(lora, str) or not lora.strip():
            return _json_error("lora is required")
        if not isinstance(trigger, str) or not trigger.strip():
            return _json_error("trigger is required")

        values = {
            "lora": lora.strip(),
            "trigger": trigger.strip().lower(),
        }

        strength = payload.get("strength")
        if strength is not None and strength != "":
            try:
                strength = float(strength)
            except (TypeError, ValueError):
                return _json_error("strength must be a number")
            if not 0.0 <= strength <= 2.0:
                return _json_error(
                    "strength must be between 0 and 2"
                )
            values["strength"] = strength

        for slot in ("hair", "wardrobe"):
            value = payload.get(slot)
            if isinstance(value, str) and value.strip():
                values[slot] = value.strip()

        write_image_identity_overlay(
            web_server.ACTIVE_COMPANION.data_dir, values
        )

        return _json_response({"ok": True, "configured": True})

    @app.get("/api/portrait")
    async def _portrait_status():
        existing = portrait.find_portrait(
            web_server.ACTIVE_COMPANION.data_dir
        )
        return _json_response(
            {
                "has_portrait": existing is not None,
                "avatar_url": "/api/avatar",
                # T6: which moods already have a variant photo.
                "emotions": portrait.list_emotion_variants(
                    web_server.ACTIVE_COMPANION.data_dir
                ),
                "emotion_labels": list(EMOTION_LABELS),
            }
        )

    @app.post("/api/portrait")
    async def _portrait_upload(request: Request):
        # Starter portrait upload: raw image bytes, validated by magic
        # bytes only. Stored in the companion's data directory, where it
        # overrides the definition's default avatar.
        length = request.headers.get("content-length")
        try:
            length = int(length) if length is not None else -1
        except ValueError:
            return _json_error("Invalid Content-Length")
        if length <= 0:
            return _json_error("Portrait image body is required")
        if length > portrait.MAX_PORTRAIT_BYTES:
            return _json_error("Portrait image is too large")

        content = await request.body()

        try:
            saved = portrait.save_portrait(
                web_server.ACTIVE_COMPANION.data_dir,
                content,
            )
        except portrait.PortraitError as exc:
            return _json_error(str(exc), status=400)

        return _json_response(
            {
                "ok": True,
                "format": saved.suffix.lstrip("."),
                "avatar_url": "/api/avatar",
            }
        )

    @app.post("/api/portrait/emotion")
    async def _portrait_emotion_upload(request: Request):
        # T6: an emotive variant of the portrait, keyed by the closed
        # emotion vocabulary. Same raw-body upload rules as the
        # portrait itself; the emotion arrives as a query parameter.
        query = parse_qs(str(request.url.query))
        emotion = query.get("emotion", [None])[0]

        if emotion not in EMOTION_LABELS:
            return _json_error("Unknown emotion label.")

        length = request.headers.get("content-length")
        try:
            length = int(length) if length is not None else -1
        except ValueError:
            return _json_error("Invalid Content-Length")
        if length <= 0:
            return _json_error("Portrait image body is required")
        if length > portrait.MAX_PORTRAIT_BYTES:
            return _json_error("Portrait image is too large")

        content = await request.body()

        try:
            saved = portrait.save_emotion_variant(
                web_server.ACTIVE_COMPANION.data_dir,
                emotion,
                content,
            )
        except portrait.PortraitError as exc:
            return _json_error(str(exc), status=400)

        return _json_response(
            {
                "ok": True,
                "emotion": emotion,
                "format": saved.suffix.lstrip("."),
            }
        )

    @app.post("/api/portrait/emotion/remove")
    async def _portrait_emotion_remove(request: Request):
        try:
            payload = await _read_json(request)
        except ValueError as exc:
            return _json_error(str(exc))

        emotion = payload.get("emotion")

        if emotion not in EMOTION_LABELS:
            return _json_error("Unknown emotion label.")

        removed = portrait.delete_emotion_variant(
            web_server.ACTIVE_COMPANION.data_dir,
            emotion,
        )
        return _json_response({"ok": True, "removed": removed})

    @app.post("/api/portrait/remove")
    async def _portrait_remove():
        removed = portrait.delete_portrait(
            web_server.ACTIVE_COMPANION.data_dir
        )
        return _json_response(
            {"ok": True, "removed": removed, "avatar_url": "/api/avatar"}
        )

    @app.get("/api/gallery")
    async def _gallery():
        gallery = web_server._active_gallery()
        try:
            images = gallery.list_images()
        except web_server.ImageArtifactError as exc:
            return _json_error(f"Gallery listing failed: {exc}", status=500)
        return _json_response(
            {
                "images": [
                    {
                        "artifact_id": image.artifact_id,
                        "filename": image.filename,
                        "format": image.format,
                        "width": image.width,
                        "height": image.height,
                        "byte_size": image.byte_size,
                        "created_at": image.created_at.isoformat(),
                        "prompt": image.provenance.prompt,
                        "url": (
                            "/api/gallery/image?artifact_id="
                            + image.artifact_id
                        ),
                    }
                    for image in images
                ]
            }
        )

    @app.get("/api/gallery/image")
    async def _gallery_image(request: Request):
        artifact_ids = parse_qs(str(request.url.query)).get(
            "artifact_id", []
        )
        artifact_id = artifact_ids[0].strip() if artifact_ids else ""
        if not artifact_id:
            return _json_error("artifact_id is required")

        gallery = web_server._active_gallery()
        try:
            record = gallery.get_image(artifact_id)
            if record is None:
                # Not a gallery photo: may be a user upload attached
                # to a message (M14 F2). Same route serves both.
                loaded = MessageImageStore(
                    web_server.ACTIVE_COMPANION.id
                ).load(artifact_id)
                if loaded is None:
                    return _json_error("Image not found", status=404)
                content, upload_record = loaded
                return _bytes_response(
                    content, content_type=upload_record["mime"]
                )
            content = gallery.read_image_bytes(artifact_id)
        except web_server.ImageArtifactError as exc:
            return _json_error(f"Image could not be read: {exc}", status=500)

        if content is None:
            return _json_error("Image not found", status=404)

        return _bytes_response(
            content,
            content_type=(
                "image/png" if record.format == "png" else "image/jpeg"
            ),
        )

    @app.get("/api/speech")
    async def _speech(request: Request):
        artifact_ids = parse_qs(str(request.url.query)).get(
            "artifact_id", []
        )
        artifact_id = artifact_ids[0].strip() if artifact_ids else ""
        if not artifact_id:
            return _json_error("artifact_id is required")

        try:
            store = web_server.SpeechArtifactStore(
                web_server.ACTIVE_COMPANION.id
            )
            content = store.read_bytes(artifact_id)
        except web_server.SpeechArtifactError as exc:
            return _json_error(
                f"Speech could not be read: {exc}", status=404
            )

        return _bytes_response(content, content_type="audio/wav")

    # ---- POST ----
    @app.post("/api/message")
    async def _message(request: Request):
        try:
            payload = await _read_json(request)
        except ValueError as exc:
            return _json_error(str(exc))

        if not isinstance(payload, dict):
            return _json_error("JSON body must be an object")

        text = payload.get("text")
        source = payload.get("source", "text")

        if source not in {"text", "voice"}:
            return _json_error("source must be text or voice")
        if not isinstance(text, str):
            return _json_error("text must be a string")

        text = text.strip()
        if not text:
            return _json_error("text must not be empty")

        # Optional user-attached image (M14 F2). Uploads are always
        # stored and shown on the user's own bubble - the user did send
        # it - but the image only reaches the model when the stored
        # chat_model.accepts_images is true. Anything else degrades to
        # text with a visible note; the deep guard in conversation.py
        # is the last line of defense.
        image = None
        image_artifact_id = None
        image_note = None
        image_sent = False
        if payload.get("image") is not None:
            try:
                image = decode_upload(payload["image"])
            except MessageImageError as exc:
                return _json_error(str(exc))
            selection = (
                web_server.APPLICATION_SETTINGS.state().chat_model
            )
            if selection is None or selection.accepts_images is not True:
                image_note = image_context_note(False)
                image_sent = False
            else:
                image_note = image_context_note(True)
                image_sent = True

        # New turn: invalidate speech from earlier turns (barge-in,
        # increment 1). The worker started below captures the new value.
        web_server.cancel_speech()
        web_server.RUNTIME_STATE.begin_turn()
        submit_kwargs = {}
        if image is not None and image_sent:
            submit_kwargs["image"] = image
        try:
            turn = web_server.ACTIVE_SESSION.submit(
                text, source=source, **submit_kwargs
            )
        except Exception as exc:
            web_server.RUNTIME_STATE.end_turn()
            print(f"\nWEB TURN ERROR: {exc}\n")
            return _json_error(
                "The companion could not complete that turn.", status=500
            )

        web_server.RUNTIME_STATE.set_emotion(
            getattr(turn, "emotion", None)
        )

        if image is not None:
            # The exchange is durable now, so the user message exists
            # and can carry the artifact link (transcript enrichment
            # picks it up on the next poll). Fails soft: a missing
            # attachment must not lose the turn's reply.
            try:
                image_artifact_id = MessageImageStore(
                    web_server.ACTIVE_COMPANION.id
                ).store(
                    data=image["data"],
                    mime=image["mime"],
                    name=image["name"],
                )
                attach = getattr(
                    web_server.ACTIVE_SESSION,
                    "attach_image_to_last_user_message",
                    None,
                )
                if callable(attach):
                    attach(image_artifact_id, caption=image["name"])
            except Exception:
                image_artifact_id = None

        if turn.response_text:
            # Bind the audio to this reply's message now: submit()
            # has already persisted the exchange, but by synthesis end
            # a newer turn may have landed and "newest companion
            # message" would then point at the wrong one.
            web_server._start_speech_background(
                turn.response_text,
                presentation=getattr(turn, "presentation", None),
                emotion=getattr(turn, "emotion", None),
                message_id=(
                    getattr(
                        web_server.ACTIVE_SESSION,
                        "last_companion_message_id",
                        lambda: None,
                    )()
                ),
            )

        presentation = getattr(turn, "presentation", None)
        photo_requests = (
            presentation.photo_requests
            if presentation is not None
            else getattr(turn, "photo_requests", ())
        )
        if photo_requests:
            web_server._start_photos_background(turn)

        try:
            turn_payload = web_server._turn_payload(turn)
            if image_note is not None:
                turn_payload["image_note"] = image_note
                turn_payload["image_sent"] = image_sent
            return _json_response({"turn": turn_payload})
        finally:
            # Keep "thinking" true until the response is actually sent;
            # TTS continues independently in its background thread.
            web_server.RUNTIME_STATE.end_turn()
            event_hub.publish("turn_complete")

    @app.post("/api/speech/cancel")
    async def _speech_cancel():
        # Browser-side barge-in companion: stops the server from linking
        # any in-flight synthesis to the transcript. Local playback is
        # stopped by the caller.
        generation = web_server.cancel_speech()
        return _json_response({"ok": True, "generation": generation})

    @app.post("/api/audio")
    async def _audio(request: Request):
        try:
            payload = await _read_json(request)
            update = web_server._audio_update_from_payload(payload)
        except ValueError as exc:
            return _json_error(str(exc))

        # Validation completed before any setting changed, so a bad
        # request can never partially mutate output state.
        if "voice_enabled" in update:
            web_server.AUDIO_OUTPUT.set_voice_enabled(
                update["voice_enabled"]
            )
        if "volume" in update:
            web_server.AUDIO_OUTPUT.set_volume(update["volume"])

        state = web_server.AUDIO_OUTPUT.state()
        return _json_response(
            {
                "audio": {
                    "voice_enabled": state.voice_enabled,
                    "volume": state.volume,
                }
            }
        )

    @app.post("/api/speech/regenerate")
    async def _speech_regenerate(request: Request):
        try:
            payload = await _read_json(request)
        except ValueError as exc:
            return _json_error(str(exc))
        return _handle_speech_regenerate(payload)

    @app.post("/api/gallery/delete")
    async def _gallery_delete(request: Request):
        try:
            payload = await _read_json(request)
        except ValueError as exc:
            return _json_error(str(exc))

        if not isinstance(payload, dict):
            return _json_error("JSON body must be an object")

        unknown = set(payload) - {"artifact_id"}
        if unknown:
            return _json_error(
                "Unknown gallery field: " + sorted(unknown)[0]
            )

        artifact_id = payload.get("artifact_id")
        if not isinstance(artifact_id, str) or not artifact_id.strip():
            return _json_error("artifact_id must be a non-empty string")

        gallery = web_server._active_gallery()
        try:
            deleted = gallery.delete_image(artifact_id)
        except web_server.ImageArtifactError as exc:
            return _json_error(
                f"Image could not be deleted: {exc}", status=500
            )

        if not deleted:
            return _json_error("Image not found", status=404)

        return _json_response({"ok": True, "artifact_id": artifact_id})

    @app.post("/api/transcribe")
    async def _transcribe(request: Request):
        ws = web_server

        content_type = (
            request.headers.get("Content-Type", "").split(";", 1)[0]
            .strip()
            .lower()
        )
        if content_type not in {"audio/wav", "audio/x-wav"}:
            return _json_error("Content-Type must be audio/wav")

        raw_length = request.headers.get("Content-Length", "0")
        try:
            length = int(raw_length)
        except ValueError:
            return _json_error("Invalid Content-Length")
        if length <= 0:
            return _json_error("Audio body is required")
        if length > ws.MAX_AUDIO_REQUEST_BYTES:
            return _json_error("Audio recording is too large")

        content = await request.body()
        if (
            len(content) < 12
            or content[:4] != b"RIFF"
            or content[8:12] != b"WAVE"
        ):
            return _json_error("Audio body is not a WAV file")

        import tempfile as _tempfile

        temporary_path = None
        try:
            with _tempfile.NamedTemporaryFile(
                suffix=".wav", delete=False
            ) as handle:
                handle.write(content)
                temporary_path = Path(handle.name)

            def _transcribe_guarded():
                # Whisper hallucinates words ("You", "Thanks for
                # watching") from near-silent clips, so the acoustic
                # guard runs first and a quiet clip answers the same
                # 422 as unrecognized speech.
                if not ws.has_speech_signal(temporary_path):
                    return None
                return ws.transcribe_audio(temporary_path).strip()

            text = await run_in_threadpool(_transcribe_guarded)
            if text is None:
                return _json_error(
                    "No speech was recognized.", status=422
                )
        except Exception as exc:
            print(f"\nWEB TRANSCRIPTION ERROR: {exc}\n")
            return _json_error(
                "The recording could not be transcribed.", status=500
            )
        finally:
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)

        if not text:
            return _json_error("No speech was recognized.", status=422)

        return _json_response({"text": text})

    async def _pending_memory_action(action, request):
        ws = web_server

        try:
            payload = await _read_json(request)
        except ValueError as exc:
            return _json_error(str(exc))

        if not isinstance(payload, dict):
            return _json_error("JSON body must be an object")

        allowed = {"source", "memory_id"}
        unknown = set(payload) - allowed
        if unknown:
            return _json_error(
                "Unknown memory review field: " + sorted(unknown)[0]
            )

        source = payload.get("source")
        memory_id = payload.get("memory_id")

        if source not in {"user", "companion", "shared"}:
            return _json_error("source must be user, companion, or shared")

        if (
            isinstance(memory_id, bool)
            or not isinstance(memory_id, int)
            or memory_id <= 0
        ):
            return _json_error("memory_id must be a positive integer")

        records = ws.get_pending_memory_review_records()
        matches = [
            record
            for record in records
            if record["source"] == source
            and record["memory_id"] == memory_id
        ]

        if len(matches) != 1:
            return _json_error("Pending memory not found", status=404)

        record = matches[0]

        if action == "approve":
            changed = ws.approve_memory(
                record["category"],
                record["key"],
                record["value"],
                source=source,
                memory_id=memory_id,
            )
        elif action == "reject":
            changed = ws.reject_memory(
                record["category"],
                record["key"],
                record["value"],
                source=source,
                memory_id=memory_id,
            )
        else:
            raise RuntimeError("Unknown memory review action")

        if not changed:
            return _json_error(
                "Pending memory changed before the review action "
                "completed",
                status=409,
            )

        remaining = ws.get_pending_memory_review_records()
        return _json_response(
            {
                "ok": True,
                "action": action,
                "memory": record,
                "pending_count": len(remaining),
            }
        )

    @app.post("/api/memory/pending/approve")
    async def _memory_approve(request: Request):
        return await _pending_memory_action("approve", request)

    @app.post("/api/memory/pending/reject")
    async def _memory_reject(request: Request):
        return await _pending_memory_action("reject", request)

    @app.post("/api/memory/user/delete")
    async def _memory_user_delete(request: Request):
        try:
            payload = await _read_json(request)
        except ValueError as exc:
            return _json_error(str(exc))

        if not isinstance(payload, dict):
            return _json_error("JSON body must be an object")

        allowed = {"memory_id"}
        unknown = set(payload) - allowed
        if unknown:
            return _json_error(
                "Unknown user memory field: " + sorted(unknown)[0]
            )

        memory_id = payload.get("memory_id")

        if (
            isinstance(memory_id, bool)
            or not isinstance(memory_id, int)
            or memory_id <= 0
        ):
            return _json_error("memory_id must be a positive integer")

        deleted = web_server.delete_user_memory_by_id(memory_id)

        if not deleted:
            return _json_error("User memory not found", status=404)

        remaining = web_server.list_user_memories()
        return _json_response(
            {"ok": True, "count": len(remaining)}
        )

    @app.get("/api/memory/all")
    async def _memory_all_list():
        memories = web_server.list_all_memories()
        return _json_response(
            {"memories": memories, "count": len(memories)}
        )

    @app.post("/api/memory/delete")
    async def _memory_delete(request: Request):
        try:
            payload = await _read_json(request)
        except ValueError as exc:
            return _json_error(str(exc))

        if not isinstance(payload, dict):
            return _json_error("JSON body must be an object")

        allowed = {"source", "memory_id"}
        unknown = set(payload) - allowed
        if unknown:
            return _json_error(
                "Unknown memory field: " + sorted(unknown)[0]
            )

        source = payload.get("source")
        memory_id = payload.get("memory_id")

        if source not in ("user", "companion", "shared"):
            return _json_error(
                "source must be user, companion, or shared"
            )

        if (
            isinstance(memory_id, bool)
            or not isinstance(memory_id, int)
            or memory_id <= 0
        ):
            return _json_error("memory_id must be a positive integer")

        deleted = web_server.delete_memory_by_id(source, memory_id)

        if not deleted:
            return _json_error("Memory not found", status=404)

        remaining = web_server.list_all_memories()
        return _json_response(
            {"ok": True, "count": len(remaining)}
        )

    @app.post("/api/gallery/generate")
    async def _gallery_generate(request: Request):
        try:
            payload = await _read_json(request)
        except ValueError as exc:
            return _json_error(str(exc))

        if not isinstance(payload, dict):
            return _json_error("JSON body must be an object")

        description = payload.get("description")
        if description is not None and not isinstance(description, str):
            return _json_error("description must be a string or null")

        result = web_server._generate_photo(description)

        if not result.get("ok"):
            return _json_error(
                result.get("detail", "photo generation failed"),
                error_code=result.get("error_code"),
                status=502,
            )

        return _json_response(
            {
                "photo": result["artifact"],
                "prompt": result["prompt"],
                "seed": result["seed"],
            }
        )

    @app.post("/api/exit")
    async def _post_exit():
        # Return to the companion chooser. The runtime launcher
        # exposes the uvicorn server through the factory's shared
        # holder dict; without it (tests, embedders) exit is
        # unavailable. The env marker tells run_web.py's loop to
        # re-exec into the chooser instead of treating the stop as a
        # plain shutdown (Ctrl+C never sets this marker).
        holder = getattr(create_chat_app, "_server_holder", None)
        server = (holder or {}).get("server")
        if server is None:
            return _json_error(
                "Exit is not available for this server",
                status=409,
            )
        os.environ["COMPANION_EXIT_TO_MENU"] = "1"
        server.should_exit = True
        return _json_response({"exiting": True})

    @app.get("/api/proactive")
    async def _proactive_get():
        from app import proactive as proactive_module

        settings = proactive_module.load_settings(
            web_server.ACTIVE_COMPANION.data_dir
        )
        return _json_response(
            proactive_module.settings_to_mapping(settings)
        )

    @app.post("/api/proactive")
    async def _proactive_update(request: Request):
        # The scheduler re-reads the JSON file every tick, so saving
        # here takes effect within a minute without any restart.
        from app import proactive as proactive_module

        try:
            payload = await _read_json(request)
        except ValueError as exc:
            return _json_error(str(exc))

        if not isinstance(payload, dict):
            return _json_error("JSON body must be an object")

        settings = proactive_module.settings_from_mapping(payload)
        proactive_module.save_settings(
            web_server.ACTIVE_COMPANION.data_dir, settings
        )
        return _json_response(
            proactive_module.settings_to_mapping(settings)
        )

    @app.post("/api/settings")
    async def _settings_update(request: Request):
        ws = web_server

        try:
            payload = await _read_json(request)
        except ValueError as exc:
            return _json_error(str(exc))

        if not isinstance(payload, dict):
            return _json_error("JSON body must be an object")

        blocked = ws.blocked_runtime_application_settings(payload)
        if blocked:
            return _json_error(
                "Preflight-only application settings cannot be changed "
                "while a companion is active: " + ", ".join(blocked),
                status=409,
            )

        if (
            "startup_companion_mode" in payload
            or "default_companion_id" in payload
        ):
            current = ws.APPLICATION_SETTINGS.state()
            startup_mode = payload.get(
                "startup_companion_mode", current.startup_companion_mode
            )
            default_companion_id = payload.get(
                "default_companion_id", current.default_companion_id
            )

            if (
                startup_mode == "default"
                and isinstance(default_companion_id, str)
                and default_companion_id.strip()
            ):
                try:
                    companions = ws.discover_companions()
                except (OSError, ValueError) as exc:
                    return _json_error(
                        f"Companion discovery failed: {exc}", status=503
                    )

                available_ids = {c.id for c in companions}
                if default_companion_id not in available_ids:
                    return _json_error(
                        "default_companion_id does not identify an "
                        "available companion"
                    )

        try:
            state = ws.APPLICATION_SETTINGS.update(**payload)
        except (TypeError, ValueError) as exc:
            return _json_error(str(exc))

        return _json_response(
            {
                "settings": ws.runtime_application_settings_payload(
                    state
                )
            }
        )


    return app
