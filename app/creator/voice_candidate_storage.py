from dataclasses import dataclass
import json
import time
import os
from pathlib import Path
import shutil
import tempfile
import unicodedata
from uuid import (
    UUID,
    uuid4,
)

import soundfile as sf

from app.creator.creator_draft_storage import (
    CreatorDraftStorageError,
    CreatorDraftStore,
    normalize_creator_draft_id,
)
from app.creator.voice_candidates import (
    CreatorVoiceCandidateListing,
)
from app.creator.voice_identity import (
    CreatorVoiceCandidate,
    CreatorVoiceCandidateKind,
)


VOICE_CANDIDATE_DIRECTORY = (
    "voice-candidates"
)

VOICE_CANDIDATE_AUDIO_FILENAME = (
    "preview.wav"
)

VOICE_CANDIDATE_METADATA_FILENAME = (
    "metadata.json"
)

VOICE_CANDIDATE_SCHEMA_VERSION = 2

# Read-compatible schema versions (v1 lacked saved_at/keep metadata).
VOICE_CANDIDATE_SUPPORTED_SCHEMA_VERSIONS = frozenset({1, 2})

# Temporary candidate inventory cap: once a draft holds this many
# candidates, saving another culls the oldest non-kept ones down to
# this count. Kept ("maybe") candidates are never culled, so the cap
# is a ceiling for unpinned inventory, not a hard limit. Twelve is
# three 4-variant batches: a full list plus a new batch removes the
# oldest four unkept previews, and the browser warns before that
# happens (UX checklist #15).
VOICE_CANDIDATE_CULL_THRESHOLD = 12

_SUPPORTED_WAV_MEDIA_TYPES = frozenset(
    {
        "audio/wav",
        "audio/x-wav",
    }
)


class CreatorVoiceCandidateStorageError(
    RuntimeError
):
    """
    A temporary creator voice candidate could not be safely stored or read.
    """


def _required_text(
    value,
    *,
    field_name,
):
    if not isinstance(
        value,
        str,
    ):
        raise TypeError(
            f"{field_name} must be a string"
        )

    value = unicodedata.normalize(
        "NFKC",
        value,
    ).strip()

    if not value:
        raise ValueError(
            f"{field_name} is required"
        )

    return value


def normalize_creator_voice_candidate_id(
    candidate_id,
):
    """
    Normalize the storage-owned temporary candidate identifier.

    Provider adapters may expose the resulting UUID through
    CreatorVoiceCandidate. Filesystem paths never use arbitrary provider or
    browser input.
    """

    if not isinstance(
        candidate_id,
        str,
    ):
        raise TypeError(
            "candidate_id must be a string"
        )

    source = candidate_id.strip()

    try:
        parsed = UUID(
            source
        )
    except ValueError as exc:
        raise ValueError(
            "candidate_id must be a UUID"
        ) from exc

    return str(
        parsed
    )


def _candidate_kind(
    value,
):
    try:
        return (
            CreatorVoiceCandidateKind(
                value
            )
        )
    except (
        TypeError,
        ValueError,
    ) as exc:
        raise ValueError(
            "kind must be designed or cloned"
        ) from exc


def _media_type(
    value,
):
    value = (
        _required_text(
            value,
            field_name="media_type",
        )
        .casefold()
    )

    if value not in (
        _SUPPORTED_WAV_MEDIA_TYPES
    ):
        raise ValueError(
            "creator voice candidate currently "
            "requires WAV audio"
        )

    return value


@dataclass(frozen=True)
class StoredCreatorVoiceCandidate:
    """
    Infrastructure-side view of one draft-owned temporary voice candidate.

    listing is safe for the provider-neutral creator domain. audio_path,
    reference_text, and language remain infrastructure-side source material
    for audition and possible later acceptance/provisioning.

    The candidate is still temporary. This record does not create canonical
    identity or a runtime delivery profile.
    """

    listing: CreatorVoiceCandidateListing
    audio_path: Path
    reference_text: str
    language: str
    media_type: str

    def __post_init__(
        self,
    ):
        if not isinstance(
            self.listing,
            CreatorVoiceCandidateListing,
        ):
            raise TypeError(
                "listing must be a "
                "CreatorVoiceCandidateListing"
            )

        object.__setattr__(
            self,
            "audio_path",
            Path(
                self.audio_path
            ),
        )

        object.__setattr__(
            self,
            "reference_text",
            _required_text(
                self.reference_text,
                field_name="reference_text",
            ),
        )

        object.__setattr__(
            self,
            "language",
            _required_text(
                self.language,
                field_name="language",
            ),
        )

        object.__setattr__(
            self,
            "media_type",
            _media_type(
                self.media_type
            ),
        )


