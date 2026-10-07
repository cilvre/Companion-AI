from app.creator.voice_audition import (
    CreatorVoiceAuditionRequest,
    CreatorVoiceAuditionResult,
    CreatorVoiceAuditionUnavailable,
)
from app.creator.voice_candidate_storage import (
    CreatorVoiceCandidateStorageError,
    CreatorVoiceCandidateStore,
)
from app.creator.voice_candidates import (
    CreatorVoiceCandidateSourceUnavailable,
)
from app.creator.voice_identity import (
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
