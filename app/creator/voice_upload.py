from dataclasses import dataclass
import json
import os
from pathlib import Path
import shutil
import tempfile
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
from app.creator.voice_clone import (
    CreatorVoiceCloneSample,
)


VOICE_UPLOAD_DIRECTORY = "voice-uploads"
VOICE_UPLOAD_AUDIO_FILENAME = "reference.wav"
VOICE_UPLOAD_METADATA_FILENAME = "metadata.json"
VOICE_UPLOAD_SCHEMA_VERSION = 1

_SUPPORTED_WAV_MEDIA_TYPES = frozenset(
    {
        "audio/wav",
        "audio/x-wav",
    }
)


class CreatorVoiceUploadStorageError(
    RuntimeError
):
    """
    A creator voice upload could not be safely stored or read.
    """


def normalize_creator_voice_upload_id(
    upload_id,
):
    if not isinstance(
        upload_id,
        str,
    ):
        raise TypeError(
            "upload_id must be a string"
        )

    source = upload_id.strip()

    try:
        parsed = UUID(
            source
        )
    except ValueError as exc:
        raise ValueError(
            "upload_id must be a UUID"
        ) from exc

    return str(
        parsed
    )


@dataclass(frozen=True)
class StoredCreatorVoiceUpload:
    """
    Infrastructure-side view of one durable creator-scoped upload.

    sample is safe to pass into the provider-neutral creator domain.
    audio_path is intentionally infrastructure-only and must not be
    serialized into creator state or exposed to the browser.
    """

    sample: CreatorVoiceCloneSample
    audio_path: Path

    def __post_init__(
        self,
    ):
        if not isinstance(
            self.sample,
            CreatorVoiceCloneSample,
        ):
            raise TypeError(
                "sample must be a "
                "CreatorVoiceCloneSample"
            )

        object.__setattr__(
            self,
            "audio_path",
            Path(
                self.audio_path
            ),
        )


