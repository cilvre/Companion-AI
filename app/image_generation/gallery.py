"""Per-companion camera roll.

Every image generated for a companion lands in that companion's
gallery automatically. The gallery is an independent lifecycle:
ordinary chat-history cleanup never deletes gallery items, and only
the user can delete or download them (enforced at the API layer that
consumes this module).
"""

from app.image_generation.artifacts import ImageArtifactStore


class CompanionGallery:
    """The durable image gallery belonging to one companion.

    This is intentionally a thin, explicit boundary over the artifact
    store: adding to the gallery is what the generation pipeline does
    when a job completes; listing and deleting are what the user-
    facing gallery surface does. Keeping the operations named
    separately makes the deletion policy auditable.
    """

    def __init__(self, companion_id, root=None):
        self._store = ImageArtifactStore(
            companion_id,
            root=root,
        )
        self.companion_id = self._store.companion_id

    def store_image(self, **kwargs):
        """Add generated image bytes + provenance to the gallery.

        Accepts the same keyword arguments as
        ImageArtifactStore.store and returns the committed record.
        """

        return self._store.store(**kwargs)

    def list_images(self):
        """All gallery images, newest first."""

        return self._store.list_artifacts()

    def get_image(self, artifact_id):
        """One gallery image record, or None when absent."""

        return self._store.load_record(artifact_id)

    def read_image_bytes(self, artifact_id):
        """Verified bytes for download, or None when absent."""

        return self._store.read_bytes(artifact_id)

    def delete_image(self, artifact_id):
        """User-only deletion of one gallery image."""

        return self._store.delete(artifact_id)
