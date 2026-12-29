"""FastAPI port of the chooser server (milestone 7, increment 2b).

Real FastAPI route handlers transcribed from the stdlib
CompanionChooserRequestHandler dispatch - no shim, no stdlib handler
reuse. The golden chooser replay suite and the differential test
(tests/test_chooser_differential.py) prove byte-equivalence with the
stdlib server.

Faithfulness notes:
- The chooser's _send_json_error requires an explicit status (no default,
  no error_code key); the three call sites in _handle_preflight_settings
  that omit it are a latent crash in the stdlib server and are preserved
  verbatim here (fixing them is a separate, deliberate change).
- _serve_file (preflight static) sends NO Cache-Control; _send_static
  sends no-store. The difference is reproduced.
- POST gpu-swap post-hooks run unconditionally after back/create/defer/
  no-voice (even when the handler errored), and only on success for
  drafts/delete.
"""

import json
import mimetypes
from dataclasses import asdict
from pathlib import Path
from urllib.parse import parse_qs

from fastapi import FastAPI, Request
from fastapi.responses import Response
from starlette.exceptions import HTTPException as StarletteHTTPException

import app.companion_chooser as chooser
from app import portrait
from app import setup_status
from app.capability_probe import build_report
from app.webapp.shared_routes import mount_capability_route
from app.webapp.auth import install_token_auth
from app.webapp.bundles import create_bundle_routes


def _not_found():
    # App JSON error taxonomy; the byte-exact stdlib send_error HTML was
    # dropped after the stdlib server deletion (no longer a contract).
    return _json_error("Not Found", status=404)


def _json_response(payload, *, status=200):
    content = json.dumps(payload).encode("utf-8")
    return Response(
        content=content,
        status_code=status,
        media_type="application/json; charset=utf-8",
        headers={"Cache-Control": "no-store"},
    )


def _json_error(message, *, status):
    # status REQUIRED - mirrors the chooser's stdlib primitive exactly,
    # including preserving its latent crash when a caller omits it.
    return _json_response({"error": message}, status=status)


def _bytes_response(content, *, content_type, status=200, no_store=True):
    headers = {"Cache-Control": "no-store"} if no_store else {}
    return Response(
        content=content,
        status_code=status,
        media_type=content_type,
        headers=headers,
    )


async def _read_json(request):
    """Chooser _read_json semantics: dict enforced, chooser messages."""
    raw_length = request.headers.get("content-length", "0")
    try:
        length = int(raw_length)
    except ValueError as exc:
        raise ValueError("Invalid Content-Length") from exc
    if length <= 0:
        raise ValueError("Request body is required")
    if length > chooser.MAX_REQUEST_BYTES:
        raise ValueError("Request body is too large")
    raw = await request.body()
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("Request body must be valid JSON") from exc
    if not isinstance(payload, dict):
        raise ValueError("JSON body must be an object")
    return payload


def _serve_file(path, *, content_type=None):
    """Preflight static serving: charset map, no-store.

    no-store is deliberate: heuristic caching of app JS meant a
    deployed fix silently never ran in a still-open browser tab
    (voice-call echo guard, 2026-11-23 live test).
    """
    path = Path(path)
    try:
        content = path.read_bytes()
    except FileNotFoundError:
        return _not_found()
    except OSError:
        return _json_error("Internal Server Error", status=500)
    if content_type is None:
        content_type = {
            ".html": "text/html; charset=utf-8",
            ".js": "application/javascript; charset=utf-8",
            ".css": "text/css; charset=utf-8",
        }.get(path.suffix.lower(), "application/octet-stream")
    return _bytes_response(content, content_type=content_type, no_store=True)


def _send_static(filename):
    """Chooser static serving: mimetypes (no charset), no-store."""
    path = chooser.WEB_ROOT / filename
    if not path.is_file():
        return _not_found()
    content_type = (
        mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    )
    return _bytes_response(path.read_bytes(), content_type=content_type)


# ---- preflight GET handlers ----

def _serve_preflight_settings(container):
    store = container.application_settings
    return _json_response(
        {
            "settings": (
                chooser.preflight_application_settings_payload(
                    store.state()
                )
            )
        }
    )


def _serve_preflight_models(container):
    factory = getattr(container, "model_catalog_factory", None)
    if factory is None:
        return _json_error("Model discovery is not configured", status=503)
    try:
        catalog = factory()
        models = tuple(catalog.list_models())
    except (
        chooser.ModelCatalogUnavailable,
        TypeError,
        ValueError,
        RuntimeError,
    ) as exc:
        return _json_error(str(exc), status=503)
    return _json_response({"models": [asdict(m) for m in models]})


def _serve_preflight_speech_providers(container):
    catalog = getattr(container, "speech_provider_catalog", None)
    if catalog is None:
        return _json_error(
            "Speech provider catalog is unavailable", status=503
        )
    try:
        providers = tuple(catalog.list_providers())
    except chooser.SpeechProviderCatalogUnavailable as exc:
        return _json_error(str(exc), status=503)
    return _json_response(
        {"providers": [asdict(p) for p in providers]}
    )


def _serve_preflight_speech_status(container):
    settings = container.application_settings.state()
    selection = getattr(settings, "speech_provider", None)
    if selection is None:
        return _json_response(
            {
                "speech": {
                    "status": "not_configured",
                    "provider_id": None,
                    "endpoint_url": None,
                    "configured_model": None,
                    "reported_model": None,
                    "configured_attention": None,
                    "reported_attention": None,
                    "resource_id": None,
                    "notes": [],
                }
            }
        )
    resolver_factory = getattr(
        container, "speech_workload_state_resolver", None
    )
    if resolver_factory is None:
        return _json_response(
            {
                "speech": {
                    "status": "status_unavailable",
                    "provider_id": selection.provider_id,
                    "endpoint_url": selection.endpoint_url,
                    "configured_model": None,
                    "reported_model": None,
                    "configured_attention": None,
                    "reported_attention": None,
                    "resource_id": None,
                    "notes": [
                        "Speech provider status discovery is unavailable."
                    ],
                }
            }
        )
    try:
        resolver = resolver_factory(selection.provider_id)
        inspector = getattr(resolver, "inspect_status")
        status = inspector(selection)
        payload = asdict(status)
    except (
        AttributeError,
        OSError,
        TypeError,
        ValueError,
        RuntimeError,
    ) as exc:
        message = str(exc).strip()
        if not message:
            message = "Speech provider status could not be checked."
        return _json_response(
            {
                "speech": {
                    "status": "status_unavailable",
                    "provider_id": selection.provider_id,
                    "endpoint_url": selection.endpoint_url,
                    "configured_model": None,
                    "reported_model": None,
                    "configured_attention": None,
                    "reported_attention": None,
                    "resource_id": None,
                    "notes": [message],
                }
            }
        )
    return _json_response({"speech": payload})


