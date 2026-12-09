"""User-attached message images (M14 F2 increment 2).

Uploads are user-supplied context for one turn, not companion gallery
artifacts: they live in their own store under the companion data dir
(images/uploads/) so the gallery listing stays "photos of the
companion". The link to the message still uses the existing
conversation_message_images table (artifact ids are opaque).

Everything untrusted about an upload is re-verified server-side:
decoded size, mime allowlist, and magic bytes (the declared mime is
never trusted alone). SVG is deliberately excluded: it can carry
scripts and is not what vision models expect.
"""

import base64
import binascii
import hashlib
import json
import re
import time
import uuid
from pathlib import Path

from app.paths import companion_data_dir

MAX_UPLOAD_BYTES = 8 * 1024 * 1024

_ARTIFACT_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")

# mime -> (magic prefixes, extension). webp needs a RIFF/WEBP pair
# check handled separately.
_MAGIC = {
    "image/png": (b"\x89PNG\r\n\x1a\n", ".png"),
    "image/jpeg": (b"\xff\xd8\xff", ".jpg"),
    "image/gif": (b"GIF8", ".gif"),
}


class MessageImageError(ValueError):
    """Upload rejected: bad payload or unreadable artifact."""


def _is_webp(data):
    return (
        len(data) >= 12
        and data[:4] == b"RIFF"
        and data[8:12] == b"WEBP"
    )


def magic_mime(data):
    """The mime the bytes actually are, or None if unrecognized."""
    for mime, (magic, _ext) in _MAGIC.items():
        if data[: len(magic)] == magic:
            return mime
    if _is_webp(data):
        return "image/webp"
    return None


def decode_upload(raw):
    """Validate one upload payload: {data_b64, mime, name?}.

    Returns {"data": bytes, "mime": str, "name": str | None}.
    Raises MessageImageError on anything unacceptable.
    """
    if not isinstance(raw, dict):
        raise MessageImageError("image must be an object")

    data_b64 = raw.get("data_b64")
    mime = raw.get("mime")
    name = raw.get("name")

    if not isinstance(data_b64, str) or not data_b64:
        raise MessageImageError("image.data_b64 is required")
    if not isinstance(mime, str) or not mime.strip():
        raise MessageImageError("image.mime is required")
    mime = mime.strip().lower()
    if name is not None and not isinstance(name, str):
        raise MessageImageError("image.name must be a string or null")

    try:
        data = base64.b64decode(data_b64, validate=True)
    except (binascii.Error, ValueError):
        raise MessageImageError("image.data_b64 is not valid base64")

    if not data:
        raise MessageImageError("image is empty")
    if len(data) > MAX_UPLOAD_BYTES:
        raise MessageImageError(
            f"image exceeds the {MAX_UPLOAD_BYTES // (1024 * 1024)} MB limit"
        )

    actual = magic_mime(data)
    if actual is None:
        raise MessageImageError(
            "image is not a recognized png/jpeg/webp/gif file"
        )
    if actual != mime:
        raise MessageImageError(
            f"declared mime {mime!r} does not match image content"
        )

    return {"data": data, "mime": mime, "name": name}


def image_data_url(mime, data):
    """OpenAI image_url part value for model-bound context."""
    return "data:" + mime + ";base64," + base64.b64encode(data).decode(
        "ascii"
    )


class MessageImageStore:
    """Per-companion store for user-uploaded message images."""

    def __init__(self, companion_id, root=None):
        self.companion_id = companion_id
        if root is not None:
            self.root = Path(root)
        else:
            self.root = (
                companion_data_dir(companion_id) / "images" / "uploads"
            )

    def _path(self, artifact_id, ext):
        return self.root / (artifact_id + ext)

    def _record_path(self, artifact_id):
        return self.root / (artifact_id + ".json")

    def store(self, *, data, mime, name=None):
        """Commit bytes + record atomically; returns the artifact id."""
        actual = magic_mime(data)
        if actual is None or actual != mime:
            raise MessageImageError("refusing bytes that fail validation")

        artifact_id = uuid.uuid4().hex
        ext = _MAGIC.get(mime, (None, ".webp"))[1]

        self.root.mkdir(parents=True, exist_ok=True)

        image_path = self._path(artifact_id, ext)
        temporary = image_path.with_suffix(image_path.suffix + ".tmp")
        temporary.write_bytes(data)
        temporary.replace(image_path)

        record = {
            "artifact_id": artifact_id,
            "mime": mime,
            "name": name,
            "bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
            "created_at": time.strftime(
                "%Y-%m-%dT%H:%M:%SZ", time.gmtime()
            ),
        }
        record_temp = self._record_path(artifact_id).with_suffix(
            ".json.tmp"
        )
        record_temp.write_text(
            json.dumps(record, indent=2), encoding="utf-8"
        )
        record_temp.replace(self._record_path(artifact_id))

        return artifact_id

    def load(self, artifact_id):
        """(bytes, record) for one artifact, or None when absent."""
        if (
            not isinstance(artifact_id, str)
            or not _ARTIFACT_ID_RE.fullmatch(artifact_id)
        ):
            return None
        record_path = self._record_path(artifact_id)
        if not record_path.is_file():
            return None
        try:
            record = json.loads(record_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        ext = _MAGIC.get(record.get("mime"), (None, ".webp"))[1]
        image_path = self._path(artifact_id, ext)
        if not image_path.is_file():
            return None
        return image_path.read_bytes(), record
