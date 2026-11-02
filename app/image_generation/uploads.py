"""Shared reference-image plumbing: artifact ids -> ComfyUI /upload/image.

Kept outside the provider (identity design decision D4) so any
provider or workflow can reuse the resolution + upload path:

    resolve_reference_images(store, artifact_ids)
        durable artifact ids -> (filename, bytes) pairs, verified
    upload_reference_images(transport, endpoint, images)
        (filename, bytes) pairs -> ComfyUI-side input names

The provider only ever sees injected callables, so it stays free of
artifact-store knowledge and remains testable with a scripted
transport.
"""

import json
from urllib.error import URLError

from app.image_generation.contract import ImageContractError


def resolve_reference_images(store, artifact_ids):
    """Resolve durable artifact ids to (filename, bytes) pairs.

    ``store`` is any object exposing load_record(artifact_id) and
    read_bytes(artifact_id) — the gallery store and the canon store
    both qualify. Fails closed: a missing record or missing bytes is
    an error, never a silently skipped reference.
    """

    if not isinstance(artifact_ids, (tuple, list)):
        raise ImageContractError("artifact_ids must be a tuple of ids")

    resolved = []

    for artifact_id in artifact_ids:
        record = store.load_record(artifact_id)

        if record is None:
            raise ImageContractError(
                f"reference artifact not found: {artifact_id}"
            )

        data = store.read_bytes(artifact_id)

        if data is None:
            raise ImageContractError(
                f"reference artifact bytes missing: {artifact_id}"
            )

        resolved.append((record.filename, data))

    return tuple(resolved)


def make_artifact_resolver(store):
    """Build the provider-facing resolver closure for one store."""

    def resolve(artifact_ids):
        return resolve_reference_images(store, artifact_ids)

    return resolve


def upload_reference_images(transport, endpoint, images):
    """Upload (filename, bytes) pairs to ComfyUI /upload/image.

    Returns the ComfyUI-side names (with subfolder when present) in
    input order — these are what LoadImage nodes reference. Raises
    ImageContractError on any rejection or unreachable endpoint;
    partial uploads are not rolled back (ComfyUI input files are
    idempotent by overwrite and harmless when unused).
    """

    names = []

    for filename, data in images:
        try:
            status, body = transport.post_multipart(
                f"{endpoint}/upload/image",
                {"overwrite": "true", "type": "input"},
                filename,
                data,
            )
        except (URLError, OSError) as exc:
            raise ImageContractError(
                f"reference upload failed: {exc}"
            ) from exc

        if status != 200:
            raise ImageContractError(
                f"reference upload rejected with status {status}"
            )

        try:
            payload = json.loads(body.decode("utf-8"))
        except (AttributeError, ValueError, json.JSONDecodeError) as exc:
            raise ImageContractError(
                "reference upload returned unreadable response"
            ) from exc

        name = payload.get("name")

        if not name:
            raise ImageContractError(
                "reference upload response missing image name"
            )

        subfolder = payload.get("subfolder") or ""

        names.append(f"{subfolder}/{name}" if subfolder else name)

    return tuple(names)