class CreatorVoiceCandidateStore:
    """
    Draft-owned temporary creator voice candidate storage.

    Candidates live underneath the owning CreatorDraftStore directory. Draft
    deletion therefore removes all temporary generated voice artifacts.

    The store assigns opaque UUID candidate identities. Provider adapters
    supply provider identity, provenance kind, presentation label, generated
    WAV bytes, and the exact text/language spoken by that audio.

    This layer does not generate voices, expose browser ids, accept a
    candidate as canonical, provision runtime delivery, or persist companion
    state.
    """

    def __init__(
        self,
        draft_store,
    ):
        if not isinstance(
            draft_store,
            CreatorDraftStore,
        ):
            raise TypeError(
                "draft_store must be a "
                "CreatorDraftStore"
            )

        self._draft_store = (
            draft_store
        )

    @property
    def draft_store(
        self,
    ):
        return self._draft_store

    def _require_draft_directory(
        self,
        draft_id,
    ):
        normalized = (
            normalize_creator_draft_id(
                draft_id
            )
        )

        try:
            draft = (
                self._draft_store.load(
                    normalized
                )
            )
        except FileNotFoundError:
            raise
        except CreatorDraftStorageError as exc:
            raise CreatorVoiceCandidateStorageError(
                "Owning creator draft could "
                "not be safely loaded"
            ) from exc

        if (
            draft.draft_id
            != normalized
        ):
            raise CreatorVoiceCandidateStorageError(
                "Owning creator draft identity "
                "does not match requested draft"
            )

        draft_dir = (
            self._draft_store.root
            / normalized
        )

        return (
            normalized,
            draft_dir,
        )

    def _candidates_directory(
        self,
        draft_id,
        *,
        create,
    ):
        normalized, draft_dir = (
            self._require_draft_directory(
                draft_id
            )
        )

        candidates_dir = (
            draft_dir
            / VOICE_CANDIDATE_DIRECTORY
        )

        if candidates_dir.exists():
            if (
                candidates_dir.is_symlink()
                or not candidates_dir.is_dir()
            ):
                raise (
                    CreatorVoiceCandidateStorageError(
                        "Creator voice candidate root "
                        "is not a safe directory"
                    )
                )

        elif create:
            candidates_dir.mkdir()

        else:
            raise FileNotFoundError(
                "Creator draft has no "
                "voice candidates"
            )

        if create:
            os.chmod(
                candidates_dir,
                0o700,
            )

        return (
            normalized,
            candidates_dir,
        )

    def _candidate_directory(
        self,
        draft_id,
        candidate_id,
    ):
        _draft_id, candidates_dir = (
            self._candidates_directory(
                draft_id,
                create=False,
            )
        )

        normalized_candidate_id = (
            normalize_creator_voice_candidate_id(
                candidate_id
            )
        )

        candidate_dir = (
            candidates_dir
            / normalized_candidate_id
        )

        if not candidate_dir.exists():
            raise FileNotFoundError(
                "Creator voice candidate "
                "does not exist: "
                f"{normalized_candidate_id}"
            )

        if (
            candidate_dir.is_symlink()
            or not candidate_dir.is_dir()
        ):
            raise CreatorVoiceCandidateStorageError(
                "Creator voice candidate path "
                "is not a safe directory"
            )

        return (
            normalized_candidate_id,
            candidate_dir,
        )

    def save_wav(
        self,
        draft_id,
        *,
        provider_id,
        kind,
        label,
        content,
        reference_text,
        language,
        media_type="audio/wav",
        keep=False,
        description="",
    ):
        saved_at = time.time()

        if not isinstance(
            content,
            bytes,
        ):
            raise TypeError(
                "content must be bytes"
            )

        if not content:
            raise ValueError(
                "audio content is required"
            )

        provider_id = (
            _required_text(
                provider_id,
                field_name="provider_id",
            )
        )

        kind = _candidate_kind(
            kind
        )

        label = _required_text(
            label,
            field_name="label",
        )

        reference_text = (
            _required_text(
                reference_text,
                field_name="reference_text",
            )
        )

        language = (
            _required_text(
                language,
                field_name="language",
            )
        )

        media_type = _media_type(
            media_type
        )

        _draft_id, candidates_dir = (
            self._candidates_directory(
                draft_id,
                create=True,
            )
        )

        candidate_id = str(
            uuid4()
        )

        candidate_dir = (
            candidates_dir
            / candidate_id
        )

        temporary_dir = Path(
            tempfile.mkdtemp(
                prefix=(
                    ".voice-candidate-"
                ),
                dir=candidates_dir,
            )
        )

        os.chmod(
            temporary_dir,
            0o700,
        )

        published = False

        try:
            audio_path = (
                temporary_dir
                / VOICE_CANDIDATE_AUDIO_FILENAME
            )

            with audio_path.open(
                "wb",
            ) as handle:
                handle.write(
                    content
                )
                handle.flush()
                os.fsync(
                    handle.fileno()
                )

            os.chmod(
                audio_path,
                0o600,
            )

            try:
                info = sf.info(
                    str(
                        audio_path
                    )
                )
            except Exception as exc:
                raise ValueError(
                    "candidate audio is not "
                    "a readable WAV file"
                ) from exc

            if (
                info.samplerate <= 0
                or info.frames <= 0
            ):
                raise ValueError(
                    "candidate WAV contains "
                    "no usable audio frames"
                )

            candidate = (
                CreatorVoiceCandidate(
                    provider_id=provider_id,
                    candidate_id=candidate_id,
                    kind=kind,
                )
            )

            listing = (
                CreatorVoiceCandidateListing(
                    candidate=candidate,
                    label=label,
                    saved_at=saved_at,
                    keep=bool(keep),
                    description=(
                        description
                        if isinstance(description, str)
                        else ""
                    ).strip(),
                )
            )

            metadata = {
                "schema_version": (
                    VOICE_CANDIDATE_SCHEMA_VERSION
                ),
                "provider_id": (
                    candidate.provider_id
                ),
                "candidate_id": (
                    candidate.candidate_id
                ),
                "kind": (
                    candidate.kind.value
                ),
                "label": (
                    listing.label
                ),
                "reference_text": (
                    reference_text
                ),
                "language": (
                    language
                ),
                "media_type": (
                    media_type
                ),
                "saved_at": (
                    saved_at
                ),
                "keep": (
                    bool(keep)
                ),
                "description": (
                    listing.description
                ),
            }

            metadata_path = (
                temporary_dir
                / VOICE_CANDIDATE_METADATA_FILENAME
            )

            with metadata_path.open(
                "w",
                encoding="utf-8",
            ) as handle:
                json.dump(
                    metadata,
                    handle,
                    ensure_ascii=False,
                    indent=2,
                    sort_keys=True,
                )
                handle.write(
                    "\n"
                )
                handle.flush()
                os.fsync(
                    handle.fileno()
                )

            os.chmod(
                metadata_path,
                0o600,
            )

            if candidate_dir.exists():
                raise (
                    CreatorVoiceCandidateStorageError(
                        "Generated creator voice "
                        "candidate id already exists"
                    )
                )

            os.replace(
                temporary_dir,
                candidate_dir,
            )

            published = True

            self._cull_to_threshold(
                draft_id,
                candidates_dir,
            )

            return StoredCreatorVoiceCandidate(
                listing=listing,
                audio_path=(
                    candidate_dir
                    / VOICE_CANDIDATE_AUDIO_FILENAME
                ),
                reference_text=(
                    reference_text
                ),
                language=language,
                media_type=media_type,
            )

        finally:
            if (
                not published
                and temporary_dir.exists()
            ):
                shutil.rmtree(
                    temporary_dir
                )

    def load(
        self,
        draft_id,
        candidate_id,
    ):
        (
            normalized_candidate_id,
            candidate_dir,
        ) = self._candidate_directory(
            draft_id,
            candidate_id,
        )

        metadata_path = (
            candidate_dir
            / VOICE_CANDIDATE_METADATA_FILENAME
        )

        audio_path = (
            candidate_dir
            / VOICE_CANDIDATE_AUDIO_FILENAME
        )

        for path, label in (
            (
                metadata_path,
                "metadata",
            ),
            (
                audio_path,
                "audio",
            ),
        ):
            if (
                not path.exists()
                or path.is_symlink()
                or not path.is_file()
            ):
                raise (
                    CreatorVoiceCandidateStorageError(
                        "Creator voice candidate "
                        f"{label} is missing or unsafe"
                    )
                )

        try:
            metadata = json.loads(
                metadata_path.read_text(
                    encoding="utf-8"
                )
            )
        except (
            OSError,
            UnicodeDecodeError,
            json.JSONDecodeError,
        ) as exc:
            raise CreatorVoiceCandidateStorageError(
                "Creator voice candidate metadata "
                "could not be read"
            ) from exc

        if not isinstance(
            metadata,
            dict,
        ):
            raise CreatorVoiceCandidateStorageError(
                "Creator voice candidate metadata "
                "must be an object"
            )

        expected_fields = {
            "schema_version",
            "provider_id",
            "candidate_id",
            "kind",
            "label",
            "reference_text",
            "language",
            "media_type",
        }

        optional_fields = {
            "saved_at",
            "keep",
            "description",
        }

        unknown = (
            set(metadata)
            - expected_fields
            - optional_fields
        )

        missing = (
            expected_fields
            - set(metadata)
        )

        if unknown:
            raise CreatorVoiceCandidateStorageError(
                "Creator voice candidate metadata "
                "contains unknown field: "
                + sorted(
                    unknown
                )[0]
            )

        if missing:
            raise CreatorVoiceCandidateStorageError(
                "Creator voice candidate metadata "
                "is missing field: "
                + sorted(
                    missing
                )[0]
            )

        if (
            metadata[
                "schema_version"
            ]
            not in (
                VOICE_CANDIDATE_SUPPORTED_SCHEMA_VERSIONS
            )
        ):
            raise CreatorVoiceCandidateStorageError(
                "Unsupported creator voice "
                "candidate schema_version"
            )

        if (
            metadata[
                "candidate_id"
            ]
            != normalized_candidate_id
        ):
            raise CreatorVoiceCandidateStorageError(
                "Creator voice candidate id does "
                "not match its storage directory"
            )

        try:
            candidate = (
                CreatorVoiceCandidate(
                    provider_id=(
                        metadata[
                            "provider_id"
                        ]
                    ),
                    candidate_id=(
                        metadata[
                            "candidate_id"
                        ]
                    ),
                    kind=(
                        metadata[
                            "kind"
                        ]
                    ),
                )
            )

            listing = (
                CreatorVoiceCandidateListing(
                    candidate=candidate,
                    label=(
                        metadata[
                            "label"
                        ]
                    ),
                    saved_at=float(
                        metadata.get(
                            "saved_at",
                            0.0,
                        )
                    ),
                    keep=bool(
                        metadata.get(
                            "keep",
                            False,
                        )
                    ),
                    description=str(
                        metadata.get(
                            "description",
                            "",
                        )
                    ),
                )
            )

            stored = (
                StoredCreatorVoiceCandidate(
                    listing=listing,
                    audio_path=audio_path,
                    reference_text=(
                        metadata[
                            "reference_text"
                        ]
                    ),
                    language=(
                        metadata[
                            "language"
                        ]
                    ),
                    media_type=(
                        metadata[
                            "media_type"
                        ]
                    ),
                )
            )

        except (
            TypeError,
            ValueError,
        ) as exc:
            raise CreatorVoiceCandidateStorageError(
                "Creator voice candidate metadata "
                "failed validation"
            ) from exc

        return stored

    def list(
        self,
        draft_id,
    ):
        try:
            _draft_id, candidates_dir = (
                self._candidates_directory(
                    draft_id,
                    create=False,
                )
            )
        except FileNotFoundError:
            self._require_draft_directory(
                draft_id
            )

            return ()

        stored = []

        for candidate_dir in sorted(
            candidates_dir.iterdir(),
            key=lambda path: path.name,
        ):
            try:
                candidate_id = (
                    normalize_creator_voice_candidate_id(
                        candidate_dir.name
                    )
                )
            except (
                TypeError,
                ValueError,
            ) as exc:
                raise CreatorVoiceCandidateStorageError(
                    "Unexpected entry in creator "
                    "voice candidate storage: "
                    f"{candidate_dir.name!r}"
                ) from exc

            if (
                candidate_dir.is_symlink()
                or not candidate_dir.is_dir()
            ):
                raise CreatorVoiceCandidateStorageError(
                    "Creator voice candidate path "
                    "is not a safe directory"
                )

            stored.append(
                self.load(
                    draft_id,
                    candidate_id,
                )
            )

        # Newest first: the browser shows the latest generated batch
        # at the top. saved_at ties fall back to candidate id for a
        # stable order; v1 records (saved_at 0.0) sort oldest.
        return tuple(
            sorted(
                stored,
                key=lambda item: (
                    -item.listing.saved_at,
                    item.listing.candidate.candidate_id,
                ),
            )
        )

    def set_keep(
        self,
        draft_id,
        candidate_id,
        keep,
    ):
        """Pin or unpin one candidate from automatic culling."""

        _normalized, candidate_dir = (
            self._candidate_directory(
                draft_id,
                candidate_id,
            )
        )

        metadata_path = (
            candidate_dir
            / VOICE_CANDIDATE_METADATA_FILENAME
        )

        try:
            metadata = json.loads(
                metadata_path.read_text(
                    encoding="utf-8"
                )
            )
        except (
            OSError,
            UnicodeDecodeError,
            json.JSONDecodeError,
        ) as exc:
            raise CreatorVoiceCandidateStorageError(
                "Creator voice candidate metadata "
                "could not be read"
            ) from exc

        if not isinstance(
            metadata,
            dict,
        ):
            raise CreatorVoiceCandidateStorageError(
                "Creator voice candidate metadata "
                "must be an object"
            )

        metadata["keep"] = bool(keep)

        temporary_path = metadata_path.with_suffix(
            ".json.tmp"
        )

        with temporary_path.open(
            "w",
            encoding="utf-8",
        ) as handle:
            json.dump(
                metadata,
                handle,
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            )
            handle.write("\n")
            handle.flush()
            os.fsync(
                handle.fileno()
            )

        os.replace(
            temporary_path,
            metadata_path,
        )

    def _cull_to_threshold(
        self,
        draft_id,
        candidates_dir,
    ):
        """
        Cull oldest non-kept candidates down to the inventory cap.

        Called after a successful save. Kept candidates and the newest
        unpinned ones survive; anything beyond the threshold in age
        order is deleted. Never raises for missing entries: culling is
        housekeeping and must not fail the save that triggered it.
        """

        try:
            stored = self.list(
                draft_id
            )
        except (
            OSError,
            CreatorVoiceCandidateStorageError,
        ):
            return

        if len(stored) <= VOICE_CANDIDATE_CULL_THRESHOLD:
            return

        candidates = sorted(
            stored,
            # Oldest unpinned first: keep-flagged items are excluded.
            key=lambda item: (
                item.listing.saved_at,
                item.listing.candidate.candidate_id,
            ),
        )

        excess = len(stored) - VOICE_CANDIDATE_CULL_THRESHOLD

        for item in candidates:
            if excess <= 0:
                break

            if item.listing.keep:
                continue

            try:
                shutil.rmtree(
                    candidates_dir
                    / item.listing.candidate.candidate_id
                )
            except OSError:
                continue

            excess -= 1

    def delete(
        self,
        draft_id,
        candidate_id,
    ):
        (
            normalized_candidate_id,
            candidate_dir,
        ) = self._candidate_directory(
            draft_id,
            candidate_id,
        )

        shutil.rmtree(
            candidate_dir
        )

        if candidate_dir.exists():
            raise CreatorVoiceCandidateStorageError(
                "Creator voice candidate directory "
                "still exists after deletion"
            )

        return normalized_candidate_id
