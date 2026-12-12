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
from app.creator.voice_resolution import (
    CreatorVoiceSetupResolution,
)
from app.creator.voice_delivery import (
    CreatorVoiceDeliveryState,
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


def _resolve_voice_setup_resolution(
    voice_resolution,
    voice_delivery_state,
):
    """
    Resolve canonical Voice Setup and its provider-owned runtime delivery.

    Canonical voice identity belongs to Companion AI. Runtime provider and
    voice identifiers come only from a successfully provisioned delivery
    state and are never derived from canonical identity.
    """

    if not isinstance(
        voice_resolution,
        CreatorVoiceSetupResolution,
    ):
        raise TypeError(
            "voice_resolution must be a "
            "CreatorVoiceSetupResolution"
        )

    if not voice_resolution.resolved:
        raise ValueError(
            "Voice Setup must be resolved "
            "before companion finalization"
        )

    if (
        voice_delivery_state is not None
        and not isinstance(
            voice_delivery_state,
            CreatorVoiceDeliveryState,
        )
    ):
        raise TypeError(
            "voice_delivery_state must be a "
            "CreatorVoiceDeliveryState or None"
        )

    canonical_voice = (
        voice_resolution.canonical_voice
    )

    disposition = (
        voice_resolution.disposition
    )

    if canonical_voice is not None:
        if (
            voice_delivery_state is None
            or not voice_delivery_state.ready
        ):
            raise ValueError(
                "Accepted canonical voice requires "
                "ready runtime voice delivery"
            )

        return (
            canonical_voice,
            None,
            voice_delivery_state.provider_id,
            voice_delivery_state.voice_id,
        )

    if (
        voice_delivery_state is not None
        and voice_delivery_state.started
    ):
        raise ValueError(
            "A deferred or no-voice resolution "
            "cannot have runtime voice delivery"
        )

    return (
        None,
        (
            disposition.value
            if disposition is not None
            else None
        ),
        None,
        None,
    )

def finalize_creation_review(
    review,
    *,
    companion_id=None,
    voice_resolution,
    voice_delivery_state=None,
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

    (
        canonical_voice,
        voice_disposition,
        voice_provider,
        voice_name,
    ) = _resolve_voice_setup_resolution(
        voice_resolution,
        voice_delivery_state,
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
        canonical_voice=canonical_voice,
        voice_disposition=(
            voice_disposition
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