def _serve_preflight_hardware(container):
    factory = getattr(container, "hardware_snapshot_factory", None)
    if factory is None:
        return _json_error(
            "Local hardware telemetry is not configured", status=503
        )
    try:
        snapshot = factory()
    except (OSError, TypeError, ValueError, RuntimeError) as exc:
        return _json_error(str(exc), status=503)
    if not isinstance(snapshot, chooser.LocalHardwareSnapshot):
        return _json_error(
            "Local hardware telemetry returned an invalid snapshot",
            status=503,
        )
    system_memory = (
        asdict(snapshot.system_memory)
        if snapshot.system_memory is not None
        else None
    )
    return _json_response(
        {
            "hardware": {
                "system_memory": system_memory,
                "detected_accelerators": [
                    asdict(r) for r in snapshot.detected_accelerators
                ],
                "accelerators": [
                    {
                        "backend": chooser.accelerator_backend(r),
                        **asdict(r),
                    }
                    for r in snapshot.accelerators
                ],
            }
        }
    )


def _serve_preflight_recommendations(container):
    factory = getattr(container, "hardware_snapshot_factory", None)
    try:
        hardware = (
            factory()
            if factory is not None
            else chooser.LocalHardwareSnapshot()
        )
        if not isinstance(hardware, chooser.LocalHardwareSnapshot):
            raise TypeError(
                "Local hardware telemetry returned an invalid snapshot"
            )
        settings = container.application_settings.state()
        catalog = getattr(container, "speech_provider_catalog", None)
        providers = (
            tuple(catalog.list_providers())
            if catalog is not None
            else ()
        )
        speech_workload_state = None
        speech_provider = getattr(settings, "speech_provider", None)
        if (
            speech_provider is not None
            and speech_provider.deployment == "local"
        ):
            speech_descriptor = next(
                (
                    p
                    for p in providers
                    if p.provider_id == speech_provider.provider_id
                ),
                None,
            )
            state_resolver = getattr(
                container, "speech_workload_state_resolver", None
            )
            if (
                speech_descriptor is not None
                and speech_descriptor.runtime_fitment is not None
                and state_resolver is not None
            ):
                try:
                    resolver = state_resolver(
                        speech_provider.provider_id
                    )
                    speech_workload_state = resolver.inspect(
                        speech_provider, speech_descriptor
                    )
                except (
                    AttributeError,
                    OSError,
                    TypeError,
                    ValueError,
                    RuntimeError,
                ):
                    speech_workload_state = None
        discovered_models = None
        model_workload_estimator = None
        model_provider = getattr(settings, "model_provider", None)
        has_model_workload = (
            getattr(settings, "creator_model", None) is not None
            or getattr(settings, "chat_model", None) is not None
        )
        if (
            model_provider is not None
            and model_provider.deployment == "local"
            and has_model_workload
        ):
            model_catalog_factory = getattr(
                container, "model_catalog_factory", None
            )
            estimator_resolver = getattr(
                container, "model_workload_estimator_resolver", None
            )
            if (
                model_catalog_factory is not None
                and estimator_resolver is not None
            ):
                try:
                    model_catalog = model_catalog_factory()
                    discovered_models = tuple(
                        model_catalog.list_models()
                    )
                    model_workload_estimator = estimator_resolver(
                        model_provider.provider_id
                    )
                except (
                    chooser.ModelCatalogUnavailable,
                    TypeError,
                    ValueError,
                    RuntimeError,
                ):
                    discovered_models = None
                    model_workload_estimator = None
        recommendations = (
            chooser.build_system_fitment_recommendations(
                settings,
                hardware,
                providers,
                discovered_models=discovered_models,
                model_workload_estimator=model_workload_estimator,
                speech_workload_state=speech_workload_state,
            )
        )
    except (
        OSError,
        chooser.SpeechProviderCatalogUnavailable,
        TypeError,
        ValueError,
        RuntimeError,
    ) as exc:
        return _json_error(str(exc), status=503)
    return _json_response(
        {
            "recommendations": [
                asdict(r) for r in recommendations
            ]
        }
    )


# ---- chooser GET handlers ----

def _serve_creator_state(container):
    state = container.chooser_state.creator_state().serialized_state()
    if state is None:
        return _json_error("Companion creator has not been started", status=409)
    return _json_response({"creator": state})


def _serve_creator_completion(container):
    completion = container.chooser_state.serialized_creator_completion()
    if completion is None:
        return _json_error("Creator completion is not available", status=409)
    return _json_response({"completion": completion})


def _serve_creator_drafts(container):
    try:
        drafts = container.chooser_state.serialized_creator_drafts()
    except (OSError, chooser.CreatorDraftStorageError):
        return _json_error("Could not load creator drafts", status=500)
    return _json_response({"drafts": drafts})


def _serve_creator_voice_candidates(container):
    try:
        candidates = (
            container.chooser_state.serialized_creator_voice_candidates()
        )
    except chooser.CreatorVoiceCandidateSourceUnavailable as exc:
        return _json_error(str(exc), status=503)
    except RuntimeError as exc:
        return _json_error(str(exc), status=409)
    except (TypeError, ValueError):
        return _json_error(
            "Creator voice candidate source returned invalid data",
            status=500,
        )
    return _json_response({"candidates": candidates})


def _send_avatar(container, companion_id):
    companion = container.chooser_state.companion(companion_id)
    if companion is None:
        return _json_error("Companion not found", status=404)
    avatar = companion.avatar_for()
    if avatar is None or not avatar.is_file():
        return _not_found()
    content_type = (
        mimetypes.guess_type(avatar.name)[0] or "application/octet-stream"
    )
    return _bytes_response(avatar.read_bytes(), content_type=content_type)


# ---- POST handlers ----

