"""Bundle import/export routes for the companion chooser (milestone 16).

Backlog #6: bundles were CLI-only (export_companion.py /
import_companion.py), so a new user holding a .cabundle had no way in
through the web UI. These routes mount on the chooser app:

- POST /api/bundles/upload   raw bundle bytes -> staged upload
- POST /api/bundles/import   staged upload (+ passphrase/force/replace_data)
                             -> import report
- POST /api/bundles/export   companion_id + scope (+ passphrase)
                             -> .cabundle download

Safety notes:
- The chooser only serves when no companion is selected, so imports
  here run with allow_live semantics by construction; the CLI's
  live-app guard stays in force for CLI use.
- Passphrases travel in JSON bodies and never touch argv, logs, or
  error messages. Upload ids are opaque; staged files live under the
  data home with 0600 permissions and are deleted when consumed or
  expired.
- import_bundle() verifies every checksum before writing anything, so
  a failed import (wrong passphrase, conflict) leaves state untouched
  and the staged upload stays retryable.
"""

import json
import logging
import re
import secrets
import tempfile
import time
from pathlib import Path

from starlette.requests import Request
from starlette.responses import Response

from app.companion_bundle import (
    BundleError,
    SCOPE_BASE,
    SCOPE_FULL,
    VALID_SCOPES,
    export_bundle,
    import_bundle,
    is_encrypted_bundle,
)
from app.paths import companion_data_home

logger = logging.getLogger(__name__)

# Bundles carry voice assets and media; the chooser's 64 KiB JSON cap
# is far too small. Uploads stream to disk under this ceiling.
MAX_BUNDLE_BYTES = 2 * 1024 * 1024 * 1024  # 2 GiB

UPLOAD_TTL_SECONDS = 30 * 60

_UPLOAD_ID_RE = re.compile(r"\A[0-9a-f]{32}\Z")
_COMPANION_ID_RE = re.compile(r"\A[a-z0-9][a-z0-9_-]{0,63}\Z")


def _json_response(payload, *, status=200):
    content = json.dumps(payload).encode("utf-8")
    return Response(
        content=content,
        status_code=status,
        media_type="application/json; charset=utf-8",
        headers={"Cache-Control": "no-store"},
    )


def _json_error(message, *, status):
    return _json_response({"error": message}, status=status)


def _uploads_dir():
    return companion_data_home() / "bundle-uploads"


def _upload_path(upload_id):
    if not _UPLOAD_ID_RE.fullmatch(upload_id or ""):
        return None
    return _uploads_dir() / f"{upload_id}.cabundle"


def _sweep_expired():
    """Best-effort removal of abandoned uploads."""
    directory = _uploads_dir()
    if not directory.is_dir():
        return
    cutoff = time.time() - UPLOAD_TTL_SECONDS
    for path in directory.glob("*.cabundle"):
        try:
            if path.stat().st_mtime < cutoff:
                path.unlink()
        except OSError:
            pass


async def _read_body(request, limit):
    """Stream the request body to bytes with a hard ceiling."""
    declared = request.headers.get("content-length")
    if declared is not None:
        try:
            if int(declared) > limit:
                raise ValueError("Bundle is too large")
        except ValueError as exc:
            if str(exc) == "Bundle is too large":
                raise
            raise ValueError("Invalid Content-Length") from exc
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > limit:
            raise ValueError("Bundle is too large")
    return bytes(body)


def _bundle_filename(bundle_path):
    # export_bundle names files "<id>-<scope>-<stamp>.cabundle";
    # never echo a caller-controlled value into the download header.
    return Path(bundle_path).name


