import json
import os
from pathlib import Path
import shutil
import tempfile
from uuid import UUID

from app.creator.creator_draft import (
    CreatorDraft,
)
from app.paths import (
    creator_drafts_dir,
)


CREATOR_DRAFT_FILENAME = "creation.json"


class CreatorDraftStorageError(RuntimeError):
    """A durable creator draft cannot be safely read or managed."""


def normalize_creator_draft_id(
    draft_id,
):
    if not isinstance(
        draft_id,
        str,
    ):
        raise TypeError(
            "draft_id must be a string"
        )

    source = draft_id.strip()

    try:
        parsed = UUID(
            source
        )
    except ValueError as exc:
        raise ValueError(
            "draft_id must be a UUID"
        ) from exc

    return str(
        parsed
    )


class CreatorDraftStore:
    """
    Durable filesystem storage for unfinished companion creations.

    Draft identity is an opaque UUID and is deliberately independent from
    the provisional companion display name or eventual companion id.
    """

    def __init__(
        self,
        root=None,
    ):
        self._root = (
            Path(root)
            .expanduser()
            .resolve()
            if root is not None
            else creator_drafts_dir()
        )

    @property
    def root(
        self,
    ):
        return self._root

    def _draft_dir(
        self,
        draft_id,
    ):
        normalized = (
            normalize_creator_draft_id(
                draft_id
            )
        )

        return (
            normalized,
            self._root
            / normalized,
        )

    def _require_safe_existing_dir(
        self,
        draft_id,
    ):
        normalized, draft_dir = (
            self._draft_dir(
                draft_id
            )
        )

        if not draft_dir.exists():
            raise FileNotFoundError(
                f"Creator draft does not exist: "
                f"{normalized}"
            )

        if (
            draft_dir.is_symlink()
            or not draft_dir.is_dir()
        ):
            raise CreatorDraftStorageError(
                "Creator draft path is not "
                "a safe directory: "
                f"{draft_dir}"
            )

        return (
            normalized,
            draft_dir,
        )

    def _save(
        self,
        draft,
        *,
        create_missing,
    ):
        if not isinstance(
            draft,
            CreatorDraft,
        ):
            raise TypeError(
                "draft must be a CreatorDraft"
            )

        if not isinstance(
            create_missing,
            bool,
        ):
            raise TypeError(
                "create_missing must be boolean"
            )

        normalized, draft_dir = (
            self._draft_dir(
                draft.draft_id
            )
        )

        if normalized != draft.draft_id:
            raise ValueError(
                "draft_id must use canonical "
                "UUID formatting"
            )

        if create_missing:
            self._root.mkdir(
                parents=True,
                exist_ok=True,
            )
        elif not self._root.exists():
            raise FileNotFoundError(
                normalized
            )

        if (
            self._root.is_symlink()
            or not self._root.is_dir()
        ):
            raise CreatorDraftStorageError(
                "Creator draft root must be "
                "a safe directory"
            )

        os.chmod(
            self._root,
            0o700,
        )

        if draft_dir.exists():
            if (
                draft_dir.is_symlink()
                or not draft_dir.is_dir()
            ):
                raise CreatorDraftStorageError(
                    "Creator draft path is not "
                    "a safe directory: "
                    f"{draft_dir}"
                )
        elif create_missing:
            draft_dir.mkdir()
        else:
            raise FileNotFoundError(
                normalized
            )

        os.chmod(
            draft_dir,
            0o700,
        )

        target = (
            draft_dir
            / CREATOR_DRAFT_FILENAME
        )

        if not create_missing:
            if not target.exists():
                raise FileNotFoundError(
                    normalized
                )

            if (
                target.is_symlink()
                or not target.is_file()
            ):
                raise CreatorDraftStorageError(
                    "Creator draft record is not "
                    "a safe file: "
                    f"{normalized}"
                )

        descriptor, temporary_name = (
            tempfile.mkstemp(
                prefix=(
                    f".{CREATOR_DRAFT_FILENAME}."
                ),
                suffix=".tmp",
                dir=draft_dir,
            )
        )

        temporary_path = Path(
            temporary_name
        )

        try:
            with os.fdopen(
                descriptor,
                "w",
                encoding="utf-8",
            ) as handle:
                json.dump(
                    draft.to_mapping(),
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
                temporary_path,
                0o600,
            )

            os.replace(
                temporary_path,
                target,
            )

        finally:
            temporary_path.unlink(
                missing_ok=True
            )

        return draft

    def save(
        self,
        draft,
    ):
        """
        Create a new draft or replace an existing draft record.
        """

        return self._save(
            draft,
            create_missing=True,
        )

    def save_existing(
        self,
        draft,
    ):
        """
        Replace an existing draft without recreating deleted storage.

        Autosave must use this boundary so deletion is permanent even when
        an old creator page or synthesis worker still holds in-memory state.
        """

        return self._save(
            draft,
            create_missing=False,
        )

    def load(
        self,
        draft_id,
    ):
        normalized, draft_dir = (
            self._require_safe_existing_dir(
                draft_id
            )
        )

        target = (
            draft_dir
            / CREATOR_DRAFT_FILENAME
        )

        if not target.is_file():
            raise CreatorDraftStorageError(
                "Creator draft is missing "
                f"{CREATOR_DRAFT_FILENAME}: "
                f"{normalized}"
            )

        if target.is_symlink():
            raise CreatorDraftStorageError(
                "Creator draft record must not "
                "be a symbolic link"
            )

        try:
            payload = json.loads(
                target.read_text(
                    encoding="utf-8"
                )
            )
        except json.JSONDecodeError as exc:
            raise CreatorDraftStorageError(
                "Creator draft contains "
                "invalid JSON: "
                f"{normalized}"
            ) from exc

        try:
            draft = (
                CreatorDraft.from_mapping(
                    payload
                )
            )
        except (
            TypeError,
            ValueError,
        ) as exc:
            raise CreatorDraftStorageError(
                "Creator draft failed "
                "schema validation: "
                f"{normalized}"
            ) from exc

        if draft.draft_id != normalized:
            raise CreatorDraftStorageError(
                "Creator draft id does not "
                "match its storage directory"
            )

        return draft

    def list(
        self,
    ):
        if not self._root.exists():
            return ()

        if (
            self._root.is_symlink()
            or not self._root.is_dir()
        ):
            raise CreatorDraftStorageError(
                "Creator draft root is not "
                "a safe directory"
            )

        drafts = []

        for candidate in sorted(
            self._root.iterdir(),
            key=lambda path: path.name,
        ):
            try:
                normalize_creator_draft_id(
                    candidate.name
                )
            except (
                TypeError,
                ValueError,
            ) as exc:
                raise CreatorDraftStorageError(
                    "Unexpected entry in creator "
                    "draft storage: "
                    f"{candidate.name!r}"
                ) from exc

            drafts.append(
                self.load(
                    candidate.name
                )
            )

        return tuple(
            sorted(
                drafts,
                key=lambda draft: (
                    draft.updated_at,
                    draft.draft_id,
                ),
                reverse=True,
            )
        )

    def delete(
        self,
        draft_id,
    ):
        normalized, draft_dir = (
            self._require_safe_existing_dir(
                draft_id
            )
        )

        shutil.rmtree(
            draft_dir
        )

        if draft_dir.exists():
            raise CreatorDraftStorageError(
                "Creator draft directory "
                "still exists after deletion: "
                f"{normalized}"
            )

        return normalized
