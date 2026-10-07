from dataclasses import dataclass
import json
import os
from pathlib import Path
import shutil
import tempfile
import unicodedata

from app.creator.creator_draft_storage import (
    CreatorDraftStorageError,
    CreatorDraftStore,
    normalize_creator_draft_id,
)
from app.creator.voice_candidate_storage import (
    StoredCreatorVoiceCandidate,
)
from app.creator.voice_identity import (
    CanonicalVoiceIdentity,
)


CANONICAL_VOICE_PARENT_DIRECTORY = "voice"
CANONICAL_VOICE_DIRECTORY = "canonical"

CANONICAL_VOICE_AUDIO_FILENAME = (
    "reference.wav"
)

CANONICAL_VOICE_TEXT_FILENAME = (
    "reference.txt"
)

CANONICAL_VOICE_METADATA_FILENAME = (
    "metadata.json"
)

CANONICAL_VOICE_ASSET_SCHEMA_VERSION = 1

CREATOR_CANONICAL_VOICE_DIRECTORY = (
    "canonical-voice"
)

_SUPPORTED_WAV_MEDIA_TYPES = frozenset(
    {
        "audio/wav",
        "audio/x-wav",
    }
)


class CanonicalVoiceAssetStorageError(
    RuntimeError
):
    """
    A companion-owned canonical voice asset could not be safely stored or read.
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
            "canonical voice asset currently "
            "requires WAV audio"
        )

    return value


@dataclass(frozen=True)
class CanonicalVoiceAsset:
    """
    Durable companion-owned source material for one accepted canonical voice.

    This asset preserves the exact reference audio, transcript, language, and
    accepted provenance required to reconstruct provider-specific delivery
    assets later.

    It is not itself a provider runtime voice id, delivery profile, model
    prompt, or provisioning result.
    """

    identity: CanonicalVoiceIdentity
    audio_path: Path
    reference_text: str
    language: str
    media_type: str

    def __post_init__(
        self,
    ):
        if not isinstance(
            self.identity,
            CanonicalVoiceIdentity,
        ):
            raise TypeError(
                "identity must be a "
                "CanonicalVoiceIdentity"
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


class CanonicalVoiceAssetStore:
    """
    Durable provider-neutral storage for one companion's canonical voice asset.

    Storage is rooted in the companion's durable data directory. The canonical
    voice's human-readable identity and provider provenance never determine a
    filesystem path.

    Promotion copies one explicitly accepted temporary Creator candidate into a
    fixed companion-owned location. It performs no provider provisioning and
    does not create a runtime delivery identity.
    """

    def __init__(
        self,
        companion_data_dir=None,
        *,
        _storage_root=None,
    ):
        if (
            companion_data_dir is None
        ) == (
            _storage_root is None
        ):
            raise ValueError(
                "exactly one canonical voice "
                "storage location is required"
            )

        if _storage_root is None:
            self.companion_data_dir = (
                Path(
                    companion_data_dir
                )
                .expanduser()
            )

            self._root = (
                self.companion_data_dir
                / CANONICAL_VOICE_PARENT_DIRECTORY
                / CANONICAL_VOICE_DIRECTORY
            )

        else:
            self.companion_data_dir = None

            self._root = (
                Path(
                    _storage_root
                )
                .expanduser()
            )

    @property
    def root(
        self,
    ):
        return self._root

    @classmethod
    def for_creator_draft(
        cls,
        draft_store,
        draft_id,
    ):
        """
        Bind canonical source storage to one durable unfinished Creator draft.

        The staging directory is owned by the draft lifetime. Explicit draft
        deletion therefore removes an accepted-but-unfinished canonical asset,
        while ordinary autosave/resume leaves it intact.
        """

        if not isinstance(
            draft_store,
            CreatorDraftStore,
        ):
            raise TypeError(
                "draft_store must be a "
                "CreatorDraftStore"
            )

        normalized = (
            normalize_creator_draft_id(
                draft_id
            )
        )

        try:
            draft = draft_store.load(
                normalized
            )
        except (
            OSError,
            CreatorDraftStorageError,
        ) as exc:
            raise CanonicalVoiceAssetStorageError(
                "Owning creator draft could "
                "not be safely loaded"
            ) from exc

        if draft.draft_id != normalized:
            raise CanonicalVoiceAssetStorageError(
                "Owning creator draft identity "
                "does not match requested draft"
            )

        draft_dir = (
            draft_store.root
            / normalized
        )

        return cls(
            _storage_root=(
                draft_dir
                / CREATOR_CANONICAL_VOICE_DIRECTORY
            )
        )

    def _validated_source(
        self,
        identity,
        candidate,
    ):
        if not isinstance(
            identity,
            CanonicalVoiceIdentity,
        ):
            raise TypeError(
                "identity must be a "
                "CanonicalVoiceIdentity"
            )

        if not isinstance(
            candidate,
            StoredCreatorVoiceCandidate,
        ):
            raise TypeError(
                "candidate must be a "
                "StoredCreatorVoiceCandidate"
            )

        source = (
            candidate
            .listing
            .candidate
        )

        if (
            source.provider_id
            != identity.source_provider_id
            or source.candidate_id
            != identity.source_candidate_id
            or source.kind
            is not identity.source_kind
        ):
            raise ValueError(
                "canonical voice identity provenance "
                "does not match source candidate"
            )

        audio_path = Path(
            candidate.audio_path
        )

        if (
            not audio_path.exists()
            or audio_path.is_symlink()
            or not audio_path.is_file()
        ):
            raise CanonicalVoiceAssetStorageError(
                "canonical voice source audio "
                "is missing or unsafe"
            )

        return (
            audio_path,
            _required_text(
                candidate.reference_text,
                field_name="reference_text",
            ),
            _required_text(
                candidate.language,
                field_name="language",
            ),
            _media_type(
                candidate.media_type
            ),
        )

    def _publish_asset(
        self,
        identity,
        *,
        source_audio,
        reference_text,
        language,
        media_type,
    ):
        if not isinstance(
            identity,
            CanonicalVoiceIdentity,
        ):
            raise TypeError(
                "identity must be a "
                "CanonicalVoiceIdentity"
            )

        source_audio = Path(
            source_audio
        )

        if (
            not source_audio.exists()
            or source_audio.is_symlink()
            or not source_audio.is_file()
        ):
            raise CanonicalVoiceAssetStorageError(
                "canonical voice source audio "
                "is missing or unsafe"
            )

        reference_text = (
            _required_text(
                reference_text,
                field_name="reference_text",
            )
        )

        language = _required_text(
            language,
            field_name="language",
        )

        media_type = _media_type(
            media_type
        )

        root = self.root
        parent = root.parent

        if (
            root.exists()
            or root.is_symlink()
        ):
            raise FileExistsError(
                "canonical voice asset already exists"
            )

        if parent.exists():
            if (
                parent.is_symlink()
                or not parent.is_dir()
            ):
                raise CanonicalVoiceAssetStorageError(
                    "canonical voice asset parent "
                    "is not a safe directory"
                )
        else:
            try:
                parent.mkdir()
            except OSError as exc:
                raise CanonicalVoiceAssetStorageError(
                    "canonical voice asset parent "
                    "could not be created"
                ) from exc

        os.chmod(
            parent,
            0o700,
        )

        temporary_dir = Path(
            tempfile.mkdtemp(
                prefix=".canonical-",
                dir=parent,
            )
        )

        published = False

        try:
            os.chmod(
                temporary_dir,
                0o700,
            )

            audio_path = (
                temporary_dir
                / CANONICAL_VOICE_AUDIO_FILENAME
            )

            text_path = (
                temporary_dir
                / CANONICAL_VOICE_TEXT_FILENAME
            )

            metadata_path = (
                temporary_dir
                / CANONICAL_VOICE_METADATA_FILENAME
            )

            shutil.copyfile(
                source_audio,
                audio_path,
            )

            text_path.write_text(
                reference_text,
                encoding="utf-8",
            )

            metadata = {
                "schema_version": (
                    CANONICAL_VOICE_ASSET_SCHEMA_VERSION
                ),
                "canonical_voice_id": (
                    identity.canonical_voice_id
                ),
                "source_provider_id": (
                    identity.source_provider_id
                ),
                "source_candidate_id": (
                    identity.source_candidate_id
                ),
                "source_kind": (
                    identity.source_kind.value
                ),
                "language": language,
                "media_type": media_type,
            }

            metadata_path.write_text(
                json.dumps(
                    metadata,
                    indent=2,
                    sort_keys=True,
                )
                + "\n",
                encoding="utf-8",
            )

            os.chmod(
                audio_path,
                0o600,
            )

            os.chmod(
                text_path,
                0o600,
            )

            os.chmod(
                metadata_path,
                0o600,
            )

            try:
                os.replace(
                    temporary_dir,
                    root,
                )
            except OSError:
                if (
                    root.exists()
                    or root.is_symlink()
                ):
                    raise FileExistsError(
                        "canonical voice asset "
                        "already exists"
                    )

                raise

            published = True

            return self.load()

        except (
            FileExistsError,
            TypeError,
            ValueError,
            CanonicalVoiceAssetStorageError,
        ):
            raise

        except OSError as exc:
            raise CanonicalVoiceAssetStorageError(
                "canonical voice asset could "
                "not be stored"
            ) from exc

        finally:
            if (
                not published
                and temporary_dir.exists()
            ):
                shutil.rmtree(
                    temporary_dir
                )

    def promote(
        self,
        identity,
        candidate,
    ):
        """
        Copy one accepted temporary candidate into canonical source storage.

        The store location determines lifetime: Creator-draft staging remains
        draft-owned, while the finished companion location is durable.
        Publication is atomic at the canonical directory boundary.
        """

        (
            source_audio,
            reference_text,
            language,
            media_type,
        ) = self._validated_source(
            identity,
            candidate,
        )

        return self._publish_asset(
            identity,
            source_audio=source_audio,
            reference_text=reference_text,
            language=language,
            media_type=media_type,
        )

    def publish_to_companion_data_dir(
        self,
        companion_data_dir,
    ):
        """
        Publish an already accepted canonical source into finished companion
        storage without changing canonical identity or provider provenance.

        This copies canonical source material only. It performs no runtime
        delivery provisioning and does not remove the source staging asset.
        """

        source = self.load()

        companion_data_dir = (
            Path(
                companion_data_dir
            )
            .expanduser()
        )

        if (
            not companion_data_dir.exists()
            or companion_data_dir.is_symlink()
            or not companion_data_dir.is_dir()
        ):
            raise CanonicalVoiceAssetStorageError(
                "companion data directory "
                "is missing or unsafe"
            )

        target = CanonicalVoiceAssetStore(
            companion_data_dir
        )

        return target._publish_asset(
            source.identity,
            source_audio=(
                source.audio_path
            ),
            reference_text=(
                source.reference_text
            ),
            language=(
                source.language
            ),
            media_type=(
                source.media_type
            ),
        )

    def discard(
        self,
        identity,
    ):
        """
        Remove this exact canonical asset.

        This is used only to roll back unfinished Creator-draft staging when
        the corresponding Voice Setup resolution cannot be durably persisted.
        Finished companion assets are not discarded by Creator cleanup.
        """

        if not isinstance(
            identity,
            CanonicalVoiceIdentity,
        ):
            raise TypeError(
                "identity must be a "
                "CanonicalVoiceIdentity"
            )

        try:
            stored = self.load()
        except FileNotFoundError:
            return False

        if stored.identity != identity:
            raise ValueError(
                "canonical voice asset identity "
                "does not match discard request"
            )

        root = self.root

        try:
            shutil.rmtree(
                root
            )
        except OSError as exc:
            raise CanonicalVoiceAssetStorageError(
                "canonical voice asset could "
                "not be discarded"
            ) from exc

        if root.exists():
            raise CanonicalVoiceAssetStorageError(
                "canonical voice asset still "
                "exists after discard"
            )

        return True

    def load(
        self,
    ):
        root = self.root

        if (
            not root.exists()
            or root.is_symlink()
            or not root.is_dir()
        ):
            raise FileNotFoundError(
                "canonical voice asset "
                "does not exist"
            )

        metadata_path = (
            root
            / CANONICAL_VOICE_METADATA_FILENAME
        )

        audio_path = (
            root
            / CANONICAL_VOICE_AUDIO_FILENAME
        )

        text_path = (
            root
            / CANONICAL_VOICE_TEXT_FILENAME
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
            (
                text_path,
                "reference transcript",
            ),
        ):
            if (
                not path.exists()
                or path.is_symlink()
                or not path.is_file()
            ):
                raise CanonicalVoiceAssetStorageError(
                    "canonical voice asset "
                    f"{label} is missing or unsafe"
                )

        try:
            metadata = json.loads(
                metadata_path.read_text(
                    encoding="utf-8"
                )
            )

            reference_text = (
                text_path.read_text(
                    encoding="utf-8"
                )
            )

        except (
            OSError,
            UnicodeDecodeError,
            json.JSONDecodeError,
        ) as exc:
            raise CanonicalVoiceAssetStorageError(
                "canonical voice asset could "
                "not be read"
            ) from exc

        if not isinstance(
            metadata,
            dict,
        ):
            raise CanonicalVoiceAssetStorageError(
                "canonical voice metadata "
                "must be an object"
            )

        expected_fields = {
            "schema_version",
            "canonical_voice_id",
            "source_provider_id",
            "source_candidate_id",
            "source_kind",
            "language",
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
            raise CanonicalVoiceAssetStorageError(
                "canonical voice metadata "
                "contains unknown field: "
                + sorted(
                    unknown
                )[0]
            )

        if missing:
            raise CanonicalVoiceAssetStorageError(
                "canonical voice metadata "
                "is missing field: "
                + sorted(
                    missing
                )[0]
            )

        if (
            metadata[
                "schema_version"
            ]
            != CANONICAL_VOICE_ASSET_SCHEMA_VERSION
        ):
            raise CanonicalVoiceAssetStorageError(
                "unsupported canonical voice "
                "asset schema_version"
            )

        try:
            identity = (
                CanonicalVoiceIdentity(
                    canonical_voice_id=(
                        metadata[
                            "canonical_voice_id"
                        ]
                    ),
                    source_provider_id=(
                        metadata[
                            "source_provider_id"
                        ]
                    ),
                    source_candidate_id=(
                        metadata[
                            "source_candidate_id"
                        ]
                    ),
                    source_kind=(
                        metadata[
                            "source_kind"
                        ]
                    ),
                )
            )

            return CanonicalVoiceAsset(
                identity=identity,
                audio_path=audio_path,
                reference_text=(
                    reference_text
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

        except (
            TypeError,
            ValueError,
        ) as exc:
            raise CanonicalVoiceAssetStorageError(
                "canonical voice metadata "
                "failed validation"
            ) from exc