def _handle_preflight_settings(container, payload):
    if not isinstance(payload, dict):
        # Mirrors the stdlib's dict check (fixed to answer 400 instead
        # of crashing on the missing status kwarg).
        return _json_error("JSON body must be an object", status=400)
    blocked = chooser.blocked_preflight_application_settings(payload)
    if blocked:
        return _json_error(
            "Runtime-only application settings cannot be changed from "
            "System Setup: " + ", ".join(blocked),
            status=409,
        )
    try:
        state = container.application_settings.update(**payload)
    except (TypeError, ValueError) as exc:
        # The stdlib now answers 400 on this path (the latent
        # missing-status crash was fixed in both paths together).
        return _json_error(str(exc), status=400)
    # Mirror the stdlib: rebind the Creator Model target after a
    # successful save so the model step reflects saved settings without
    # a process restart. Response payload unchanged (frozen contract).
    container.chooser_state.rebind_model_target()

    return _json_response(
        {"settings": chooser.preflight_application_settings_payload(state)}
    )


def _handle_model_check(container):
    status = container.chooser_state.refresh_model_readiness()
    return _json_response({"model": status})


def _handle_creator_start(container):
    try:
        container.chooser_state.start_creator()
    except chooser.CompanionCreatorSynthesisUnavailable as exc:
        payload = {"error": str(exc)}
        if exc.readiness is not None:
            payload["readiness"] = chooser._serialize_synthesis_readiness(
                exc.readiness
            )
        payload["model"] = container.chooser_state.serialized_model_status()
        return _json_response(payload, status=503)
    except RuntimeError as exc:
        return _json_error(str(exc), status=409)
    return _json_response(
        {
            "creator": (
                container.chooser_state.creator_state().serialized_state()
            )
        }
    )


def _handle_creator_drafts_delete(container, payload):
    allowed = {"draft_id"}
    unknown = set(payload) - allowed
    if unknown:
        return _json_error(
            "Unknown creator draft deletion field: " + sorted(unknown)[0],
            status=400,
        )
    draft_id = payload.get("draft_id")
    if not isinstance(draft_id, str) or not draft_id.strip():
        return _json_error("draft_id is required", status=400)
    try:
        deleted_id = container.chooser_state.delete_creator_draft(draft_id)
    except FileNotFoundError:
        return _json_error("Creator draft not found", status=404)
    except (TypeError, ValueError) as exc:
        return _json_error(str(exc), status=400)
    except (
        OSError,
        chooser.CreatorDraftStorageError,
        chooser.CompanionCreatorPersistenceError,
    ):
        return _json_error("Could not delete creator draft", status=500)
    container.chooser_state.creator_gpu_swap_back_if_needed()
    return _json_response({"deleted": {"draft_id": deleted_id}})


def _handle_creator_resume(container, payload):
    allowed = {"draft_id"}
    unknown = set(payload) - allowed
    if unknown:
        return _json_error(
            "Unknown creator resume field: " + sorted(unknown)[0],
            status=400,
        )
    draft_id = payload.get("draft_id")
    if not isinstance(draft_id, str) or not draft_id.strip():
        return _json_error("draft_id is required", status=400)
    try:
        container.chooser_state.resume_creator(draft_id)
    except chooser.CompanionCreatorSynthesisUnavailable as exc:
        response_payload = {
            "error": str(exc),
            "model": container.chooser_state.serialized_model_status(),
        }
        if exc.readiness is not None:
            response_payload["readiness"] = (
                chooser._serialize_synthesis_readiness(exc.readiness)
            )
        return _json_response(response_payload, status=503)
    except FileNotFoundError:
        return _json_error("Creator draft not found", status=404)
    except (TypeError, ValueError) as exc:
        return _json_error(str(exc), status=400)
    except chooser.CompanionCreatorPersistenceError:
        return _json_error("Could not restore creator draft", status=500)
    except RuntimeError as exc:
        return _json_error(str(exc), status=409)
    return _json_response(
        {
            "creator": (
                container.chooser_state.creator_state().serialized_state()
            )
        }
    )


def _handle_creator_back(container):
    creator_state = container.chooser_state.creator_state()
    try:
        creator_state.go_back()
    except RuntimeError as exc:
        return _json_error(str(exc), status=409)
    return _json_response({"creator": creator_state.serialized_state()})


def _handle_creator_answer(container, payload):
    allowed = {"question_id", "answer"}
    unknown = set(payload) - allowed
    if unknown:
        return _json_error(
            "Unknown creator answer field: " + sorted(unknown)[0],
            status=400,
        )
    question_id = payload.get("question_id")
    if not isinstance(question_id, str) or not question_id.strip():
        return _json_error("question_id is required", status=400)
    if "answer" not in payload:
        return _json_error("answer is required", status=400)
    creator_state = container.chooser_state.creator_state()
    try:
        creator_state.answer_current(question_id, payload["answer"])
    except RuntimeError as exc:
        return _json_error(str(exc), status=409)
    except (TypeError, ValueError) as exc:
        return _json_error(str(exc), status=400)
    return _json_response({"creator": creator_state.serialized_state()})


def _handle_creator_skip(container, payload):
    allowed = {"question_id"}
    unknown = set(payload) - allowed
    if unknown:
        return _json_error(
            "Unknown creator skip field: " + sorted(unknown)[0],
            status=400,
        )
    question_id = payload.get("question_id")
    if not isinstance(question_id, str) or not question_id.strip():
        return _json_error("question_id is required", status=400)
    creator_state = container.chooser_state.creator_state()
    try:
        creator_state.skip_current(question_id)
    except RuntimeError as exc:
        return _json_error(str(exc), status=409)
    except (TypeError, ValueError) as exc:
        return _json_error(str(exc), status=400)
    return _json_response({"creator": creator_state.serialized_state()})


def _handle_creator_retry(container, payload):
    allowed = {"output"}
    unknown = set(payload) - allowed
    if unknown:
        return _json_error(
            "Unknown creator retry field: " + sorted(unknown)[0],
            status=400,
        )
    output = payload.get("output")
    if not isinstance(output, str) or not output.strip():
        return _json_error("output is required", status=400)
    creator_state = container.chooser_state.creator_state()
    try:
        creator_state.retry_synthesis_output(output)
    except RuntimeError as exc:
        return _json_error(str(exc), status=409)
    except (TypeError, ValueError) as exc:
        return _json_error(str(exc), status=400)
    return _json_response({"creator": creator_state.serialized_state()})


def _handle_creator_create(container, payload):
    if not isinstance(payload, dict) or payload:
        return _json_error(
            "Creator create request must be an empty object", status=400
        )
    try:
        companion, warning = (
            container.chooser_state.create_creator_companion(
                container.application_settings
            )
        )
    except chooser.CompanionCreationConflict as exc:
        return _json_error(str(exc), status=409)
    except chooser.CreatorVoiceCanonicalizationUnavailable as exc:
        return _json_error(str(exc), status=500)
    except RuntimeError as exc:
        return _json_error(str(exc), status=409)
    except (TypeError, ValueError) as exc:
        return _json_error(str(exc), status=400)
    except Exception:
        return _json_error("Could not create companion", status=500)
    response_payload = {
        "created": {
            "id": companion.id,
            "display_name": companion.display_name,
        }
    }
    if warning is not None:
        response_payload["draft_cleanup_warning"] = warning
    return _json_response(response_payload)


