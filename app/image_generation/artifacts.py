"""Durable image artifacts with full provenance.

An image artifact is the pair of (durable bytes, durable record).
The record is only committed after the bytes are durably written,
mirroring the transactional rule used for speech artifacts: a
committed record must never point at bytes that do not exist.

Bytes are content-addressed (sha256) so a corrupted or replaced file
is detectable on read, and so identical images are never duplicated
on disk.

Deletion policy: only the user deletes images (via the gallery).
Ordinary history cleanup must never call delete(); this module keeps
delete() separate and explicit for that reason.
"""

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
from uuid import uuid4

from app.paths import companion_data_dir


class ImageArtifactError(RuntimeError):
    """Durable image state cannot be committed or read safely."""


SUPPORTED_IMAGE_FORMATS = ("png", "jpg")

MAX_IMAGE_BYTES = 32 * 1024 * 1024


@dataclass(frozen=True)
class ImageProvenance:
    """How an image came to exist.

    Records enough to reproduce or audit a generation: which provider
    and model, the workflow version, the exact prompt and seed, and
    the presentation state the request carried.
    """

    provider_id: str
    model: str
    workflow_version: str
    prompt: str
    seed: int | None = None
    presentation_state: str | None = None
    reference_images: tuple = ()
    generation_seconds: float | None = None

    def __post_init__(self):
        for name in (
            "provider_id",
            "model",
            "workflow_version",
            "prompt",
        ):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise ImageArtifactError(f"{name} is required")

        if self.seed is not None and (
            isinstance(self.seed, bool)
            or not isinstance(self.seed, int)
            or self.seed < 0
        ):
            raise ImageArtifactError(
                "seed must be a non-negative integer or None"
            )

        if not isinstance(self.reference_images, tuple):
            raise ImageArtifactError(
                "reference_images must be a tuple"
            )


@dataclass(frozen=True)
class ImageArtifact:
    """The durable record of one stored image."""

    artifact_id: str
    companion_id: str
    filename: str
    content_hash: str
    format: str
    width: int
    height: int
    byte_size: int
    provenance: ImageProvenance
    created_at: datetime

    def as_dict(self):
        return {
            "artifact_id": self.artifact_id,
            "companion_id": self.companion_id,
            "filename": self.filename,
            "content_hash": self.content_hash,
            "format": self.format,
            "width": self.width,
            "height": self.height,
            "byte_size": self.byte_size,
            "created_at": self.created_at.isoformat(),
            "provenance": {
                "provider_id": self.provenance.provider_id,
                "model": self.provenance.model,
                "workflow_version": (
                    self.provenance.workflow_version
                ),
                "prompt": self.provenance.prompt,
                "seed": self.provenance.seed,
                "presentation_state": (
                    self.provenance.presentation_state
                ),
                "reference_images": list(
                    self.provenance.reference_images
                ),
                "generation_seconds": (
                    self.provenance.generation_seconds
                ),
            },
        }


def _validate_image_bytes(data):
    if not isinstance(data, (bytes, bytearray)):
        raise ImageArtifactError("image data must be bytes")

    if not data:
        raise ImageArtifactError("image data is empty")

    if len(data) > MAX_IMAGE_BYTES:
        raise ImageArtifactError(
            "image data exceeds the maximum accepted size"
        )

    # Fail closed on obviously non-image payloads so a provider bug
    # cannot store arbitrary bytes as an "image".
    if not (
        bytes(data[:8])
        == b"\x89PNG\r\n\x1a\n"
        or bytes(data[:3]) == b"\xff\xd8\xff"
    ):
        raise ImageArtifactError(
            "image data is not a recognized png or jpeg file"
        )


def _detect_format(data):
    if bytes(data[:8]) == b"\x89PNG\r\n\x1a\n":
        return "png"
    return "jpg"


