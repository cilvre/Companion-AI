"""Increment 3b split of app/companion_chooser.py: ChooserStateCandidatesMixin."""
from app.creator.voice_audition import (
    CreatorVoiceAuditionRequest,
    CreatorVoiceAuditionResult,
    CreatorVoiceAuditioner,
    CreatorVoiceAuditionUnavailable,
    DEFAULT_CREATOR_VOICE_AUDITION_TEXT,
)
from app.creator.voice_candidates import (
    CreatorVoiceCandidateListing,
    CreatorVoiceCandidateSource,
    CreatorVoiceCandidateSourceUnavailable,
)
from hashlib import sha256


class ChooserStateCandidatesMixin:
    """Concern mixin split out of CompanionChooserState."""

    def set_creator_voice_candidate_keep(
        self,
        choice_id,
        keep,
    ):
        """
        Pin or unpin one temporary candidate from automatic culling.

        Browser-facing choice ids stay opaque; the store call uses the
        provider candidate identity behind the choice.
        """

        if (
            not isinstance(choice_id, str)
            or not choice_id.strip()
        ):
            raise ValueError(
                "candidate_id is required"
            )

        choice_id = choice_id.strip()

        matches = [
            listing.candidate
            for (
                candidate_id,
                listing,
            )
            in (
                self
                ._creator_voice_candidate_choices()
            )
            if candidate_id == choice_id
        ]

        if not matches:
            raise KeyError(choice_id)

        source = (
            self._creator_voice_candidate_source
        )

        set_keep = getattr(source, "set_keep", None)

        if set_keep is None:
            raise RuntimeError(
                "Creator voice candidate keep is "
                "not available"
            )

        set_keep(
            matches[0].candidate_id,
            bool(keep),
        )

        return self.serialized_creator_voice_candidates()

    def discard_creator_voice_candidate(
        self,
        choice_id,
    ):
        """
        Permanently remove one temporary candidate from the list.

        Browser-facing choice ids stay opaque; the store call uses the
        provider candidate identity behind the choice.
        """

        if (
            not isinstance(choice_id, str)
            or not choice_id.strip()
        ):
            raise ValueError(
                "candidate_id is required"
            )

        choice_id = choice_id.strip()

        matches = [
            listing.candidate
            for (
                candidate_id,
                listing,
            )
            in (
                self
                ._creator_voice_candidate_choices()
            )
            if candidate_id == choice_id
        ]

        if not matches:
            raise KeyError(choice_id)

        source = (
            self._creator_voice_candidate_source
        )

        delete = getattr(source, "delete", None)

        if delete is None:
            raise RuntimeError(
                "Creator voice candidate discard is "
                "not available"
            )

        try:
            delete(
                matches[0].candidate_id,
            )
        except FileNotFoundError as exc:
            raise KeyError(choice_id) from exc

        return self.serialized_creator_voice_candidates()

    def available_creator_voice_candidates(
        self,
    ):
        """
        Return temporary generated Voice Setup candidates without accepting
        or persisting any of them.
        """

        session = (
            self._creator_state
            .session()
        )

        review = (
            self._creator_state
            .review()
        )

        if (
            session is None
            or review is None
            or session.current_stage.id
            != "voice_setup"
        ):
            raise RuntimeError(
                "Creator voice setup is not "
                "ready for candidates"
            )

        source = (
            self
            ._creator_voice_candidate_source
        )

        if source is None:
            raise (
                CreatorVoiceCandidateSourceUnavailable(
                    "Creator voice candidate source "
                    "is not configured"
                )
            )

        candidates = tuple(
            source.list_candidates()
        )

        seen = set()

        for listing in candidates:
            if not isinstance(
                listing,
                CreatorVoiceCandidateListing,
            ):
                raise TypeError(
                    "creator voice candidate source "
                    "must return "
                    "CreatorVoiceCandidateListing "
                    "values"
                )

            candidate = (
                listing.candidate
            )

            key = (
                candidate.provider_id,
                candidate.candidate_id,
                candidate.kind.value,
            )

            if key in seen:
                raise ValueError(
                    "creator voice candidate source "
                    "returned duplicate candidates"
                )

            seen.add(
                key
            )

        # Preserve the source's ordering (newest-first from the
        # candidate store). An alphabetical re-sort here would undo the
        # chronology and mis-order numbered variant labels.
        return candidates

    @staticmethod
    def _creator_voice_candidate_choice_id(
        listing,
    ):
        if not isinstance(
            listing,
            CreatorVoiceCandidateListing,
        ):
            raise TypeError(
                "listing must be a "
                "CreatorVoiceCandidateListing"
            )

        candidate = (
            listing.candidate
        )

        digest = sha256(
            (
                candidate.provider_id
                + "\0"
                + candidate.kind.value
                + "\0"
                + candidate.candidate_id
            ).encode(
                "utf-8"
            )
        ).hexdigest()[:24]

        return (
            "candidate-"
            + digest
        )

    def _creator_voice_candidate_choices(
        self,
    ):
        choices = []
        seen = set()

        for listing in (
            self.available_creator_voice_candidates()
        ):
            choice_id = (
                self
                ._creator_voice_candidate_choice_id(
                    listing
                )
            )

            if choice_id in seen:
                raise ValueError(
                    "Creator voice candidates produced "
                    "an ambiguous browser id"
                )

            seen.add(
                choice_id
            )

            choices.append(
                (
                    choice_id,
                    listing,
                )
            )

        return tuple(
            choices
        )

    def serialized_creator_voice_candidates(
        self,
    ):
        """
        Browser-safe temporary candidate inventory.

        Provider identifiers and provider-owned candidate identifiers stay
        behind opaque browser ids.
        """

        return [
            {
                "id": choice_id,
                "label": listing.label,
                "kind": (
                    listing
                    .candidate
                    .kind
                    .value
                ),
                "keep": bool(
                    getattr(listing, "keep", False)
                ),
                "saved_at": float(
                    getattr(listing, "saved_at", 0.0)
                ),
                "description": str(
                    getattr(listing, "description", "")
                ),
            }
            for (
                choice_id,
                listing,
            )
            in (
                self
                ._creator_voice_candidate_choices()
            )
        ]

    def audition_creator_voice_candidate(
        self,
        choice_id,
    ):
        """
        Audition one temporary generated candidate without accepting it.

        Browser-facing candidate ids remain opaque. The provider-owned
        CreatorVoiceCandidate is recovered through the same candidate source
        used for browser listing.

        This method performs no creator-state mutation and no draft save.
        """

        if (
            not isinstance(
                choice_id,
                str,
            )
            or not choice_id.strip()
        ):
            raise ValueError(
                "candidate_id is required"
            )

        session = (
            self._creator_state
            .session()
        )

        review = (
            self._creator_state
            .review()
        )

        if (
            session is None
            or review is None
            or session.current_stage.id
            != "voice_setup"
        ):
            raise RuntimeError(
                "Creator voice setup is not "
                "ready for audition"
            )

        auditioner = (
            self._creator_voice_auditioner
        )

        if auditioner is None:
            raise CreatorVoiceAuditionUnavailable(
                "Creator voice audition is "
                "not configured"
            )

        choice_id = (
            choice_id.strip()
        )

        matches = [
            listing.candidate
            for (
                candidate_id,
                listing,
            )
            in (
                self
                ._creator_voice_candidate_choices()
            )
            if candidate_id == choice_id
        ]

        if not matches:
            raise KeyError(
                choice_id
            )

        if len(matches) != 1:
            raise ValueError(
                "Voice candidate audition "
                "choice is ambiguous"
            )

        request = (
            CreatorVoiceAuditionRequest(
                target=matches[0],
                text=(
                    DEFAULT_CREATOR_VOICE_AUDITION_TEXT
                ),
            )
        )

        try:
            result = (
                auditioner.audition(
                    request
                )
            )
        except CreatorVoiceAuditionUnavailable:
            raise
        except Exception as exc:
            raise CreatorVoiceAuditionUnavailable(
                "Creator voice audition failed"
            ) from exc

        if not isinstance(
            result,
            CreatorVoiceAuditionResult,
        ):
            raise CreatorVoiceAuditionUnavailable(
                "Creator voice auditioner returned "
                "an invalid result"
            )

        return result
