"""Per-companion canon identity reference sets (identity design D3).

The canon set is the durable, user-promoted collection of reference
images an identity workflow conditions on (star topology: every
generation conditions on canon, never on generated descendants).

Storage mirrors the image artifact store's transactional discipline:
bytes committed before the record, content-hashed on read. Canon
entries are copies — promoting from the gallery duplicates bytes so
gallery deletion can never strand an identity reference.

Layout under the companion data dir:

    identity/
        manifest.json          # ordered canon entry records
        <entry_id>.<ext>       # canon image bytes
"""

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
from uuid import uuid4

from app.paths import companion_data_dir


class CanonSetError(RuntimeError):
    """Canon identity state cannot be committed or read safely."""


MAX_CANON_IMAGES = 8

SUPPORTED_CANON_FORMATS = ("png", "jpg")


@dataclass(frozen=True)
class CanonImage:
    """One durable canon reference image."""

    entry_id: str
    companion_id: str
    filename: str
    content_hash: str
    format: str
    byte_size: int
    source: str  # "gallery:<artifact_id>" or "upload:<original_name>"
    created_at: datetime

    def as_dict(self):
        return {
            "entry_id": self.entry_id,
            "companion_id": self.companion_id,
            "filename": self.filename,
            "content_hash": self.content_hash,
            "format": self.format,
            "byte_size": self.byte_size,
            "source": self.source,
            "created_at": self.created_at.isoformat(),
        }

    @classmethod
    def from_dict(cls, payload):
        try:
            return cls(
                entry_id=payload["entry_id"],
                companion_id=payload["companion_id"],
                filename=payload["filename"],
                content_hash=payload["content_hash"],
                format=payload["format"],
                byte_size=payload["byte_size"],
                source=payload["source"],
                created_at=datetime.fromisoformat(
                    payload["created_at"]
                ),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise CanonSetError(
                f"canon record is unreadable: {exc}"
            ) from exc


class CanonSet:
    """Durable canon reference set for one companion."""

    def __init__(self, companion_id, root=None):
        if not isinstance(companion_id, str) or not companion_id.strip():
            raise CanonSetError("companion_id is required")

        self.companion_id = companion_id.strip()
        base = (
            Path(root)
            if root is not None
            else companion_data_dir(self.companion_id)
        )
        self._dir = base / "identity"
        self._manifest = self._dir / "manifest.json"

    # -- manifest -------------------------------------------------------

    def _load_manifest(self):
        if not self._manifest.exists():
            return []

        try:
            payload = json.loads(
                self._manifest.read_text(encoding="utf-8")
            )
        except (OSError, json.JSONDecodeError) as exc:
            raise CanonSetError(
                f"canon manifest is unreadable: {exc}"
            ) from exc

        if not isinstance(payload, list):
            raise CanonSetError("canon manifest must be a list")

        return [CanonImage.from_dict(item) for item in payload]

    def _save_manifest(self, entries):
        self._dir.mkdir(parents=True, exist_ok=True)

        temp = self._manifest.with_suffix(".json.tmp")
        try:
            with open(temp, "w", encoding="utf-8") as handle:
                json.dump(
                    [entry.as_dict() for entry in entries],
                    handle,
                    indent=2,
                    sort_keys=True,
                )
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp, self._manifest)
        except OSError as exc:
            temp.unlink(missing_ok=True)
            raise CanonSetError(
                f"could not commit canon manifest: {exc}"
            ) from exc

    # -- public API -------------------------------------------------------

    def list_images(self):
        """Canon entries in promotion order (oldest first)."""

        return tuple(self._load_manifest())

    def add_image(self, *, data, format, source):
        """Promote image bytes into the canon set.

        Bytes are duplicated (not moved) so the source artifact keeps
        its independent lifecycle. Fails closed on size/format/limit
        violations.
        """

        if not isinstance(data, (bytes, bytearray)) or not data:
            raise CanonSetError("canon image data must be non-empty bytes")

        if format not in SUPPORTED_CANON_FORMATS:
            raise CanonSetError(
                f"unsupported canon image format: {format}"
            )

        if not isinstance(source, str) or not source.strip():
            raise CanonSetError("canon source is required")

        entries = self._load_manifest()

        if len(entries) >= MAX_CANON_IMAGES:
            raise CanonSetError(
                f"canon set is full (max {MAX_CANON_IMAGES} images)"
            )

        entry_id = str(uuid4())
        filename = f"{entry_id}.{format}"

        self._dir.mkdir(parents=True, exist_ok=True)
        final_path = self._dir / filename
        temp_path = final_path.with_suffix(final_path.suffix + ".tmp")

        try:
            with open(temp_path, "wb") as handle:
                handle.write(bytes(data))
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_path, final_path)
        except OSError as exc:
            temp_path.unlink(missing_ok=True)
            raise CanonSetError(
                f"could not store canon bytes: {exc}"
            ) from exc

        entry = CanonImage(
            entry_id=entry_id,
            companion_id=self.companion_id,
            filename=filename,
            content_hash=hashlib.sha256(bytes(data)).hexdigest(),
            format=format,
            byte_size=len(data),
            source=source.strip(),
            created_at=datetime.now(timezone.utc),
        )

        try:
            self._save_manifest(entries + [entry])
        except CanonSetError:
            final_path.unlink(missing_ok=True)
            raise

        return entry

    def remove_image(self, entry_id):
        """Explicit user-only removal of one canon entry."""

        entries = self._load_manifest()
        remaining = [e for e in entries if e.entry_id != entry_id]

        if len(remaining) == len(entries):
            return False

        self._save_manifest(remaining)

        for entry in entries:
            if entry.entry_id == entry_id:
                (self._dir / entry.filename).unlink(missing_ok=True)

        return True

    def read_bytes(self, entry_id):
        """Verified canon bytes for one entry (None if absent)."""

        for entry in self._load_manifest():
            if entry.entry_id == entry_id:
                path = self._dir / entry.filename
                if not path.exists():
                    raise CanonSetError(
                        "canon entry references missing bytes"
                    )
                data = path.read_bytes()
                actual = hashlib.sha256(data).hexdigest()
                if actual != entry.content_hash:
                    raise CanonSetError(
                        "canon bytes do not match the stored record"
                    )
                return data

        return None

    def resolve_filenames(self, entry_ids):
        """Map canon entry ids to on-disk filenames (for provenance)."""

        by_id = {e.entry_id: e for e in self._load_manifest()}
        names = []
        for entry_id in entry_ids:
            entry = by_id.get(entry_id)
            if entry is None:
                raise CanonSetError(
                    f"canon entry not found: {entry_id}"
                )
            names.append(entry.filename)
        return tuple(names)