def _handle_creator_voice_design(container, payload):
    unknown = set(payload) - {"description"}
    if unknown:
        return _json_error(
            "Unknown Creator Voice Design field: " + sorted(unknown)[0],
            status=400,
        )
    description = payload.get("description")
    if not isinstance(description, str) or not description.strip():
        return _json_error("description is required", status=400)
    try:
        generation = (
            container.chooser_state.start_creator_voice_design_generation(
                description
            )
        )
    except chooser.CreatorVoiceDesignUnavailable as exc:
        return _json_error(str(exc), status=503)
    except chooser.CreatorVoiceCandidateSourceUnavailable as exc:
        return _json_error(str(exc), status=503)
    except RuntimeError as exc:
        return _json_error(str(exc), status=409)
    except (TypeError, ValueError) as exc:
        return _json_error(str(exc), status=400)
    return _json_response({"generation": generation})


def _handle_creator_voice_candidate_keep(container, payload):
    unknown = set(payload) - {"candidate_id", "keep"}
    if unknown:
        return _json_error(
            "Unknown Creator Voice Candidate field: "
            + sorted(unknown)[0],
            status=400,
        )
    candidate_id = payload.get("candidate_id")
    keep = payload.get("keep")
    if not isinstance(candidate_id, str) or not candidate_id.strip():
        return _json_error("candidate_id is required", status=400)
    if not isinstance(keep, bool):
        return _json_error("keep must be a boolean", status=400)
    try:
        candidates = (
            container.chooser_state.set_creator_voice_candidate_keep(
                candidate_id, keep
            )
        )
    except KeyError:
        return _json_error("Unknown voice candidate.", status=404)
    except chooser.CreatorVoiceCandidateSourceUnavailable as exc:
        return _json_error(str(exc), status=503)
    except RuntimeError as exc:
        return _json_error(str(exc), status=409)
    except (TypeError, ValueError) as exc:
        return _json_error(str(exc), status=400)
    return _json_response({"candidates": candidates})


def _handle_creator_voice_candidate_discard(container, payload):
    unknown = set(payload) - {"candidate_id"}
    if unknown:
        return _json_error(
            "Unknown Creator Voice Candidate field: "
            + sorted(unknown)[0],
            status=400,
        )
    candidate_id = payload.get("candidate_id")
    if not isinstance(candidate_id, str) or not candidate_id.strip():
        return _json_error("candidate_id is required", status=400)
    try:
        candidates = (
            container.chooser_state.discard_creator_voice_candidate(
                candidate_id
            )
        )
    except KeyError:
        return _json_error("Unknown voice candidate.", status=404)
    except chooser.CreatorVoiceCandidateSourceUnavailable as exc:
        return _json_error(str(exc), status=503)
    except RuntimeError as exc:
        return _json_error(str(exc), status=409)
    except (TypeError, ValueError) as exc:
        return _json_error(str(exc), status=400)
    return _json_response({"candidates": candidates})


def _handle_creator_voice_candidate_audition(container, payload):
    unknown = set(payload) - {"candidate_id"}
    if unknown:
        return _json_error(
            "Unknown creator voice candidate audition field: "
            + sorted(unknown)[0],
            status=400,
        )
    candidate_id = payload.get("candidate_id")
    if not isinstance(candidate_id, str) or not candidate_id.strip():
        return _json_error("candidate_id is required", status=400)
    try:
        result = (
            container.chooser_state.audition_creator_voice_candidate(
                candidate_id
            )
        )
    except chooser.CreatorVoiceCandidateSourceUnavailable as exc:
        return _json_error(str(exc), status=503)
    except chooser.CreatorVoiceAuditionUnavailable as exc:
        return _json_error(str(exc), status=503)
    except KeyError:
        return _json_error("Voice candidate not found", status=404)
    except RuntimeError as exc:
        return _json_error(str(exc), status=409)
    except ValueError as exc:
        return _json_error(str(exc), status=400)
    return _bytes_response(result.audio, content_type=result.media_type)


def _handle_creator_voice_candidate_accept(container, payload):
    if not isinstance(payload, dict):
        return _json_error(
            "Voice candidate acceptance request must be an object",
            status=400,
        )
    unknown = set(payload) - {"candidate_id"}
    if unknown:
        return _json_error(
            "Unknown creator voice candidate acceptance field: "
            + sorted(unknown)[0],
            status=400,
        )
    candidate_id = payload.get("candidate_id")
    if not isinstance(candidate_id, str) or not candidate_id.strip():
        return _json_error("candidate_id is required", status=400)
    try:
        container.chooser_state.accept_creator_voice_candidate(candidate_id)
    except (
        chooser.CreatorVoiceCandidateSourceUnavailable,
        chooser.CreatorVoiceCanonicalizationUnavailable,
        chooser.CreatorVoiceDeliveryProvisioningUnavailable,
    ) as exc:
        return _json_error(str(exc), status=503)
    except KeyError:
        return _json_error("Voice candidate not found", status=404)
    except chooser.CompanionCreatorPersistenceError as exc:
        return _json_error(str(exc), status=500)
    except RuntimeError as exc:
        return _json_error(str(exc), status=409)
    except (TypeError, ValueError) as exc:
        return _json_error(str(exc), status=400)
    return _json_response(
        {
            "creator": (
                container.chooser_state.creator_state().serialized_state()
            )
        }
    )


def _handle_creator_voice_delivery_retry(container, payload):
    if not isinstance(payload, dict) or payload:
        return _json_error(
            "Voice delivery retry request must be an empty object",
            status=400,
        )
    try:
        container.chooser_state.start_creator_voice_delivery()
    except chooser.CreatorVoiceDeliveryProvisioningUnavailable as exc:
        return _json_error(str(exc), status=503)
    except chooser.CompanionCreatorPersistenceError as exc:
        return _json_error(str(exc), status=500)
    except RuntimeError as exc:
        return _json_error(str(exc), status=409)
    except (TypeError, ValueError) as exc:
        return _json_error(str(exc), status=400)
    return _json_response(
        {
            "creator": (
                container.chooser_state.creator_state().serialized_state()
            )
        }
    )