def create_bundle_routes(app, container):
    """Mount the bundle routes on a FastAPI chooser app."""

    @app.post("/api/bundles/upload")
    async def _bundles_upload(request: Request):
        _sweep_expired()
        try:
            body = await _read_body(request, MAX_BUNDLE_BYTES)
        except ValueError as exc:
            return _json_error(str(exc), status=400)
        if not body:
            return _json_error("Bundle body is required", status=400)

        directory = _uploads_dir()
        directory.mkdir(parents=True, exist_ok=True)
        upload_id = secrets.token_hex(16)
        path = _upload_path(upload_id)
        try:
            fd = path.open("xb")
            try:
                import os as _os

                # fchmod is POSIX-only; NTFS has no 0600 semantics,
                # and the file was already created with the process
                # umask, so skipping is the correct Windows behavior.
                if hasattr(_os, "fchmod"):
                    _os.fchmod(fd.fileno(), 0o600)
                fd.write(body)
            finally:
                fd.close()
        except OSError as exc:
            logger.warning("bundle upload staging failed: %s", exc)
            return _json_error("Could not stage the bundle", status=500)

        # Cheap sanity gate: encrypted envelope or zip magic. Full
        # verification (manifest, checksums) happens at import time.
        if not (body.startswith(b"PK") or is_encrypted_bundle(path)):
            path.unlink(missing_ok=True)
            return _json_error(
                "File is not a companion bundle", status=400
            )

        return _json_response(
            {
                "upload_id": upload_id,
                "encrypted": is_encrypted_bundle(path),
                "size": len(body),
            }
        )

    @app.post("/api/bundles/import")
    async def _bundles_import(request: Request):
        try:
            payload = await request.json()
        except Exception:
            return _json_error("Request body must be JSON", status=400)
        if not isinstance(payload, dict):
            return _json_error("Request body must be a JSON object", status=400)

        upload_id = payload.get("upload_id")
        path = _upload_path(upload_id if isinstance(upload_id, str) else "")
        if path is None or not path.is_file():
            return _json_error("Unknown or expired upload", status=400)

        passphrase = payload.get("passphrase")
        if passphrase is not None and not isinstance(passphrase, str):
            return _json_error("passphrase must be a string", status=400)
        force = bool(payload.get("force"))
        replace_data = bool(payload.get("replace_data"))

        try:
            report = await _run_in_thread(
                import_bundle,
                path,
                force=force,
                replace_data=replace_data,
                allow_live=True,
                passphrase=passphrase or None,
            )
        except BundleError as exc:
            message = str(exc)
            # import_bundle never puts the passphrase into its messages.
            if "already exists" in message and not force:
                return _json_error(message, status=409)
            return _json_error(message, status=400)
        except Exception as exc:  # defensive: never leak a traceback body
            logger.exception("bundle import failed")
            return _json_error(
                f"Bundle import failed: {type(exc).__name__}", status=500
            )

        # Success consumes the upload; failures above keep it retryable.
        path.unlink(missing_ok=True)

        companion_id = report.get("companion_id")
        registered = False
        register = getattr(container.chooser_state, "register_companion", None)
        if callable(register):
            try:
                registered = bool(register(companion_id))
            except Exception:
                logger.exception(
                    "bundle imported but chooser registration failed"
                )

        return _json_response({**report, "registered": registered})

    @app.post("/api/bundles/export")
    async def _bundles_export(request: Request):
        try:
            payload = await request.json()
        except Exception:
            return _json_error("Request body must be JSON", status=400)
        if not isinstance(payload, dict):
            return _json_error("Request body must be a JSON object", status=400)

        companion_id = payload.get("companion_id")
        if (
            not isinstance(companion_id, str)
            or not _COMPANION_ID_RE.fullmatch(companion_id)
        ):
            return _json_error("companion_id is required", status=400)
        scope = payload.get("scope", SCOPE_BASE)
        if scope not in VALID_SCOPES:
            return _json_error(
                f"scope must be one of {sorted(VALID_SCOPES)}", status=400
            )
        passphrase = payload.get("passphrase")
        if passphrase is not None and not isinstance(passphrase, str):
            return _json_error("passphrase must be a string", status=400)
        if scope == SCOPE_FULL and not passphrase:
            return _json_error(
                "full-scope bundles contain personal history and must "
                "be encrypted; supply a passphrase",
                status=400,
            )
        if container.chooser_state.companion(companion_id) is None:
            return _json_error("Companion not found", status=404)

        staging = tempfile.mkdtemp(prefix="cabundle-out-")
        try:
            bundle_path, _manifest = await _run_in_thread(
                export_bundle,
                companion_id,
                scope=scope,
                out_dir=staging,
                passphrase=passphrase or None,
            )
            data = Path(bundle_path).read_bytes()
        except BundleError as exc:
            return _json_error(str(exc), status=400)
        except Exception as exc:
            logger.exception("bundle export failed")
            return _json_error(
                f"Bundle export failed: {type(exc).__name__}", status=500
            )
        finally:
            import shutil

            shutil.rmtree(staging, ignore_errors=True)

        return Response(
            content=data,
            status_code=200,
            media_type="application/octet-stream",
            headers={
                "Content-Disposition": (
                    f'attachment; filename="{_bundle_filename(bundle_path)}"'
                ),
                "Cache-Control": "no-store",
            },
        )


async def _run_in_thread(fn, *args, **kwargs):
    """Run a blocking bundle call off the event loop."""
    import anyio

    return await anyio.to_thread.run_sync(lambda: fn(*args, **kwargs))