class ImageArtifactStore:
    """Durable per-companion image artifact storage.

    Layout under the companion's data directory:

        images/<artifact_id>.<ext>    the bytes
        images/<artifact_id>.json     the record

    A record file only ever exists once its bytes are durable.
    """

    def __init__(self, companion_id, root=None):
        if not isinstance(companion_id, str) or not (
            companion_id.strip()
        ):
            raise ImageArtifactError("companion_id is required")

        self.companion_id = companion_id.strip()

        base = (
            Path(root)
            if root is not None
            else companion_data_dir(self.companion_id)
        )
        self._images_dir = base / "images"

    def _path_for(self, artifact_id, suffix):
        return self._images_dir / f"{artifact_id}{suffix}"

    def store(
        self,
        *,
        data,
        width,
        height,
        provenance,
        artifact_id=None,
        created_at=None,
    ):
        """Commit image bytes and their record atomically.

        Bytes are written to a temporary file, flushed, and renamed
        into place before the record is written the same way. If any
        step fails, no committed record exists.
        """

        _validate_image_bytes(data)

        if not isinstance(provenance, ImageProvenance):
            raise ImageArtifactError(
                "provenance must be an ImageProvenance"
            )

        for name, value in (
            ("width", width),
            ("height", height),
        ):
            if (
                isinstance(value, bool)
                or not isinstance(value, int)
                or value < 1
            ):
                raise ImageArtifactError(
                    f"{name} must be a positive integer"
                )

        if artifact_id is None:
            artifact_id = str(uuid4())
        elif not isinstance(artifact_id, str) or not artifact_id.strip():
            raise ImageArtifactError(
                "artifact_id must be a non-empty string"
            )

        if created_at is None:
            created_at = datetime.now(timezone.utc)

        self._images_dir.mkdir(
            parents=True,
            exist_ok=True,
        )

        image_format = _detect_format(data)
        extension = "png" if image_format == "png" else "jpg"

        final_bytes_path = self._path_for(artifact_id, f".{extension}")
        if final_bytes_path.exists():
            raise ImageArtifactError(
                "artifact id already has stored bytes"
            )

        record = ImageArtifact(
            artifact_id=artifact_id,
            companion_id=self.companion_id,
            filename=final_bytes_path.name,
            content_hash=hashlib.sha256(bytes(data)).hexdigest(),
            format=image_format,
            width=width,
            height=height,
            byte_size=len(data),
            provenance=provenance,
            created_at=created_at,
        )

        # 1. Bytes first: temp file, flush, fsync, atomic rename.
        temp_bytes = final_bytes_path.with_suffix(
            final_bytes_path.suffix + ".tmp"
        )
        try:
            with open(temp_bytes, "wb") as handle:
                handle.write(bytes(data))
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_bytes, final_bytes_path)
        except OSError as exc:
            temp_bytes.unlink(missing_ok=True)
            raise ImageArtifactError(
                f"could not store image bytes: {exc}"
            ) from exc

        # 2. Record second, same discipline. A crash before this
        #    rename leaves orphan bytes and no record, which startup
        #    reconciliation can clean; the reverse is impossible.
        record_path = self._path_for(artifact_id, ".json")
        temp_record = record_path.with_suffix(".json.tmp")
        try:
            with open(temp_record, "w", encoding="utf-8") as handle:
                json.dump(
                    record.as_dict(),
                    handle,
                    indent=2,
                    sort_keys=True,
                )
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_record, record_path)
        except OSError as exc:
            temp_record.unlink(missing_ok=True)
            final_bytes_path.unlink(missing_ok=True)
            raise ImageArtifactError(
                f"could not store image record: {exc}"
            ) from exc

        return record

    def load_record(self, artifact_id):
        """Read one artifact record, verifying the bytes match."""

        record_path = self._path_for(artifact_id, ".json")

        if not record_path.exists():
            return None

        try:
            payload = json.loads(
                record_path.read_text(encoding="utf-8")
            )
        except (OSError, json.JSONDecodeError) as exc:
            raise ImageArtifactError(
                f"image record is unreadable: {exc}"
            ) from exc

        provenance_payload = payload.get("provenance", {})

        provenance = ImageProvenance(
            provider_id=provenance_payload.get("provider_id", ""),
            model=provenance_payload.get("model", ""),
            workflow_version=provenance_payload.get(
                "workflow_version",
                "",
            ),
            prompt=provenance_payload.get("prompt", ""),
            seed=provenance_payload.get("seed"),
            presentation_state=provenance_payload.get(
                "presentation_state",
            ),
            reference_images=tuple(
                provenance_payload.get("reference_images", ())
            ),
            generation_seconds=provenance_payload.get(
                "generation_seconds",
            ),
        )

        artifact = ImageArtifact(
            artifact_id=payload["artifact_id"],
            companion_id=payload["companion_id"],
            filename=payload["filename"],
            content_hash=payload["content_hash"],
            format=payload["format"],
            width=payload["width"],
            height=payload["height"],
            byte_size=payload["byte_size"],
            provenance=provenance,
            created_at=datetime.fromisoformat(payload["created_at"]),
        )

        # Fail closed if the bytes disagree with the record.
        bytes_path = self._images_dir / artifact.filename
        if not bytes_path.exists():
            raise ImageArtifactError(
                "image record references missing bytes"
            )

        actual_hash = hashlib.sha256(bytes_path.read_bytes()).hexdigest()
        if actual_hash != artifact.content_hash:
            raise ImageArtifactError(
                "image bytes do not match the stored record"
            )

        return artifact

    def read_bytes(self, artifact_id):
        """Return verified bytes for one artifact."""

        artifact = self.load_record(artifact_id)

        if artifact is None:
            return None

        return (self._images_dir / artifact.filename).read_bytes()

    def list_artifacts(self):
        """All artifact records, newest first."""

        if not self._images_dir.exists():
            return ()

        records = []

        for record_path in sorted(
            self._images_dir.glob("*.json")
        ):
            artifact = self.load_record(
                record_path.stem
            )
            if artifact is not None:
                records.append(artifact)

        return tuple(
            sorted(
                records,
                key=lambda item: item.created_at,
                reverse=True,
            )
        )

    def delete(self, artifact_id):
        """Explicit user-only deletion of one artifact.

        Ordinary history cleanup must never call this. The camera
        roll has an independent lifecycle: images are removed only by
        an explicit user action through the gallery.
        """

        artifact = self.load_record(artifact_id)

        if artifact is None:
            return False

        (self._images_dir / artifact.filename).unlink(
            missing_ok=True
        )
        self._path_for(artifact_id, ".json").unlink(
            missing_ok=True
        )
        return True