def _handle_creator_ready_greeting_retry(container, payload):
    if not isinstance(payload, dict) or payload:
        return _json_error(
            "Ready greeting retry request must be an empty object",
            status=400,
        )
    try:
        container.chooser_state.start_creator_ready_greeting_generation()
    except chooser.CompanionCreatorPersistenceError as exc:
        return _json_error(str(exc), status=500)
    except RuntimeError as exc:
        return _json_error(str(exc), status=409)
    except (TypeError, ValueError) as exc:
        return _json_error(str(exc), status=400)
    return _json_response(
        {
            "creator": (
                container.chooser_state.creator_state().serialized_state()
            )
        }
    )


def _handle_creator_voice_no_voice(container, payload):
    if not isinstance(payload, dict) or payload:
        return _json_error(
            "No-voice request must be an empty object", status=400
        )
    try:
        container.chooser_state.choose_no_creator_voice()
    except RuntimeError as exc:
        return _json_error(str(exc), status=409)
    except (TypeError, ValueError) as exc:
        return _json_error(str(exc), status=400)
    return _json_response(
        {
            "creator": (
                container.chooser_state.creator_state().serialized_state()
            )
        }
    )


def _handle_creator_voice_setup_flow(container, payload):
    if not isinstance(payload, dict):
        return _json_error("Voice Setup flow request must be an object", status=400)
    unknown = set(payload) - {"flow"}
    if unknown:
        return _json_error(
            "Unknown Voice Setup flow field: " + sorted(unknown)[0],
            status=400,
        )
    if "flow" not in payload:
        return _json_error("flow is required", status=400)
    try:
        container.chooser_state.set_creator_voice_setup_flow(payload["flow"])
    except RuntimeError as exc:
        return _json_error(str(exc), status=409)
    except (TypeError, ValueError) as exc:
        return _json_error(str(exc), status=400)
    return _json_response(
        {
            "creator": (
                container.chooser_state.creator_state().serialized_state()
            )
        }
    )


def _handle_creator_voice_defer(container, payload):
    if not isinstance(payload, dict):
        return _json_error("Deferred voice request must be an object", status=400)
    if payload:
        return _json_error(
            "Deferred voice selection does not accept fields", status=400
        )
    try:
        container.chooser_state.defer_creator_voice()
    except RuntimeError as exc:
        return _json_error(str(exc), status=409)
    except (TypeError, ValueError) as exc:
        return _json_error(str(exc), status=400)
    return _json_response(
        {
            "creator": (
                container.chooser_state.creator_state().serialized_state()
            )
        }
    )


def _handle_creator_accept_review(container, payload):
    if not isinstance(payload, dict):
        return _json_error(
            "Creator review acceptance payload must be an object", status=400
        )
    if payload:
        return _json_error(
            "Unknown creator review acceptance field: "
            + sorted(payload)[0],
            status=400,
        )
    creator_state = container.chooser_state.creator_state()
    try:
        creator_state.accept_review()
    except RuntimeError as exc:
        return _json_error(str(exc), status=409)
    return _json_response({"creator": creator_state.serialized_state()})


def _handle_creator_review(container, payload):
    allowed = {"changes"}
    unknown = set(payload) - allowed
    if unknown:
        return _json_error(
            "Unknown creator review field: " + sorted(unknown)[0],
            status=400,
        )
    if "changes" not in payload:
        return _json_error("changes is required", status=400)
    creator_state = container.chooser_state.creator_state()
    try:
        creator_state.update_review_synthesis(payload["changes"])
    except RuntimeError as exc:
        return _json_error(str(exc), status=409)
    except (TypeError, ValueError) as exc:
        return _json_error(str(exc), status=400)
    return _json_response({"creator": creator_state.serialized_state()})


def _handle_creator_continue(container, payload):
    if payload:
        return _json_error(
            "Creator continue request must be an empty object", status=400
        )
    creator_state = container.chooser_state.creator_state()
    try:
        revision = creator_state.confirm_current_section()
    except chooser.CompanionCreatorProgressionBlocked as exc:
        return _json_response(
            {"error": str(exc), "creator": creator_state.serialized_state()},
            status=409,
        )
    except RuntimeError as exc:
        return _json_error(str(exc), status=409)
    except (TypeError, ValueError) as exc:
        return _json_error(str(exc), status=400)
    return _json_response(
        {
            "creator": creator_state.serialized_state(),
            "confirmed_revision": {
                "stage_id": revision.stage_id,
                "number": revision.number,
            },
        }
    )


def _handle_creator_ready_audio(container, payload):
    if payload:
        return _json_error(
            "Ready greeting audio request must be an empty object",
            status=400,
        )
    try:
        audio_path = (
            container.chooser_state.created_ready_greeting_audio(
                container.application_settings
            )
        )
    except (LookupError, ValueError) as exc:
        return _json_error(str(exc), status=409)
    except (
        chooser.RuntimeSpeechProviderUnavailable,
        FileNotFoundError,
        OSError,
        RuntimeError,
    ) as exc:
        return _json_error(str(exc), status=503)
    try:
        content = audio_path.read_bytes()
    except OSError as exc:
        return _json_error(str(exc), status=503)
    if not content:
        return _json_error("Ready greeting audio is empty", status=503)
    content_type = (
        mimetypes.guess_type(audio_path.name)[0] or "audio/wav"
    )
    return _bytes_response(content, content_type=content_type)


def _handle_select(container, payload):
    companion_id = payload.get("companion_id")
    if not isinstance(companion_id, str) or not companion_id:
        return _json_error("companion_id is required", status=400)
    try:
        companion = container.chooser_state.select(companion_id)
    except KeyError:
        return _json_error("Companion not found", status=404)
    except chooser.CompanionModelUnavailable as exc:
        return _json_error(str(exc), status=503)
    except RuntimeError as exc:
        return _json_error(str(exc), status=409)

    # Record the selection so the "remember last companion" startup
    # preference has a current value whenever it is enabled. Recording
    # is unconditional; the flag decides whether startup uses it.
    try:
        container.application_settings.update(
            last_companion_id=companion.id
        )
    except (TypeError, ValueError):
        # Startup preference bookkeeping must never block a selection.
        pass

    return _json_response(
        {
            "selected": {
                "id": companion.id,
                "display_name": companion.display_name,
            }
        }
    )


