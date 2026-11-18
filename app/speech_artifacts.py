"""Retained speech artifacts: one stored WAV per assistant turn.

Mirrors the image artifact store's crash-safe commit discipline
(bytes fsynced and renamed before the record, so a crash can only
leave orphan bytes, never a record without bytes). Artifacts live
under the companion data directory and are owned by conversation
messages through the durable speech link table; the bounded
retention cap prunes the oldest artifacts when exceeded.
"""

import hashlib
import json
import os
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from app.paths import companion_data_dir


MAX_SPEECH_BYTES = 64 * 1024 * 1024

DEFAULT_RETAINED_SPEECH_CAP = 100


class SpeechArtifactError(RuntimeError):
    """Retained speech artifact data is invalid or unreadable."""


@dataclass(frozen=True)
class SpeechProvenance:
    """How one retained speech artifact was generated."""

    provider_id: str
    model: str
    voice_id: str
    emotion: str | None = None
    seed: int | None = None
    generation_seconds: float | None = None

    def as_dict(self):
        return {
            "provider_id": self.provider_id,
            "model": self.model,
            "voice_id": self.voice_id,
            "emotion": self.emotion,
            "seed": self.seed,
            "generation_seconds": self.generation_seconds,
        }


@dataclass(frozen=True)
class SpeechArtifact:
    """One retained speech artifact and its durable record."""

    artifact_id: str
    companion_id: str
    filename: str
    content_hash: str
    byte_size: int
    duration_seconds: float | None
    provenance: SpeechProvenance
    created_at: datetime

    def as_dict(self):
        return {
            "artifact_id": self.artifact_id,
            "companion_id": self.companion_id,
            "filename": self.filename,
            "content_hash": self.content_hash,
            "byte_size": self.byte_size,
            "duration_seconds": self.duration_seconds,
            "provenance": self.provenance.as_dict(),
            "created_at": self.created_at.isoformat(),
        }


def _wav_duration_seconds(data):
    """Duration of RIFF/WAVE bytes from the fmt/data headers, or None."""

    import io
    import wave

    try:
        with wave.open(io.BytesIO(data)) as handle:
            frames = handle.getnframes()
            rate = handle.getframerate()
            if rate <= 0:
                return None
            return frames / rate
    except Exception:
        return None


