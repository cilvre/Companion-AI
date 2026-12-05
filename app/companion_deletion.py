"""Recoverable companion deletion (milestone 12).

A companion lives in two directories: its definition directory
(``definitions_dir/<id>`` - companion.toml, prompt.md, default avatar)
and its data directory (``data_home/companions/<id>`` - runtime.db,
memory.db, speech, images, voice). Deleting a companion moves both
into a trash area under the data home with a small ``meta.json`` so
the chooser can list, restore, and permanently purge entries.

The stated recovery window is 30 days, but nothing auto-purges: an
entry lingers until the user deletes it forever. The window is
advisory copy, not an enforced timer - a secondary computer user
deleting the main user's companion must stay recoverable regardless
of how much time passes (user decision, 2026-12-05).
"""

import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

from app.paths import (
    companion_data_home,
    companion_definitions_dir,
)

TRASH_DIR_NAME = "trash"
META_FILE_NAME = "meta.json"

# Advisory recovery window surfaced in the UI. Enforced by nothing.
RECOVERY_WINDOW_DAYS = 30


class CompanionDeletionError(Exception):
    """Deletion, restore, or purge could not be completed."""


def trash_home(data_home=None):
    home = (
        Path(data_home).expanduser().resolve()
        if data_home is not None
        else companion_data_home()
    )
    return home / TRASH_DIR_NAME


def _clean_id(companion_id):
    if not isinstance(companion_id, str):
        raise CompanionDeletionError("companion id must be a string")
    cleaned = companion_id.strip()
    if not cleaned or cleaned in (".", "..") or "/" in cleaned:
        raise CompanionDeletionError("companion id is not usable")
    return cleaned


def _read_display_name(definition_dir):
    manifest = Path(definition_dir) / "companion.toml"
    try:
        text = manifest.read_text(encoding="utf-8")
    except OSError:
        return None
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("display_name"):
            _, _, value = line.partition("=")
            return value.strip().strip('"').strip("'") or None
    return None