class ChooserContainer:
    """Socket-free stand-in for the chooser ThreadingHTTPServer.

    Carries exactly the attributes the handlers read (formerly off
    self.server), so the ported handlers run against the same state.
    """

    def __init__(
        self,
        state,
        *,
        application_settings,
        model_catalog_factory,
        model_workload_estimator_resolver,
        speech_provider_catalog,
        speech_workload_state_resolver,
        hardware_snapshot_factory,
    ):
        self.chooser_state = state
        self.application_settings = application_settings
        self.model_catalog_factory = model_catalog_factory
        self.model_workload_estimator_resolver = (
            model_workload_estimator_resolver
        )
        self.speech_provider_catalog = speech_provider_catalog
        self.speech_workload_state_resolver = (
            speech_workload_state_resolver
        )
        self.hardware_snapshot_factory = hardware_snapshot_factory


def build_chooser_container(**kwargs):
    """Mirror create_companion_chooser_server without the socket.

    Accepts the same keyword arguments as the stdlib factory (minus
    host/port). The caller runs refresh_model_readiness() the same way
    the stdlib harness does.
    """

    from app.companion_chooser import (
        APPLICATION_SETTINGS,
        CompanionChooserState,
        CreatorDraftStore,
    )

    application_settings = kwargs.pop("application_settings", None)
    model_catalog_factory = kwargs.pop("model_catalog_factory", None)
    model_workload_estimator_resolver = kwargs.pop(
        "model_workload_estimator_resolver", None
    )
    speech_provider_catalog = kwargs.pop(
        "speech_provider_catalog", None
    )
    speech_workload_state_resolver = kwargs.pop(
        "speech_workload_state_resolver", None
    )
    hardware_snapshot_factory = kwargs.pop(
        "hardware_snapshot_factory", None
    )

    for name in (
        "model_workload_estimator_resolver",
        "speech_workload_state_resolver",
        "hardware_snapshot_factory",
    ):
        value = locals()[name]
        if value is not None and not callable(value):
            raise TypeError(f"{name} must be callable or None")

    kwargs.pop("host", None)
    kwargs.pop("port", None)

    draft_store = kwargs.pop("draft_store", None)
    if draft_store is None:
        draft_store = CreatorDraftStore()

    companions = kwargs.pop("companions")

    state = CompanionChooserState(
        companions,
        draft_store=draft_store,
        **kwargs,
    )

    return ChooserContainer(
        state,
        application_settings=(
            application_settings
            if application_settings is not None
            else APPLICATION_SETTINGS
        ),
        model_catalog_factory=model_catalog_factory,
        model_workload_estimator_resolver=(
            model_workload_estimator_resolver
        ),
        speech_provider_catalog=speech_provider_catalog,
        speech_workload_state_resolver=(
            speech_workload_state_resolver
        ),
        hardware_snapshot_factory=hardware_snapshot_factory,
    )


