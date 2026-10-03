from dataclasses import dataclass
import re
import unicodedata

from app.companion_creation import (
    CompanionSeed,
    normalize_companion_id,
)
from app.creator.context_seed import (
    starting_context_to_seed_memories,
)
from app.creator.review import (
    CompanionCreationReview,
)
from app.creator.voice_selection import (
    DeferredVoiceSelection,
    ClonedVoiceSelection,
    ExistingVoiceSelection,
)


def _clean_required_text(
    value,
    field_name,
):
    if not isinstance(value, str):
        raise TypeError(
            f"{field_name} must be a string"
        )

    cleaned = " ".join(
        unicodedata.normalize(
            "NFKC",
            value,
        ).split()
    )

    if not cleaned:
        raise ValueError(
            f"{field_name} is required"
        )

    return cleaned


def _clean_optional_text(
    value,
    field_name,
):
    if value is None:
        return None

    return _clean_required_text(
        value,
        field_name,
    )


def derive_companion_id(
    display_name,
):
    """
    Derive a filesystem-safe companion id from a human display name.

    Explicit companion IDs are still validated by
    normalize_companion_id(). This helper exists only for the creator's
    default ID derivation.
    """

    display_name = _clean_required_text(
        display_name,
        "display_name",
    )

    normalized = (
        unicodedata.normalize(
            "NFKD",
            display_name,
        )
        .casefold()
        .encode(
            "ascii",
            "ignore",
        )
        .decode(
            "ascii"
        )
    )

    slug = re.sub(
        r"[^a-z0-9]+",
        "-",
        normalized,
    ).strip("-")

    if not slug:
        raise ValueError(
            "Could not derive a companion id from "
            "display_name; provide companion_id explicitly"
        )

    return normalize_companion_id(
        slug
    )


@dataclass(frozen=True)
class MaterializedVoiceAsset:
    """
    Concrete voice asset produced by a speech-backend adapter.

    source_upload_id ties a materialized cloned voice back to the
    exact creator upload that produced it. Existing installed voices
    do not need this object because their identifiers are already
    concrete.
    """

    provider_id: str
    voice_id: str
    source_upload_id: str | None = None

    def __post_init__(self):
        object.__setattr__(
            self,
            "provider_id",
            _clean_required_text(
                self.provider_id,
                "provider_id",
            ),
        )

        object.__setattr__(
            self,
            "voice_id",
            _clean_required_text(
                self.voice_id,
                "voice_id",
            ),
        )

        object.__setattr__(
            self,
            "source_upload_id",
            _clean_optional_text(
                self.source_upload_id,
                "source_upload_id",
            ),
        )


def _resolve_voice(
    review,
    materialized_voice,
):
    selection = (
        review.voice_selection
    )

    if selection is None:
        raise ValueError(
            "A voice must be selected or explicitly "
            "deferred before companion finalization"
        )

    if isinstance(
        selection,
        DeferredVoiceSelection,
    ):
        if materialized_voice is not None:
            raise ValueError(
                "materialized_voice is not valid "
                "for a deferred voice selection"
            )

        return (
            None,
            None,
        )

    if isinstance(
        selection,
        ExistingVoiceSelection,
    ):
        if materialized_voice is not None:
            raise ValueError(
                "materialized_voice is only valid "
                "for a cloned voice selection"
            )

        return (
            selection.provider_id,
            selection.voice_id,
        )

    if isinstance(
        selection,
        ClonedVoiceSelection,
    ):
        if materialized_voice is None:
            raise ValueError(
                "Cloned voice must be materialized "
                "before companion finalization"
            )

        if not isinstance(
            materialized_voice,
            MaterializedVoiceAsset,
        ):
            raise TypeError(
                "materialized_voice must be a "
                "MaterializedVoiceAsset"
            )

        expected_upload_id = (
            selection.sample.upload_id
        )

        if (
            materialized_voice.source_upload_id
            != expected_upload_id
        ):
            raise ValueError(
                "Materialized voice does not match "
                "the selected clone upload"
            )

        return (
            materialized_voice.provider_id,
            materialized_voice.voice_id,
        )

    raise TypeError(
        "Unsupported voice selection type"
    )


def finalize_creation_review(
    review,
    *,
    companion_id=None,
    materialized_voice=None,
):
    """
    Convert an accepted creator review into the existing CompanionSeed
    persistence contract.

    This operation is pure. It does not create directories, write
    memory, invoke a model, materialize a voice, or activate a
    companion.
    """

    if not isinstance(
        review,
        CompanionCreationReview,
    ):
        raise TypeError(
            "review must be a CompanionCreationReview"
        )

    if companion_id is None:
        normalized_id = derive_companion_id(
            review.display_name
        )
    else:
        normalized_id = normalize_companion_id(
            companion_id
        )

    voice_provider, voice_name = (
        _resolve_voice(
            review,
            materialized_voice,
        )
    )

    memories = (
        starting_context_to_seed_memories(
            review.context
        )
    )

    return CompanionSeed(
        id=normalized_id,
        display_name=review.display_name,
        prompt_template=(
            review.prompt_template
        ),
        voice_provider=voice_provider,
        voice_name=voice_name,
        user_memories=(
            memories.user_memories
        ),
        companion_memories=(
            memories.companion_memories
        ),
        shared_memories=(
            memories.shared_memories
        ),
    )
