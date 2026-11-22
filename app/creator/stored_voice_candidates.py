from app.creator.voice_audition import (
    CreatorVoiceAuditionRequest,
    CreatorVoiceAuditionResult,
    CreatorVoiceAuditionUnavailable,
)
from app.creator.canonical_voice_asset import (
    CanonicalVoiceAssetStorageError,
    CanonicalVoiceAssetStore,
)
from app.creator.creator_draft_storage import (
    CreatorDraftStore,
)
from app.creator.voice_candidate_storage import (
    CreatorVoiceCandidateStorageError,
    CreatorVoiceCandidateStore,
)
from app.creator.voice_candidates import (
    CreatorVoiceCandidateSourceUnavailable,
)
from app.creator.voice_canonicalization import (
    CreatorVoiceCanonicalAssetSourceUnavailable,
    CreatorVoiceCanonicalizationUnavailable,
)
from app.creator.voice_identity import (
    CanonicalVoiceIdentity,
    CreatorVoiceCandidate,
)


class StoredCreatorVoiceCandidateAccess:
    """
    Draft-backed read-only access to temporary creator voice candidates.

    The candidate store owns temporary artifact persistence. This adapter
    exposes only the provider-neutral listing and audition capabilities for
    whichever Creator draft is currently active.

    It does not generate candidates, mutate Creator state, accept canonical
    voice identity, or provision runtime delivery assets.
    """

    def __init__(
        self,
        *,
        candidate_store,
        draft_id_provider,
    ):
        if not isinstance(
            candidate_store,
            CreatorVoiceCandidateStore,
        ):
            raise TypeError(
                "candidate_store must be a "
                "CreatorVoiceCandidateStore"
            )

        if not callable(
            draft_id_provider
        ):
            raise TypeError(
                "draft_id_provider must be callable"
            )

        self._candidate_store = (
            candidate_store
        )

        self._draft_id_provider = (
            draft_id_provider
        )

    @property
    def candidate_store(
        self,
    ):
        return self._candidate_store

    def _active_draft_id(
        self,
        *,
        unavailable_type,
        operation,
    ):
        try:
            draft_id = (
                self._draft_id_provider()
            )
        except Exception as exc:
            raise unavailable_type(
                "Active creator draft could "
                f"not be resolved for {operation}"
            ) from exc

        if (
            not isinstance(
                draft_id,
                str,
            )
            or not draft_id.strip()
        ):
            raise unavailable_type(
                "Creator voice candidate "
                f"{operation} requires an "
                "active creator draft"
            )

        return draft_id.strip()

    def list_candidates(
        self,
    ):
        draft_id = (
            self._active_draft_id(
                unavailable_type=(
                    CreatorVoiceCandidateSourceUnavailable
                ),
                operation="listing",
            )
        )

        try:
            stored = (
                self._candidate_store
                .list(
                    draft_id
                )
            )

        except FileNotFoundError:
            # The source is configured and healthy; this draft simply has
            # not generated any temporary voice candidates yet.
            return ()

        except (
            OSError,
            CreatorVoiceCandidateStorageError,
        ) as exc:
            raise CreatorVoiceCandidateSourceUnavailable(
                "Stored creator voice candidates "
                "could not be listed"
            ) from exc

        return tuple(
            item.listing
            for item in stored
        )

    def set_keep(
        self,
        candidate_id,
        keep,
    ):
        """
        Pin or unpin one temporary candidate from automatic culling.

        Delegates to the draft-backed candidate store for whichever
        Creator draft is currently active.
        """

        draft_id = (
            self._active_draft_id(
                unavailable_type=(
                    CreatorVoiceCandidateSourceUnavailable
                ),
                operation="keep update",
            )
        )

        try:
            self._candidate_store.set_keep(
                draft_id,
                candidate_id,
                bool(keep),
            )

        except (
            FileNotFoundError,
            OSError,
            ValueError,
            CreatorVoiceCandidateStorageError,
        ) as exc:
            raise CreatorVoiceCandidateSourceUnavailable(
                "Stored creator voice candidate "
                "keep state could not be updated"
            ) from exc

    def delete(
        self,
        candidate_id,
    ):
        """
        Permanently remove one temporary candidate.

        Delegates to the draft-backed candidate store for whichever
        Creator draft is currently active.
        """

        draft_id = (
            self._active_draft_id(
                unavailable_type=(
                    CreatorVoiceCandidateSourceUnavailable
                ),
                operation="discard",
            )
        )

        try:
            self._candidate_store.delete(
                draft_id,
                candidate_id,
            )

        except FileNotFoundError as exc:
            raise KeyError(
                "Voice candidate not found"
            ) from exc

        except (
            OSError,
            ValueError,
            CreatorVoiceCandidateStorageError,
        ) as exc:
            raise CreatorVoiceCandidateSourceUnavailable(
                "Stored creator voice candidate "
                "could not be discarded"
            ) from exc

    def audition(
        self,
        request,
    ):
        if not isinstance(
            request,
            CreatorVoiceAuditionRequest,
        ):
            raise TypeError(
                "request must be a "
                "CreatorVoiceAuditionRequest"
            )

        target = request.target

        if not isinstance(
            target,
            CreatorVoiceCandidate,
        ):
            raise CreatorVoiceAuditionUnavailable(
                "Stored candidate audition supports "
                "temporary generated candidates only"
            )

        draft_id = (
            self._active_draft_id(
                unavailable_type=(
                    CreatorVoiceAuditionUnavailable
                ),
                operation="audition",
            )
        )

        try:
            stored = (
                self._candidate_store
                .load(
                    draft_id,
                    target.candidate_id,
                )
            )

        except (
            FileNotFoundError,
            OSError,
            ValueError,
            CreatorVoiceCandidateStorageError,
        ) as exc:
            raise CreatorVoiceAuditionUnavailable(
                "Stored creator voice candidate "
                "could not be loaded"
            ) from exc

        if (
            stored.listing.candidate
            != target
        ):
            raise CreatorVoiceAuditionUnavailable(
                "Stored creator voice candidate "
                "identity does not match "
                "the audition target"
            )

        if (
            stored.reference_text
            != request.text
        ):
            raise CreatorVoiceAuditionUnavailable(
                "Stored creator voice candidate "
                "does not contain the requested "
                "audition text"
            )

        audio_path = (
            stored.audio_path
        )

        if (
            not audio_path.exists()
            or audio_path.is_symlink()
            or not audio_path.is_file()
        ):
            raise CreatorVoiceAuditionUnavailable(
                "Stored creator voice candidate "
                "audio is missing or unsafe"
            )

        try:
            audio = (
                audio_path.read_bytes()
            )
        except OSError as exc:
            raise CreatorVoiceAuditionUnavailable(
                "Stored creator voice candidate "
                "audio could not be read"
            ) from exc

        try:
            return CreatorVoiceAuditionResult(
                audio=audio,
                media_type=(
                    stored.media_type
                ),
            )
        except (
            TypeError,
            ValueError,
        ) as exc:
            raise CreatorVoiceAuditionUnavailable(
                "Stored creator voice candidate "
                "audio is invalid"
            ) from exc