class CreatorVoiceUploadStore:
    """
    Durable creator-scoped storage for uploaded clone reference audio.

    Uploads live underneath their owning CreatorDraftStore directory so
    normal draft deletion also removes every upload owned by that draft.

    This implementation currently accepts WAV input. That transport/storage
    capability does not restrict the provider-neutral clone domain from
    supporting other audio formats through future ingestion adapters.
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
            raise CreatorVoiceUploadStorageError(
                "Owning creator draft could "
                "not be safely loaded"
            ) from exc

        if (
            draft.draft_id
            != normalized
        ):
            raise CreatorVoiceUploadStorageError(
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

    def _uploads_directory(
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

        uploads_dir = (
            draft_dir
            / VOICE_UPLOAD_DIRECTORY
        )

        if uploads_dir.exists():
            if (
                uploads_dir.is_symlink()
                or not uploads_dir.is_dir()
            ):
                raise (
                    CreatorVoiceUploadStorageError(
                        "Creator voice upload root "
                        "is not a safe directory"
                    )
                )
        elif create:
            uploads_dir.mkdir()
        else:
            raise FileNotFoundError(
                "Creator draft has no "
                "voice uploads"
            )

        if create:
            os.chmod(
                uploads_dir,
                0o700,
            )

        return (
            normalized,
            uploads_dir,
        )

    def _upload_directory(
        self,
        draft_id,
        upload_id,
    ):
        _draft_id, uploads_dir = (
            self._uploads_directory(
                draft_id,
                create=False,
            )
        )

        normalized_upload_id = (
            normalize_creator_voice_upload_id(
                upload_id
            )
        )

        upload_dir = (
            uploads_dir
            / normalized_upload_id
        )

        if not upload_dir.exists():
            raise FileNotFoundError(
                "Creator voice upload "
                "does not exist: "
                f"{normalized_upload_id}"
            )

        if (
            upload_dir.is_symlink()
            or not upload_dir.is_dir()
        ):
            raise CreatorVoiceUploadStorageError(
                "Creator voice upload path "
                "is not a safe directory"
            )

        return (
            normalized_upload_id,
            upload_dir,
        )

    def save_wav(
        self,
        draft_id,
        *,
        content,
        original_filename,
        media_type="audio/wav",
    ):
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

        if not isinstance(
            media_type,
            str,
        ):
            raise TypeError(
                "media_type must be a string"
            )

        media_type = (
            media_type
            .strip()
            .casefold()
        )

        if (
            media_type
            not in _SUPPORTED_WAV_MEDIA_TYPES
        ):
            raise ValueError(
                "creator voice upload currently "
                "requires WAV audio"
            )

        _draft_id, uploads_dir = (
            self._uploads_directory(
                draft_id,
                create=True,
            )
        )

        upload_id = str(
            uuid4()
        )

        upload_dir = (
            uploads_dir
            / upload_id
        )

        temporary_dir = Path(
            tempfile.mkdtemp(
                prefix=".voice-upload-",
                dir=uploads_dir,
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
                / VOICE_UPLOAD_AUDIO_FILENAME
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
                    "uploaded audio is not "
                    "a readable WAV file"
                ) from exc

            if (
                info.samplerate <= 0
                or info.frames <= 0
            ):
                raise ValueError(
                    "uploaded WAV contains "
                    "no usable audio frames"
                )

            duration_seconds = (
                float(
                    info.frames
                )
                / float(
                    info.samplerate
                )
            )

            sample = (
                CreatorVoiceCloneSample(
                    upload_id=upload_id,
                    original_filename=(
                        original_filename
                    ),
                    duration_seconds=(
                        duration_seconds
                    ),
                    media_type=media_type,
                )
            )

            metadata = {
                "schema_version": (
                    VOICE_UPLOAD_SCHEMA_VERSION
                ),
                "upload_id": (
                    sample.upload_id
                ),
                "original_filename": (
                    sample.original_filename
                ),
                "duration_seconds": (
                    sample.duration_seconds
                ),
                "media_type": (
                    sample.media_type
                ),
            }

            metadata_path = (
                temporary_dir
                / VOICE_UPLOAD_METADATA_FILENAME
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

            if upload_dir.exists():
                raise (
                    CreatorVoiceUploadStorageError(
                        "Generated creator voice "
                        "upload id already exists"
                    )
                )

            os.replace(
                temporary_dir,
                upload_dir,
            )

            published = True

            return StoredCreatorVoiceUpload(
                sample=sample,
                audio_path=(
                    upload_dir
                    / VOICE_UPLOAD_AUDIO_FILENAME
                ),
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
        upload_id,
    ):
        normalized_upload_id, upload_dir = (
            self._upload_directory(
                draft_id,
                upload_id,
            )
        )

        metadata_path = (
            upload_dir
            / VOICE_UPLOAD_METADATA_FILENAME
        )

        audio_path = (
            upload_dir
            / VOICE_UPLOAD_AUDIO_FILENAME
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
                    CreatorVoiceUploadStorageError(
                        "Creator voice upload "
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
            raise CreatorVoiceUploadStorageError(
                "Creator voice upload metadata "
                "could not be read"
            ) from exc

        if not isinstance(
            metadata,
            dict,
        ):
            raise CreatorVoiceUploadStorageError(
                "Creator voice upload metadata "
                "must be an object"
            )

        expected_fields = {
            "schema_version",
            "upload_id",
            "original_filename",
            "duration_seconds",
            "media_type",
        }

        unknown = (
            set(metadata)
            - expected_fields
        )

        missing = (
            expected_fields
            - set(metadata)
        )

        if unknown:
            raise CreatorVoiceUploadStorageError(
                "Creator voice upload metadata "
                "contains unknown field: "
                + sorted(
                    unknown
                )[0]
            )

        if missing:
            raise CreatorVoiceUploadStorageError(
                "Creator voice upload metadata "
                "is missing field: "
                + sorted(
                    missing
                )[0]
            )

        if (
            metadata[
                "schema_version"
            ]
            != VOICE_UPLOAD_SCHEMA_VERSION
        ):
            raise CreatorVoiceUploadStorageError(
                "Unsupported creator voice "
                "upload schema_version"
            )

        if (
            metadata[
                "upload_id"
            ]
            != normalized_upload_id
        ):
            raise CreatorVoiceUploadStorageError(
                "Creator voice upload id does "
                "not match its storage directory"
            )

        try:
            sample = (
                CreatorVoiceCloneSample(
                    upload_id=(
                        metadata[
                            "upload_id"
                        ]
                    ),
                    original_filename=(
                        metadata[
                            "original_filename"
                        ]
                    ),
                    duration_seconds=(
                        metadata[
                            "duration_seconds"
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
            raise CreatorVoiceUploadStorageError(
                "Creator voice upload metadata "
                "failed validation"
            ) from exc

        return StoredCreatorVoiceUpload(
            sample=sample,
            audio_path=audio_path,
        )

    def delete(
        self,
        draft_id,
        upload_id,
    ):
        normalized_upload_id, upload_dir = (
            self._upload_directory(
                draft_id,
                upload_id,
            )
        )

        shutil.rmtree(
            upload_dir
        )

        if upload_dir.exists():
            raise CreatorVoiceUploadStorageError(
                "Creator voice upload directory "
                "still exists after deletion"
            )

        return normalized_upload_id
