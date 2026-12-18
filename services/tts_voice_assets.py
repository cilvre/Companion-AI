"""Canonical Qwen voice asset storage for the TTS service."""

from dataclasses import dataclass
import json
import os
from pathlib import Path
import shutil
import tempfile

from tts_constants import (
    PROVISIONING_RECEIPT_FILENAME,
    PROVISIONING_RECEIPT_SCHEMA_VERSION,
    VOICE_ASSET_SCHEMA_VERSION,
)
from tts_errors import (
    QwenServiceRequestError,
    QwenVoiceAssetError,
    QwenVoiceAssetNotFound,
    QwenVoiceProvisioningConflict,
    QwenVoiceProvisioningError,
)
from tts_validation import (
    _operation_id,
    _required_text,
    _voice_id,
)
from tts_provisioning import (
    _provisioned_voice_id,
    _provisioning_audio,
    _provisioning_media_type,
    _provisioning_source_digest,
)


def _default_companion_data_home():
    configured = os.environ.get(
        "COMPANION_DATA_HOME"
    )

    if configured:
        return (
            Path(configured)
            .expanduser()
            .resolve()
        )

    xdg_data_home = os.environ.get(
        "XDG_DATA_HOME"
    )

    if xdg_data_home:
        return (
            Path(xdg_data_home)
            .expanduser()
            .resolve()
            / "companion-ai"
        )

    return (
        Path.home()
        / ".local"
        / "share"
        / "companion-ai"
    )


def default_voice_root():
    return (
        _default_companion_data_home()
        / "speech"
        / "qwen"
        / "voices"
    )


@dataclass(frozen=True)
class QwenVoiceAsset:
    voice_id: str
    reference_audio: Path
    reference_text: str
    language: str
    speaker_embedding_path: Path | None = None

    def __post_init__(
        self,
    ):
        object.__setattr__(
            self,
            "voice_id",
            _voice_id(
                self.voice_id
            ),
        )

        audio = Path(
            self.reference_audio
        )

        object.__setattr__(
            self,
            "reference_audio",
            audio,
        )

        reference_text = (
            self.reference_text
        )

        if not isinstance(
            reference_text,
            str,
        ):
            raise QwenVoiceAssetError(
                "reference text must be a string"
            )

        reference_text = (
            reference_text.strip()
        )

        if not reference_text:
            raise QwenVoiceAssetError(
                "reference text is required"
            )

        object.__setattr__(
            self,
            "reference_text",
            reference_text,
        )

        language = self.language

        if not isinstance(
            language,
            str,
        ):
            raise QwenVoiceAssetError(
                "voice language must be a string"
            )

        language = language.strip()

        if not language:
            raise QwenVoiceAssetError(
                "voice language is required"
            )

        object.__setattr__(
            self,
            "language",
            language,
        )

        embedding_path = (
            self.speaker_embedding_path
        )

        if embedding_path is not None:
            embedding_path = Path(
                embedding_path
            ).expanduser()

            if not embedding_path.is_file():
                raise QwenVoiceAssetError(
                    "Qwen voice speaker embedding"
                    f" file is missing for"
                    f" {self.voice_id!r}"
                )

        object.__setattr__(
            self,
            "speaker_embedding_path",
            embedding_path,
        )


