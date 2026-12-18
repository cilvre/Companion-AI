"""Increment 3b split of app/companion_chooser.py: ChooserStateRegistryMixin."""
from app.companion import CompanionProfile, load_companion
from app.companion_deletion import CompanionTrash

from app.chooser_shared import (
    CompanionModelUnavailable,
)


class ChooserStateRegistryMixin:
    """Concern mixin split out of CompanionChooserState."""

    def companions(
        self,
    ) -> tuple[CompanionProfile, ...]:
        return self._ordered

    def serialized_companions(self):
        rows = []

        for companion in self._ordered:
            avatar = companion.avatar_for()

            rows.append(
                {
                    "id": companion.id,
                    "display_name": (
                        companion.display_name
                    ),
                    "has_avatar": bool(
                        avatar is not None
                        and avatar.is_file()
                    ),
                }
            )

        return rows

    def companion(
        self,
        companion_id,
    ) -> CompanionProfile | None:
        return self._profiles.get(
            companion_id
        )

    def select(
        self,
        companion_id,
    ) -> CompanionProfile:
        companion = self.companion(
            companion_id
        )

        if companion is None:
            raise KeyError(
                companion_id
            )

        # A cold readiness cache means no /api/model/check has run
        # since this chooser started. The browser page warms it on
        # load; programmatic selects do not, so probing once here
        # avoids rejecting a healthy model. The network-backed check
        # runs outside the selection lock, matching the creator
        # paths above.
        with self._lock:
            readiness_cold = self._model_readiness is None

        if readiness_cold:
            self.refresh_model_readiness()

        if not self.model_ready():
            raise CompanionModelUnavailable(
                "Companion AI model is not ready"
            )

        with self._lock:
            if (
                self._selected is not None
                and self._selected.id
                != companion.id
            ):
                raise RuntimeError(
                    "A companion has already "
                    "been selected"
                )

            self._selected = companion
            self._selected_event.set()

            return companion

    def selected_companion(
        self,
    ) -> CompanionProfile | None:
        with self._lock:
            return self._selected

    def _trash(self):
        """Trash facade, defaulting to the real path layout."""

        if self._companion_trash is None:
            self._companion_trash = CompanionTrash()
        return self._companion_trash

    def delete_companion(self, companion_id):
        """Move one companion to the trash and drop it from the chooser.

        Deleting the active companion clears the selection so the
        browser returns to the chooser; the caller is responsible for
        clearing the remember-last pointer in application settings.
        """

        companion_id = str(companion_id or "").strip()

        with self._lock:
            companion = self._profiles.get(companion_id)

        if companion is None:
            raise KeyError(companion_id)

        meta = self._trash().delete(
            companion_id,
            display_name=companion.display_name,
        )

        with self._lock:
            self._profiles.pop(companion_id, None)
            self._ordered = tuple(
                item
                for item in self._ordered
                if item.id != companion_id
            )
            was_selected = (
                self._selected is not None
                and self._selected.id == companion_id
            )
            if was_selected:
                self._selected = None
                self._selected_event.clear()

        return {
            "meta": meta,
            "was_selected": was_selected,
        }

    def list_trash(self):
        return self._trash().list()

    def restore_companion(self, companion_id):
        """Restore a trashed companion back into the chooser list."""

        companion_id = str(companion_id or "").strip()

        with self._lock:
            if companion_id in self._profiles:
                raise RuntimeError(
                    "A companion with this id already exists"
                )

        meta = self._trash().restore(companion_id)

        companion = load_companion(companion_id)

        with self._lock:
            self._profiles[companion.id] = companion
            self._ordered = tuple(
                sorted(
                    (*self._ordered, companion),
                    key=lambda item: (
                        item.display_name.casefold(),
                        item.id,
                    ),
                )
            )

        return meta

    def register_companion(self, companion_id):
        """Add a companion that just appeared on disk to the chooser list.

        Used by the bundle import route: import_bundle writes the
        definition into the definitions directory, and this loads it
        and inserts it into the ordered list. Re-importing an id that
        is already listed replaces the profile in place.
        """

        companion_id = str(companion_id or "").strip()

        if not companion_id:
            return False

        companion = load_companion(companion_id)

        with self._lock:
            self._profiles[companion.id] = companion
            self._ordered = tuple(
                sorted(
                    (
                        *(
                            item
                            for item in self._ordered
                            if item.id != companion.id
                        ),
                        companion,
                    ),
                    key=lambda item: (
                        item.display_name.casefold(),
                        item.id,
                    ),
                )
            )

        return True

    def purge_companion(self, companion_id):
        """Permanently delete one trashed companion."""

        companion_id = str(companion_id or "").strip()
        return self._trash().purge(companion_id)

    def wait_for_selection(
        self,
        timeout=None,
    ) -> CompanionProfile | None:
        if not self._selected_event.wait(
            timeout
        ):
            return None

        return self.selected_companion()