class StoredCreatorVoiceCanonicalAssetStager:
    """
    Promote one stored temporary candidate into draft-owned canonical storage.

    Listing and audition remain read-only capabilities. This separate adapter
    is injected only into the acceptance path that is allowed to preserve an
    accepted candidate as application-owned canonical source material.
    """

    def __init__(
        self,
        *,
        candidate_store,
        draft_store,
        draft_id_provider,
    ):
        if not isinstance(
            candidate_store,
            CreatorVoiceCandidateStore,
        ):
            raise TypeError(
                "candidate_store must be a "
                "CreatorVoiceCandidateStore"
            )

        if not isinstance(
            draft_store,
            CreatorDraftStore,
        ):
            raise TypeError(
                "draft_store must be a "
                "CreatorDraftStore"
            )

        if not callable(
            draft_id_provider
        ):
            raise TypeError(
                "draft_id_provider must be callable"
            )

        self._candidate_store = (
            candidate_store
        )
        self._draft_store = (
            draft_store
        )
        self._draft_id_provider = (
            draft_id_provider
        )

    def _active_draft_id(
        self,
    ):
        try:
            draft_id = (
                self._draft_id_provider()
            )
        except Exception as exc:
            raise (
                CreatorVoiceCanonicalizationUnavailable(
                    "Active creator draft could "
                    "not be resolved for canonical "
                    "voice acceptance"
                )
            ) from exc

        if (
            not isinstance(
                draft_id,
                str,
            )
            or not draft_id.strip()
        ):
            raise CreatorVoiceCanonicalizationUnavailable(
                "Canonical voice acceptance "
                "requires an active creator draft"
            )

        return draft_id.strip()

    def _store_for(
        self,
        draft_id,
    ):
        try:
            return (
                CanonicalVoiceAssetStore
                .for_creator_draft(
                    self._draft_store,
                    draft_id,
                )
            )
        except (
            FileNotFoundError,
            OSError,
            ValueError,
            CanonicalVoiceAssetStorageError,
        ) as exc:
            raise (
                CreatorVoiceCanonicalizationUnavailable(
                    "Canonical voice staging "
                    "could not access the active "
                    "creator draft"
                )
            ) from exc

    def stage(
        self,
        identity,
    ):
        if not isinstance(
            identity,
            CanonicalVoiceIdentity,
        ):
            raise TypeError(
                "identity must be a "
                "CanonicalVoiceIdentity"
            )

        draft_id = (
            self._active_draft_id()
        )

        try:
            candidate = (
                self._candidate_store
                .load(
                    draft_id,
                    identity
                    .source_candidate_id,
                )
            )
        except (
            FileNotFoundError,
            OSError,
            TypeError,
            ValueError,
            CreatorVoiceCandidateStorageError,
        ) as exc:
            raise (
                CreatorVoiceCanonicalizationUnavailable(
                    "Accepted creator voice "
                    "candidate could not be loaded"
                )
            ) from exc

        store = self._store_for(
            draft_id
        )

        try:
            return store.promote(
                identity,
                candidate,
            )

        except FileExistsError:
            try:
                staged = store.load()

                candidate_audio = (
                    candidate
                    .audio_path
                    .read_bytes()
                )

                staged_audio = (
                    staged
                    .audio_path
                    .read_bytes()
                )

            except (
                FileNotFoundError,
                OSError,
                TypeError,
                ValueError,
                CanonicalVoiceAssetStorageError,
            ) as exc:
                raise (
                    CreatorVoiceCanonicalizationUnavailable(
                        "Existing canonical voice "
                        "staging could not be "
                        "validated for recovery"
                    )
                ) from exc

            matches_existing_stage = (
                staged.identity
                == identity
                and staged.reference_text
                == candidate.reference_text
                and staged.language
                == candidate.language
                and staged.media_type
                == candidate.media_type
                and staged_audio
                == candidate_audio
            )

            if not matches_existing_stage:
                raise (
                    CreatorVoiceCanonicalizationUnavailable(
                        "Existing canonical voice "
                        "staging does not match "
                        "the accepted candidate"
                    )
                )

            return staged

        except (
            OSError,
            TypeError,
            ValueError,
            CanonicalVoiceAssetStorageError,
        ) as exc:
            raise (
                CreatorVoiceCanonicalizationUnavailable(
                    "Accepted creator voice "
                    "could not be staged as canon"
                )
            ) from exc

    def load(
        self,
        identity,
    ):
        """
        Recover this draft's accepted canonical source without mutation.

        The expected canonical identity is supplied by durable Creator state.
        Matching it here prevents downstream provisioning from consuming a
        stale or unrelated staging asset.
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
            draft_id = (
                self._active_draft_id()
            )

            staged = (
                self._store_for(
                    draft_id
                )
                .load()
            )

        except (
            CreatorVoiceCanonicalizationUnavailable,
            FileNotFoundError,
            OSError,
            TypeError,
            ValueError,
            CanonicalVoiceAssetStorageError,
        ) as exc:
            raise (
                CreatorVoiceCanonicalAssetSourceUnavailable(
                    "Accepted canonical voice "
                    "source could not be recovered"
                )
            ) from exc

        if staged.identity != identity:
            raise (
                CreatorVoiceCanonicalAssetSourceUnavailable(
                    "Staged canonical voice identity "
                    "does not match the accepted voice"
                )
            )

        return staged

    def discard(
        self,
        identity,
    ):
        if not isinstance(
            identity,
            CanonicalVoiceIdentity,
        ):
            raise TypeError(
                "identity must be a "
                "CanonicalVoiceIdentity"
            )

        draft_id = (
            self._active_draft_id()
        )

        try:
            return (
                self._store_for(
                    draft_id
                )
                .discard(
                    identity
                )
            )
        except (
            OSError,
            TypeError,
            ValueError,
            CanonicalVoiceAssetStorageError,
        ) as exc:
            raise (
                CreatorVoiceCanonicalizationUnavailable(
                    "Canonical voice staging "
                    "rollback failed"
                )
            ) from exc

    def publish(
        self,
        identity,
        companion_data_dir,
    ):
        """
        Copy this draft's accepted canonical source into finished storage.

        The staged source remains intact until normal Creator draft cleanup.
        That lets create_companion() roll back its own new filesystem paths
        without destroying the durable unfinished Creator checkpoint.
        """

        if not isinstance(
            identity,
            CanonicalVoiceIdentity,
        ):
            raise TypeError(
                "identity must be a "
                "CanonicalVoiceIdentity"
            )

        draft_id = (
            self._active_draft_id()
        )

        store = self._store_for(
            draft_id
        )

        try:
            staged = store.load()

            if staged.identity != identity:
                raise ValueError(
                    "staged canonical voice identity "
                    "does not match creation request"
                )

            published = (
                store
                .publish_to_companion_data_dir(
                    companion_data_dir
                )
            )

            if published.identity != identity:
                raise ValueError(
                    "published canonical voice identity "
                    "does not match creation request"
                )

            return published

        except (
            FileNotFoundError,
            OSError,
            TypeError,
            ValueError,
            CanonicalVoiceAssetStorageError,
        ) as exc:
            raise (
                CreatorVoiceCanonicalizationUnavailable(
                    "Accepted canonical voice "
                    "could not be published into "
                    "companion storage"
                )
            ) from exc