class QwenVoiceAssetStore:
    """
    Durable canonical Qwen runtime voice assets.

    The durable format intentionally contains reference audio and its exact
    transcript rather than serialized qwen_tts prompt tensors. The external
    runtime model reconstructs and caches its own full-ICL prompt.
    """

    def __init__(
        self,
        root,
    ):
        self.root = (
            Path(root)
            .expanduser()
        )

    def voice_directory(
        self,
        voice_id,
    ):
        voice_id = _voice_id(
            voice_id
        )

        return (
            self.root
            / voice_id
        )

    def load(
        self,
        voice_id,
    ):
        voice_id = _voice_id(
            voice_id
        )

        voice_dir = (
            self.voice_directory(
                voice_id
            )
        )

        metadata_path = (
            voice_dir
            / "metadata.json"
        )

        reference_audio = (
            voice_dir
            / "reference.wav"
        )

        reference_text_path = (
            voice_dir
            / "reference.txt"
        )

        speaker_embedding = (
            voice_dir
            / "xvec.npy"
        )

        missing = [
            path.name
            for path in (
                metadata_path,
                reference_audio,
                reference_text_path,
            )
            if not path.is_file()
        ]

        if missing:
            raise QwenVoiceAssetNotFound(
                "Qwen voice asset is incomplete "
                f"for {voice_id!r}: "
                + ", ".join(
                    missing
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
            raise QwenVoiceAssetError(
                "Qwen voice metadata could "
                "not be read"
            ) from exc

        if not isinstance(
            metadata,
            dict,
        ):
            raise QwenVoiceAssetError(
                "Qwen voice metadata must "
                "be an object"
            )

        expected_fields = {
            "schema_version",
            "provider_id",
            "voice_id",
            "language",
        }

        unknown = (
            set(metadata)
            - expected_fields
        )

        missing_metadata = (
            expected_fields
            - set(metadata)
        )

        if unknown:
            raise QwenVoiceAssetError(
                "Unsupported Qwen voice metadata "
                "field: "
                + ", ".join(
                    sorted(
                        unknown
                    )
                )
            )

        if missing_metadata:
            raise QwenVoiceAssetError(
                "Qwen voice metadata is missing: "
                + ", ".join(
                    sorted(
                        missing_metadata
                    )
                )
            )

        if (
            metadata["schema_version"]
            != VOICE_ASSET_SCHEMA_VERSION
        ):
            raise QwenVoiceAssetError(
                "Unsupported Qwen voice asset "
                "schema_version"
            )

        if metadata["provider_id"] != "qwen":
            raise QwenVoiceAssetError(
                "Qwen voice metadata provider_id "
                "must be 'qwen'"
            )

        if metadata["voice_id"] != voice_id:
            raise QwenVoiceAssetError(
                "Qwen voice metadata voice_id "
                "does not match requested voice"
            )

        try:
            reference_text = (
                reference_text_path
                .read_text(
                    encoding="utf-8"
                )
            )
        except (
            OSError,
            UnicodeDecodeError,
        ) as exc:
            raise QwenVoiceAssetError(
                "Qwen voice reference transcript "
                "could not be read"
            ) from exc

        return QwenVoiceAsset(
            voice_id=voice_id,
            reference_audio=(
                reference_audio
            ),
            reference_text=(
                reference_text
            ),
            language=metadata[
                "language"
            ],
            speaker_embedding_path=(
                speaker_embedding
                if speaker_embedding.is_file()
                else None
            ),
        )

    def _load_provisioning_replay(
        self,
        *,
        operation_id,
        voice_id,
        source_digest,
    ):
        voice_dir = (
            self.voice_directory(
                voice_id
            )
        )

        if (
            voice_dir.is_symlink()
            or not voice_dir.is_dir()
        ):
            raise QwenVoiceProvisioningError(
                "Provisioned runtime voice "
                "identity is not a safe "
                "provider-owned directory"
            )

        receipt_path = (
            voice_dir
            / PROVISIONING_RECEIPT_FILENAME
        )

        if (
            not receipt_path.exists()
            or receipt_path.is_symlink()
            or not receipt_path.is_file()
        ):
            raise QwenVoiceProvisioningError(
                "Provisioned runtime voice "
                "identity has no safe "
                "provisioning receipt"
            )

        try:
            receipt = json.loads(
                receipt_path.read_text(
                    encoding="utf-8"
                )
            )
        except (
            OSError,
            UnicodeDecodeError,
            json.JSONDecodeError,
        ) as exc:
            raise QwenVoiceAssetError(
                "Qwen provisioning receipt "
                "could not be read"
            ) from exc

        expected_fields = {
            "schema_version",
            "provider_id",
            "operation_id",
            "voice_id",
            "source_digest",
        }

        if not isinstance(
            receipt,
            dict,
        ):
            raise QwenVoiceAssetError(
                "Qwen provisioning receipt "
                "must be an object"
            )

        if (
            set(receipt)
            != expected_fields
        ):
            raise QwenVoiceAssetError(
                "Qwen provisioning receipt "
                "has an unsupported shape"
            )

        if (
            receipt[
                "schema_version"
            ]
            != PROVISIONING_RECEIPT_SCHEMA_VERSION
            or receipt[
                "provider_id"
            ]
            != "qwen"
            or receipt[
                "voice_id"
            ]
            != voice_id
            or receipt[
                "operation_id"
            ]
            != operation_id
        ):
            raise QwenVoiceAssetError(
                "Qwen provisioning receipt "
                "identity is invalid"
            )

        try:
            stored = self.load(
                voice_id
            )
        except QwenVoiceAssetNotFound as exc:
            raise QwenVoiceProvisioningError(
                "Provisioned runtime voice "
                "asset is incomplete"
            ) from exc

        try:
            stored_audio = (
                stored
                .reference_audio
                .read_bytes()
            )
        except OSError as exc:
            raise QwenVoiceAssetError(
                "Qwen voice reference audio "
                "could not be read"
            ) from exc

        stored_digest = (
            _provisioning_source_digest(
                audio=stored_audio,
                reference_text=(
                    stored.reference_text
                ),
                language=(
                    stored.language
                ),
            )
        )

        if (
            receipt[
                "source_digest"
            ]
            != stored_digest
        ):
            raise QwenVoiceAssetError(
                "Qwen provisioned voice "
                "does not match its receipt"
            )

        if (
            source_digest
            != stored_digest
        ):
            raise QwenVoiceProvisioningConflict(
                "operation_id was already "
                "provisioned with different "
                "source material"
            )

        return stored

    def provision(
        self,
        *,
        operation_id,
        audio,
        reference_text,
        language,
        media_type,
    ):
        """
        Atomically materialize one provider-owned runtime voice asset.

        The operation id is provider idempotency state only. Runtime voice
        identity is derived from that opaque operation identity, never from
        human companion or canonical voice names. Replays succeed only when
        the exact normalized source material matches the first publication.
        """

        operation_id = _operation_id(
            operation_id
        )

        audio = _provisioning_audio(
            audio
        )

        reference_text = _required_text(
            reference_text,
            field_name="reference_text",
        )

        language = _required_text(
            language,
            field_name="language",
        )

        _provisioning_media_type(
            media_type
        )

        voice_id = (
            _provisioned_voice_id(
                operation_id
            )
        )

        source_digest = (
            _provisioning_source_digest(
                audio=audio,
                reference_text=(
                    reference_text
                ),
                language=language,
            )
        )

        voice_dir = (
            self.voice_directory(
                voice_id
            )
        )

        try:
            if self.root.exists():
                if (
                    self.root.is_symlink()
                    or not self.root.is_dir()
                ):
                    raise (
                        QwenVoiceProvisioningError(
                            "Qwen voice root is not "
                            "a safe directory"
                        )
                    )
            else:
                self.root.mkdir(
                    parents=True,
                    exist_ok=True,
                )

            os.chmod(
                self.root,
                0o700,
            )

        except QwenVoiceProvisioningError:
            raise

        except OSError as exc:
            raise QwenVoiceProvisioningError(
                "Qwen voice root could not "
                "be prepared"
            ) from exc

        if (
            voice_dir.exists()
            or voice_dir.is_symlink()
        ):
            return (
                self
                ._load_provisioning_replay(
                    operation_id=(
                        operation_id
                    ),
                    voice_id=voice_id,
                    source_digest=(
                        source_digest
                    ),
                )
            )

        temporary_dir = Path(
            tempfile.mkdtemp(
                prefix=(
                    ".provisioning-"
                ),
                dir=self.root,
            )
        )

        published = False

        try:
            os.chmod(
                temporary_dir,
                0o700,
            )

            reference_audio = (
                temporary_dir
                / "reference.wav"
            )

            reference_text_path = (
                temporary_dir
                / "reference.txt"
            )

            metadata_path = (
                temporary_dir
                / "metadata.json"
            )

            receipt_path = (
                temporary_dir
                / PROVISIONING_RECEIPT_FILENAME
            )

            with reference_audio.open(
                "wb"
            ) as handle:
                handle.write(
                    audio
                )
                handle.flush()
                os.fsync(
                    handle.fileno()
                )

            with reference_text_path.open(
                "w",
                encoding="utf-8",
            ) as handle:
                handle.write(
                    reference_text
                )
                handle.write(
                    "\n"
                )
                handle.flush()
                os.fsync(
                    handle.fileno()
                )

            metadata = {
                "schema_version": (
                    VOICE_ASSET_SCHEMA_VERSION
                ),
                "provider_id": "qwen",
                "voice_id": voice_id,
                "language": language,
            }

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

            receipt = {
                "schema_version": (
                    PROVISIONING_RECEIPT_SCHEMA_VERSION
                ),
                "provider_id": "qwen",
                "operation_id": (
                    operation_id
                ),
                "voice_id": voice_id,
                "source_digest": (
                    source_digest
                ),
            }

            with receipt_path.open(
                "w",
                encoding="utf-8",
            ) as handle:
                json.dump(
                    receipt,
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

            for path in (
                reference_audio,
                reference_text_path,
                metadata_path,
                receipt_path,
            ):
                os.chmod(
                    path,
                    0o600,
                )

            try:
                os.replace(
                    temporary_dir,
                    voice_dir,
                )
            except OSError:
                if (
                    voice_dir.exists()
                    or voice_dir.is_symlink()
                ):
                    return (
                        self
                        ._load_provisioning_replay(
                            operation_id=(
                                operation_id
                            ),
                            voice_id=voice_id,
                            source_digest=(
                                source_digest
                            ),
                        )
                    )

                raise

            published = True

            return self.load(
                voice_id
            )

        except (
            QwenServiceRequestError,
            QwenVoiceAssetError,
            QwenVoiceProvisioningConflict,
            QwenVoiceProvisioningError,
        ):
            raise

        except OSError as exc:
            raise QwenVoiceProvisioningError(
                "Qwen runtime voice asset "
                "could not be provisioned"
            ) from exc

        finally:
            if (
                not published
                and temporary_dir.exists()
            ):
                shutil.rmtree(
                    temporary_dir
                )