class CompanionTrash:
    """Trash operations over one data home / definitions dir pair."""

    def __init__(self, *, definitions_dir=None, data_home=None):
        self._definitions_dir = (
            Path(definitions_dir).expanduser().resolve()
            if definitions_dir is not None
            else companion_definitions_dir()
        )
        self._data_home = (
            Path(data_home).expanduser().resolve()
            if data_home is not None
            else companion_data_home()
        )

    # ---- delete ----

    def delete(self, companion_id, *, display_name=None):
        companion_id = _clean_id(companion_id)

        definition_src = self._definitions_dir / companion_id
        data_src = self._data_home / "companions" / companion_id

        if not definition_src.is_dir() and not data_src.is_dir():
            raise CompanionDeletionError(
                "No such companion to delete."
            )

        entry = trash_home(self._data_home) / companion_id
        if entry.exists():
            raise CompanionDeletionError(
                "A trashed companion with this id already exists; "
                "delete it forever first."
            )

        # Read the display name before the move: after moving,
        # the source path no longer exists.
        resolved_name = display_name or _read_display_name(
            definition_src
        )

        entry.mkdir(parents=True)

        moved_definition = False
        moved_data = False

        try:
            if definition_src.is_dir():
                shutil.move(
                    str(definition_src),
                    str(entry / "definition"),
                )
                moved_definition = True

            if data_src.is_dir():
                shutil.move(
                    str(data_src),
                    str(entry / "data"),
                )
                moved_data = True
        except OSError as exc:
            # Best-effort rollback of whatever already moved.
            if moved_definition:
                shutil.move(
                    str(entry / "definition"),
                    str(definition_src),
                )
            if moved_data:
                shutil.move(
                    str(entry / "data"),
                    str(data_src),
                )
            entry.rmdir()
            raise CompanionDeletionError(
                f"Companion could not be moved to trash: {exc}"
            ) from exc

        meta = {
            "id": companion_id,
            "display_name": resolved_name or companion_id,
            "deleted_at": datetime.now(timezone.utc).isoformat(),
            "has_definition": moved_definition,
            "has_data": moved_data,
        }
        (entry / META_FILE_NAME).write_text(
            json.dumps(meta, indent=2),
            encoding="utf-8",
        )

        return meta

    # ---- list ----

    def list(self):
        home = trash_home(self._data_home)
        if not home.is_dir():
            return []

        rows = []
        now = datetime.now(timezone.utc)

        for child in sorted(home.iterdir()):
            if not child.is_dir():
                continue
            meta_path = child / META_FILE_NAME
            if not meta_path.is_file():
                continue
            try:
                meta = json.loads(
                    meta_path.read_text(encoding="utf-8")
                )
            except (OSError, ValueError):
                continue

            age_days = None
            try:
                deleted_at = datetime.fromisoformat(
                    meta["deleted_at"]
                )
                age_days = max(
                    0, (now - deleted_at).days
                )
            except (KeyError, ValueError, TypeError):
                pass

            meta["age_days"] = age_days
            meta["past_recovery_window"] = (
                age_days is not None
                and age_days > RECOVERY_WINDOW_DAYS
            )
            meta["purge_available"] = (
                age_days is not None
                and age_days >= RECOVERY_WINDOW_DAYS
            )
            if age_days is not None and not meta["purge_available"]:
                meta["purge_available_in_days"] = (
                    RECOVERY_WINDOW_DAYS - age_days
                )
            rows.append(meta)

        rows.sort(key=lambda row: row.get("deleted_at") or "")
        return rows

    # ---- restore ----

    def restore(self, companion_id):
        companion_id = _clean_id(companion_id)

        entry = trash_home(self._data_home) / companion_id
        meta = self._load_meta(entry)

        definition_dst = self._definitions_dir / companion_id
        data_dst = self._data_home / "companions" / companion_id

        if meta.get("has_definition") and definition_dst.exists():
            raise CompanionDeletionError(
                "A companion with this id already exists; "
                "cannot restore over it."
            )
        if meta.get("has_data") and data_dst.exists():
            raise CompanionDeletionError(
                "Companion data for this id already exists; "
                "cannot restore over it."
            )

        moved_definition = False
        moved_data = False

        try:
            if meta.get("has_definition"):
                definition_dst.parent.mkdir(
                    parents=True, exist_ok=True
                )
                shutil.move(
                    str(entry / "definition"),
                    str(definition_dst),
                )
                moved_definition = True

            if meta.get("has_data"):
                data_dst.parent.mkdir(
                    parents=True, exist_ok=True
                )
                shutil.move(
                    str(entry / "data"),
                    str(data_dst),
                )
                moved_data = True
        except OSError as exc:
            if moved_definition:
                shutil.move(
                    str(definition_dst),
                    str(entry / "definition"),
                )
            if moved_data:
                shutil.move(
                    str(data_dst),
                    str(entry / "data"),
                )
            raise CompanionDeletionError(
                f"Companion could not be restored: {exc}"
            ) from exc

        (entry / META_FILE_NAME).unlink(missing_ok=True)
        self._remove_if_empty(entry)

        return meta

    # ---- purge ----

    def purge(self, companion_id):
        companion_id = _clean_id(companion_id)

        entry = trash_home(self._data_home) / companion_id
        if not entry.is_dir():
            raise CompanionDeletionError(
                "No trashed companion with this id."
            )

        meta = self._load_meta(entry)

        age_days = None
        try:
            deleted_at = datetime.fromisoformat(
                meta["deleted_at"]
            )
            age_days = max(
                0,
                (datetime.now(timezone.utc) - deleted_at).days,
            )
        except (KeyError, ValueError, TypeError):
            pass

        if age_days is None:
            raise CompanionDeletionError(
                "This trash entry has no readable deletion date, "
                "so its recovery window cannot be verified. "
                "Remove the trash folder manually if you are "
                "certain it should go."
            )

        if age_days < RECOVERY_WINDOW_DAYS:
            remaining = RECOVERY_WINDOW_DAYS - age_days
            raise CompanionDeletionError(
                f"Permanent deletion unlocks in {remaining} more "
                "day(s). The 30-day recovery window keeps "
                "accidental deletions recoverable."
            )

        shutil.rmtree(str(entry))
        return {"id": companion_id, "purged": True}

    # ---- helpers ----

    def _load_meta(self, entry):
        meta_path = entry / META_FILE_NAME
        if not meta_path.is_file():
            raise CompanionDeletionError(
                "No trashed companion with this id."
            )
        try:
            return json.loads(
                meta_path.read_text(encoding="utf-8")
            )
        except (OSError, ValueError) as exc:
            raise CompanionDeletionError(
                "Trash entry metadata is unreadable."
            ) from exc

    @staticmethod
    def _remove_if_empty(entry):
        try:
            if not any(entry.iterdir()):
                entry.rmdir()
        except OSError:
            pass