class SpeechArtifactStore:
    """Durable store for one companion's retained speech artifacts."""

    def __init__(self, companion_id, root=None):
        if not isinstance(companion_id, str) or not companion_id.strip():
            raise SpeechArtifactError(
                "companion_id must be a non-empty string"
            )

        self.companion_id = companion_id.strip()

        if root is None:
            root = companion_data_dir(self.companion_id) / "speech"
        else:
            root = Path(root).expanduser()

        self.root = Path(root)
        self._speech_dir = self.root

    def _path_for(self, artifact_id, suffix):
        return self._speech_dir / f"{artifact_id}{suffix}"

    def store(
        self,
        *,
        data,
        provenance,
        artifact_id=None,
        created_at=None,
    ):
        """Store one WAV artifact: bytes first, record second.

        A crash between the two renames leaves orphan bytes with no
        record, which startup reconciliation cleans; the reverse is
        impossible.
        """

        data = bytes(data)

        if not data:
            raise SpeechArtifactError("speech data is empty")

        if len(data) > MAX_SPEECH_BYTES:
            raise SpeechArtifactError(
                "speech data exceeds the size limit"
            )

        if data[:4] != b"RIFF" or data[8:12] != b"WAVE":
            raise SpeechArtifactError(
                "speech data is not RIFF/WAVE audio"
            )

        if not isinstance(provenance, SpeechProvenance):
            raise SpeechArtifactError(
                "provenance must be a SpeechProvenance"
            )

        if artifact_id is None:
            artifact_id = str(uuid.uuid4())
        else:
            artifact_id = str(artifact_id).strip()
            if not artifact_id:
                raise SpeechArtifactError("artifact_id must not be blank")

        if created_at is None:
            created_at = datetime.now(timezone.utc)

        self._speech_dir.mkdir(parents=True, exist_ok=True)

        final_bytes_path = self._path_for(artifact_id, ".wav")
        if final_bytes_path.exists():
            raise SpeechArtifactError(
                "artifact id already has stored bytes"
            )

        record = SpeechArtifact(
            artifact_id=artifact_id,
            companion_id=self.companion_id,
            filename=final_bytes_path.name,
            content_hash=hashlib.sha256(data).hexdigest(),
            byte_size=len(data),
            duration_seconds=_wav_duration_seconds(data),
            provenance=provenance,
            created_at=created_at,
        )

        temp_bytes = final_bytes_path.with_suffix(".wav.tmp")
        try:
            with open(temp_bytes, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_bytes, final_bytes_path)
        except OSError as exc:
            temp_bytes.unlink(missing_ok=True)
            raise SpeechArtifactError(
                f"could not store speech bytes: {exc}"
            ) from exc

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
            raise SpeechArtifactError(
                f"could not store speech record: {exc}"
            ) from exc

        return record

    def load_record(self, artifact_id):
        """Load one artifact record, verifying stored bytes match it."""

        record_path = self._path_for(artifact_id, ".json")

        try:
            raw = json.loads(
                record_path.read_text(encoding="utf-8")
            )
        except (OSError, ValueError) as exc:
            raise SpeechArtifactError(
                f"speech record for {artifact_id!r} is unreadable"
            ) from exc

        try:
            provenance = SpeechProvenance(
                **raw["provenance"]
            )
            record = SpeechArtifact(
                artifact_id=raw["artifact_id"],
                companion_id=raw["companion_id"],
                filename=raw["filename"],
                content_hash=raw["content_hash"],
                byte_size=raw["byte_size"],
                duration_seconds=raw.get("duration_seconds"),
                provenance=provenance,
                created_at=datetime.fromisoformat(raw["created_at"]),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise SpeechArtifactError(
                f"speech record for {artifact_id!r} is malformed"
            ) from exc

        if record.artifact_id != artifact_id:
            raise SpeechArtifactError(
                "speech record identity does not match its id"
            )

        return record

    def read_bytes(self, artifact_id):
        """Read artifact bytes, failing closed on hash mismatch."""

        record = self.load_record(artifact_id)

        try:
            data = self._path_for(artifact_id, ".wav").read_bytes()
        except OSError as exc:
            raise SpeechArtifactError(
                f"speech bytes for {artifact_id!r} are unreadable"
            ) from exc

        if hashlib.sha256(data).hexdigest() != record.content_hash:
            raise SpeechArtifactError(
                "speech bytes do not match the stored hash"
            )

        return data

    def list_artifacts(self):
        """All stored artifacts, newest first."""

        records = []

        for record_path in sorted(
            self._speech_dir.glob("*.json")
        ):
            try:
                records.append(
                    self.load_record(record_path.stem)
                )
            except SpeechArtifactError:
                continue

        return tuple(
            sorted(
                records,
                key=lambda record: record.created_at,
                reverse=True,
            )
        )

    def delete(self, artifact_id):
        """Remove one artifact's bytes and record (cap eviction)."""

        removed = False

        for suffix in (".wav", ".json"):
            path = self._path_for(artifact_id, suffix)
            if path.exists():
                path.unlink()
                removed = True

        return removed

    def enforce_cap(self, cap=None):
        """Prune oldest artifacts beyond the retained-speech cap.

        Returns the artifact ids removed. The cap is a configuration
        value (roadmap retention policy), not an architectural
        constant; a non-positive cap disables pruning.
        """

        if cap is None:
            cap = DEFAULT_RETAINED_SPEECH_CAP

        if not isinstance(cap, int) or isinstance(cap, bool):
            raise SpeechArtifactError(
                "retained speech cap must be an integer"
            )

        if cap <= 0:
            return ()

        artifacts = self.list_artifacts()

        overflow = artifacts[cap:]

        removed = []

        for record in overflow:
            self.delete(record.artifact_id)
            removed.append(record.artifact_id)

        return tuple(removed)

    def reconcile_orphans(self):
        """Clean crash leftovers: temp files and bytes without records.

        Startup-safe and idempotent. The commit order guarantees a
        record always implies its bytes, so bytes without a record
        can only be crash leftovers.
        """

        removed = []

        if not self._speech_dir.exists():
            return tuple(removed)

        for temp_path in self._speech_dir.glob("*.tmp"):
            temp_path.unlink(missing_ok=True)
            removed.append(temp_path.name)

        record_ids = {
            path.stem
            for path in self._speech_dir.glob("*.json")
        }

        for bytes_path in self._speech_dir.glob("*.wav"):
            if bytes_path.stem not in record_ids:
                bytes_path.unlink(missing_ok=True)
                removed.append(bytes_path.name)

        return tuple(removed)