def create_chooser_app(container, lan_enabled_provider=None):
    """FastAPI app with real route handlers (no stdlib dispatch reuse).

    ``lan_enabled_provider`` is wired ONLY by the production entry point
    (run_web.py); tests building the app directly keep the module
    default (gate inactive).
    """

    app = FastAPI()

    if lan_enabled_provider is not None:
        from app import network_access

        network_access.set_lan_enabled_provider(lan_enabled_provider)

    install_token_auth(app)

    @app.exception_handler(StarletteHTTPException)
    async def _http_exception_handler(request, exc):
        if exc.status_code == 404:
            return _not_found()
        return _json_error(str(exc.detail), status=exc.status_code)

    async def _payload(request):
        try:
            return await _read_json(request), None
        except ValueError as exc:
            return None, _json_error(str(exc), status=400)

    # ---- GET (dispatch order mirrors stdlib do_GET) ----
    @app.get("/settings")
    async def _settings_page():
        return _serve_file(chooser.WEB_ROOT / "system_settings.html")

    @app.get("/settings-tabs.js")
    async def _settings_tabs_js():
        return _serve_file(
            chooser.WEB_ROOT / "settings-tabs.js",
            content_type="application/javascript",
        )

    @app.get("/settings.js")
    async def _settings_js():
        return _serve_file(
            chooser.WEB_ROOT / "system_settings.js",
            content_type="application/javascript",
        )

    @app.get("/api/settings")
    async def _api_settings():
        return _serve_preflight_settings(container)

    @app.get("/api/models")
    async def _api_models():
        return _serve_preflight_models(container)

    @app.get("/api/speech/providers")
    async def _api_speech_providers():
        return _serve_preflight_speech_providers(container)

    @app.get("/api/speech/status")
    async def _api_speech_status():
        return _serve_preflight_speech_status(container)

    @app.get("/api/system/hardware")
    async def _api_hardware():
        return _serve_preflight_hardware(container)

    @app.get("/api/system/recommendations")
    async def _api_recommendations():
        return _serve_preflight_recommendations(container)

    @app.get("/api/setup/status")
    async def _api_setup_status(request: Request):
        force = request.query_params.get("recheck") == "1"
        return _json_response(
            setup_status.build_setup_status(container, force=force)
        )

    mount_capability_route(
        app,
        lambda: build_report(container.application_settings.state()),
    )

    @app.get("/")
    async def _root():
        return _send_static("chooser.html")

    @app.get("/creator")
    async def _creator_page():
        if not (
            container.chooser_state.creator_state().started()
            or container.chooser_state.created_companion() is not None
        ):
            return _json_error(
                "Companion creator has not been started", status=409
            )
        return _send_static("creator.html")

    @app.get("/ca.pem")
    async def _https_access_ca_download():
        # Public CA certificate for device trust stores. Exempt from
        # the LAN gate (see app/webapp/auth.py) because a device must
        # be able to fetch it before it trusts anything.
        from app import https_access

        try:
            data = https_access.ca_certificate_bytes()
        except https_access.HttpsAccessError:
            return _json_error("No certificate authority exists yet", status=404)
        return Response(
            content=data,
            media_type="application/x-x509-ca-cert",
            headers={
                "Content-Disposition": 'attachment; filename="companion-ai-ca.pem"'
            },
        )

    @app.get(
        "/{asset}",
        name="creator_assets",
        include_in_schema=False,
    )
    async def _creator_assets(asset: str):
        static_assets = {
            "creator-core.js",
            "creator-synthesis.js",
            "creator-review.js",
            "creator-voice.js",
            "creator-state.js",
            "chooser.js",
            "styles.css",
        }
        if asset in static_assets:
            return _send_static(asset)
        return _not_found()

    @app.get("/api/model/status")
    async def _api_model_status():
        return _json_response(
            {"model": container.chooser_state.serialized_model_status()}
        )

    @app.get("/api/creator/completion")
    async def _api_creator_completion():
        return _serve_creator_completion(container)

    @app.get("/api/creator/state")
    async def _api_creator_state():
        return _serve_creator_state(container)

    @app.get("/api/creator/drafts")
    async def _api_creator_drafts():
        return _serve_creator_drafts(container)

    @app.get("/api/creator/voice-candidates")
    async def _api_creator_voice_candidates():
        return _serve_creator_voice_candidates(container)

    @app.get("/api/companions")
    async def _api_companions():
        return _json_response(
            {
                "companions": (
                    container.chooser_state.serialized_companions()
                )
            }
        )

    @app.get("/api/avatar")
    async def _api_avatar(request: Request):
        query = parse_qs(str(request.url.query))
        companion_ids = query.get("companion_id", [])
        if len(companion_ids) != 1:
            return _json_error("companion_id is required", status=400)
        return _send_avatar(container, companion_ids[0])

    # ---- POST (dispatch order mirrors stdlib do_POST) ----
    @app.get("/api/network-access")
    async def _network_access_status():
        from app import network_access

        return _json_response(
            {
                "enabled": bool(
                    container.application_settings.state()
                    .lan_access_enabled
                ),
                "has_token": (
                    network_access.stored_token_hash() is not None
                ),
            }
        )

    @app.post("/api/network-access/generate")
    async def _network_access_generate():
        from app import network_access

        token = network_access.generate_token()
        return _json_response({"token": token})

    @app.post("/api/network-access/revoke")
    async def _network_access_revoke():
        from app import network_access

        network_access.clear_token()
        return _json_response({"ok": True})

    @app.get("/api/https-access")
    async def _https_access_status():
        from app import https_access

        payload = https_access.status()
        payload["enabled"] = bool(
            container.application_settings.state().https_enabled
        )
        return _json_response(payload)

    @app.post("/api/https-access/generate")
    async def _https_access_generate(request: Request):
        from app import https_access

        try:
            payload = await _read_json(request)
        except ValueError as exc:
            return _json_error(str(exc), status=400)

        hosts = payload.get("hosts") if isinstance(payload, dict) else None
        try:
            meta = https_access.generate_server_cert(hosts or [])
        except https_access.HttpsAccessError as exc:
            return _json_error(str(exc), status=400)
        # Hot-swap the new leaf into every live TLS listener so a
        # regenerated cert (or new SAN host) takes effect without a
        # web restart (issue #4). Plain-HTTP listeners are skipped:
        # enabling HTTPS still needs a restart.
        reloaded = https_access.reload_live_cert()
        return _json_response(
            {
                "ok": True,
                "hosts": meta["hosts"],
                "tls_listeners_reloaded": reloaded,
            }
        )

    @app.post("/api/https-access/revoke")
    async def _https_access_revoke():
        from app import https_access

        https_access.revoke()
        return _json_response({"ok": True})

    @app.post("/api/settings")
    async def _post_settings(request: Request):
        try:
            payload = await _read_json(request)
        except ValueError as exc:
            # Mirrors the fixed stdlib: JSON parse errors answer 400.
            return _json_error(str(exc), status=400)
        return _handle_preflight_settings(container, payload)

    @app.post("/api/creator/portrait")
    async def _post_creator_portrait(request: Request):
        # Optional starter portrait on the Ready screen: raw image
        # bytes stored in the created companion's data directory.
        length = request.headers.get("content-length")
        try:
            length = int(length) if length is not None else -1
        except ValueError:
            return _json_error("Invalid Content-Length", status=400)
        if length <= 0:
            return _json_error("Portrait image body is required", status=400)
        if length > portrait.MAX_PORTRAIT_BYTES:
            return _json_error("Portrait image is too large", status=400)

        companion = container.chooser_state.created_companion()
        if companion is None:
            return _json_error(
                "No created companion is available", status=409
            )

        content = await request.body()

        try:
            saved = portrait.save_portrait(
                companion.data_dir,
                content,
            )
        except portrait.PortraitError as exc:
            return _json_error(str(exc), status=400)

        return _json_response(
            {
                "ok": True,
                "format": saved.suffix.lstrip("."),
                "avatar_url": (
                    "/api/avatar?companion_id=" + companion.id
                ),
            }
        )

    @app.post("/api/creator/ready-audio")
    async def _post_ready_audio(request: Request):
        payload, err = await _payload(request)
        if err is not None:
            return err
        return _handle_creator_ready_audio(container, payload)

    @app.post("/api/model/check")
    async def _post_model_check():
        return _handle_model_check(container)

    @app.post("/api/creator/start")
    async def _post_creator_start():
        return _handle_creator_start(container)

    @app.post("/api/creator/drafts/delete")
    async def _post_drafts_delete(request: Request):
        payload, err = await _payload(request)
        if err is not None:
            return err
        return _handle_creator_drafts_delete(container, payload)

    @app.post("/api/creator/resume")
    async def _post_creator_resume(request: Request):
        payload, err = await _payload(request)
        if err is not None:
            return err
        return _handle_creator_resume(container, payload)

    @app.post("/api/creator/back")
    async def _post_creator_back(request: Request):
        payload, err = await _payload(request)
        if err is not None:
            # stdlib runs the gpu-swap hook unconditionally, even when
            # the body read failed.
            container.chooser_state.creator_gpu_swap_back_if_needed()
            return err
        if payload:
            container.chooser_state.creator_gpu_swap_back_if_needed()
            return _json_error(
                "Creator back request must be an empty object", status=400
            )
        response = _handle_creator_back(container)
        container.chooser_state.creator_gpu_swap_back_if_needed()
        return response

    @app.post("/api/creator/answer")
    async def _post_creator_answer(request: Request):
        payload, err = await _payload(request)
        if err is not None:
            return err
        return _handle_creator_answer(container, payload)

    @app.post("/api/creator/skip")
    async def _post_creator_skip(request: Request):
        payload, err = await _payload(request)
        if err is not None:
            return err
        return _handle_creator_skip(container, payload)

    @app.post("/api/creator/retry")
    async def _post_creator_retry(request: Request):
        payload, err = await _payload(request)
        if err is not None:
            return err
        return _handle_creator_retry(container, payload)

    @app.post("/api/creator/create")
    async def _post_creator_create(request: Request):
        payload, err = await _payload(request)
        if err is not None:
            container.chooser_state.creator_gpu_swap_back_if_needed()
            return err
        response = _handle_creator_create(container, payload)
        container.chooser_state.creator_gpu_swap_back_if_needed()
        return response

    @app.post("/api/creator/voice-design")
    async def _post_voice_design(request: Request):
        payload, err = await _payload(request)
        if err is not None:
            return err
        return _handle_creator_voice_design(container, payload)

    @app.post("/api/creator/voice-candidates/keep")
    async def _post_voice_candidate_keep(request: Request):
        payload, err = await _payload(request)
        if err is not None:
            return err
        return _handle_creator_voice_candidate_keep(container, payload)

    @app.post("/api/creator/voice-candidates/discard")
    async def _post_voice_candidate_discard(request: Request):
        payload, err = await _payload(request)
        if err is not None:
            return err
        return _handle_creator_voice_candidate_discard(container, payload)

    @app.post("/api/creator/voice-candidates/audition")
    async def _post_voice_candidate_audition(request: Request):
        payload, err = await _payload(request)
        if err is not None:
            return err
        return _handle_creator_voice_candidate_audition(container, payload)

    @app.post("/api/creator/voice-candidates/accept")
    async def _post_voice_candidate_accept(request: Request):
        payload, err = await _payload(request)
        if err is not None:
            return err
        return _handle_creator_voice_candidate_accept(container, payload)

    @app.post("/api/creator/voice-delivery/retry")
    async def _post_voice_delivery_retry(request: Request):
        payload, err = await _payload(request)
        if err is not None:
            return err
        return _handle_creator_voice_delivery_retry(container, payload)

    @app.post("/api/creator/ready-greeting/retry")
    async def _post_ready_greeting_retry(request: Request):
        payload, err = await _payload(request)
        if err is not None:
            return err
        return _handle_creator_ready_greeting_retry(container, payload)

    @app.post("/api/creator/voice/defer")
    async def _post_voice_defer(request: Request):
        payload, err = await _payload(request)
        if err is not None:
            container.chooser_state.creator_gpu_swap_back_if_needed()
            return err
        response = _handle_creator_voice_defer(container, payload)
        container.chooser_state.creator_gpu_swap_back_if_needed()
        return response

    @app.post("/api/creator/voice/no-voice")
    async def _post_voice_no_voice(request: Request):
        payload, err = await _payload(request)
        if err is not None:
            container.chooser_state.creator_gpu_swap_back_if_needed()
            return err
        response = _handle_creator_voice_no_voice(container, payload)
        container.chooser_state.creator_gpu_swap_back_if_needed()
        return response

    @app.post("/api/creator/voice-setup/flow")
    async def _post_voice_setup_flow(request: Request):
        payload, err = await _payload(request)
        if err is not None:
            return err
        return _handle_creator_voice_setup_flow(container, payload)

    @app.post("/api/creator/review/accept")
    async def _post_review_accept(request: Request):
        payload, err = await _payload(request)
        if err is not None:
            return err
        return _handle_creator_accept_review(container, payload)

    @app.post("/api/creator/review")
    async def _post_creator_review(request: Request):
        payload, err = await _payload(request)
        if err is not None:
            return err
        return _handle_creator_review(container, payload)

    @app.post("/api/creator/continue")
    async def _post_creator_continue(request: Request):
        payload, err = await _payload(request)
        if err is not None:
            return err
        return _handle_creator_continue(container, payload)

    @app.post("/api/select")
    async def _post_select(request: Request):
        payload, err = await _payload(request)
        if err is not None:
            return err
        return _handle_select(container, payload)

    @app.get("/api/trash")
    async def _get_trash():
        try:
            rows = container.chooser_state.list_trash()
        except Exception as exc:
            return _json_error(str(exc), status=500)
        return _json_response({"trash": rows})

    @app.post("/api/companion/delete")
    async def _post_companion_delete(request: Request):
        payload, err = await _payload(request)
        if err is not None:
            return err
        companion_id = payload.get("companion_id")
        if not isinstance(companion_id, str) or not companion_id.strip():
            return _json_error("companion_id is required", status=400)
        try:
            result = container.chooser_state.delete_companion(
                companion_id
            )
        except KeyError:
            return _json_error("Companion not found", status=404)
        except Exception as exc:
            return _json_error(str(exc), status=409)

        # Deleting the active companion clears the remember-last
        # pointer so startup does not reopen a companion that no
        # longer exists (user decision, 2026-12-05).
        if result.get("was_selected"):
            try:
                container.application_settings.update(
                    last_companion_id=None
                )
            except (TypeError, ValueError):
                pass

        return _json_response(
            {
                "ok": True,
                "deleted": result["meta"],
                "was_selected": result["was_selected"],
            }
        )

    @app.post("/api/companion/restore")
    async def _post_companion_restore(request: Request):
        payload, err = await _payload(request)
        if err is not None:
            return err
        companion_id = payload.get("companion_id")
        if not isinstance(companion_id, str) or not companion_id.strip():
            return _json_error("companion_id is required", status=400)
        try:
            meta = container.chooser_state.restore_companion(
                companion_id
            )
        except Exception as exc:
            return _json_error(str(exc), status=409)
        return _json_response({"ok": True, "restored": meta})

    @app.post("/api/companion/purge")
    async def _post_companion_purge(request: Request):
        payload, err = await _payload(request)
        if err is not None:
            return err
        companion_id = payload.get("companion_id")
        if not isinstance(companion_id, str) or not companion_id.strip():
            return _json_error("companion_id is required", status=400)
        try:
            result = container.chooser_state.purge_companion(
                companion_id
            )
        except Exception as exc:
            return _json_error(str(exc), status=409)
        return _json_response({"ok": True, "purged": result["id"]})

    @app.get("/api/startup-preference")
    async def _get_startup_preference():
        state = container.application_settings.state()
        return _json_response(
            {
                "remember_last_companion": (
                    state.remember_last_companion
                ),
                "last_companion_id": state.last_companion_id,
            }
        )

    @app.post("/api/startup-preference")
    async def _post_startup_preference(request: Request):
        payload, err = await _payload(request)
        if err is not None:
            return err
        remember = payload.get("remember_last_companion")
        if not isinstance(remember, bool):
            return _json_error(
                "remember_last_companion must be a boolean",
                status=400,
            )
        try:
            container.application_settings.update(
                remember_last_companion=remember
            )
        except (TypeError, ValueError) as exc:
            return _json_error(str(exc), status=400)
        state = container.application_settings.state()
        return _json_response(
            {
                "remember_last_companion": (
                    state.remember_last_companion
                ),
                "last_companion_id": state.last_companion_id,
            }
        )

    create_bundle_routes(app, container)

    return app
