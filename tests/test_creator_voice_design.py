from dataclasses import (
    FrozenInstanceError,
)

import pytest

from app.creator.voice_candidates import (
    CreatorVoiceCandidateListing,
)
from app.creator.voice_design import (
    CreatorVoiceDesignGenerator,
    CreatorVoiceDesignRequest,
    CreatorVoiceDesignResult,
    CreatorVoiceDesignUnavailable,
    DEFAULT_CREATOR_VOICE_DESIGN_TEXT,
    MAX_CREATOR_VOICE_DESIGN_DESCRIPTION_CHARS,
)
from app.creator.voice_identity import (
    CreatorVoiceCandidate,
    CreatorVoiceCandidateKind,
)


def designed_listing(
    *,
    candidate_id="design-preview-1",
):
    return CreatorVoiceCandidateListing(
        candidate=(
            CreatorVoiceCandidate(
                provider_id="qwen",
                candidate_id=candidate_id,
                kind="designed",
            )
        ),
        label="Designed preview",
    )


def request():
    return CreatorVoiceDesignRequest(
        description=(
            "Warm, natural adult voice with "
            "calm conversational delivery."
        ),
        preview_text=(
            DEFAULT_CREATOR_VOICE_DESIGN_TEXT
        ),
        language="English",
    )


def test_design_request_normalizes_creator_intent():
    value = CreatorVoiceDesignRequest(
        description=(
            "  Warm, expressive conversational voice.  "
        ),
        preview_text=(
            "  Hello from the preview.  "
        ),
        language=" English ",
    )

    assert value.description == (
        "Warm, expressive conversational voice."
    )

    assert value.preview_text == (
        "Hello from the preview."
    )

    assert value.language == "English"


@pytest.mark.parametrize(
    "field_name",
    (
        "description",
        "preview_text",
        "language",
    ),
)
def test_design_request_requires_text_fields(
    field_name,
):
    values = {
        "description": "Warm voice.",
        "preview_text": (
            DEFAULT_CREATOR_VOICE_DESIGN_TEXT
        ),
        "language": "English",
    }

    values[
        field_name
    ] = "   "

    with pytest.raises(
        ValueError,
        match=field_name,
    ):
        CreatorVoiceDesignRequest(
            **values
        )


def test_design_request_accepts_maximum_description_length():
    description = (
        "x"
        * MAX_CREATOR_VOICE_DESIGN_DESCRIPTION_CHARS
    )

    value = CreatorVoiceDesignRequest(
        description=description,
        preview_text=(
            DEFAULT_CREATOR_VOICE_DESIGN_TEXT
        ),
        language="English",
    )

    assert value.description == description


def test_design_request_rejects_description_over_maximum():
    description = (
        "x"
        * (
            MAX_CREATOR_VOICE_DESIGN_DESCRIPTION_CHARS
            + 1
        )
    )

    with pytest.raises(
        ValueError,
        match=(
            "description must not exceed "
            "500 characters"
        ),
    ):
        CreatorVoiceDesignRequest(
            description=description,
            preview_text=(
                DEFAULT_CREATOR_VOICE_DESIGN_TEXT
            ),
            language="English",
        )


def test_design_request_bounds_normalized_description():
    value = CreatorVoiceDesignRequest(
        description=(
            "  "
            + (
                "x"
                * MAX_CREATOR_VOICE_DESIGN_DESCRIPTION_CHARS
            )
            + "  "
        ),
        preview_text=(
            DEFAULT_CREATOR_VOICE_DESIGN_TEXT
        ),
        language="English",
    )

    assert len(
        value.description
    ) == (
        MAX_CREATOR_VOICE_DESIGN_DESCRIPTION_CHARS
    )


def test_design_request_contains_no_provider_or_canonical_identity():
    value = request()

    for field_name in (
        "provider_id",
        "model",
        "candidate_id",
        "canonical_voice_id",
        "voice_id",
        "path",
        "audio",
        "audio_bytes",
        "delivery_profile",
        "provisioning",
    ):
        assert not hasattr(
            value,
            field_name,
        )


def test_design_result_accepts_only_designed_candidates():
    listing = designed_listing()

    result = CreatorVoiceDesignResult(
        candidates=(
            listing,
        )
    )

    assert result.candidates == (
        listing,
    )

    assert (
        result
        .candidates[0]
        .candidate
        .kind
        is CreatorVoiceCandidateKind.DESIGNED
    )


def test_design_result_rejects_cloned_candidate():
    listing = CreatorVoiceCandidateListing(
        candidate=(
            CreatorVoiceCandidate(
                provider_id="qwen",
                candidate_id="clone-1",
                kind="cloned",
            )
        ),
        label="Clone preview",
    )

    with pytest.raises(
        ValueError,
        match="only designed",
    ):
        CreatorVoiceDesignResult(
            candidates=(
                listing,
            )
        )


def test_design_result_rejects_empty_candidate_set():
    with pytest.raises(
        ValueError,
        match="at least one",
    ):
        CreatorVoiceDesignResult(
            candidates=()
        )


def test_design_result_rejects_duplicate_candidate_identity():
    first = designed_listing(
        candidate_id="design-preview-1"
    )

    second = CreatorVoiceCandidateListing(
        candidate=(
            CreatorVoiceCandidate(
                provider_id="qwen",
                candidate_id=(
                    "design-preview-1"
                ),
                kind="designed",
            )
        ),
        label="Duplicate label",
    )

    with pytest.raises(
        ValueError,
        match="duplicate",
    ):
        CreatorVoiceDesignResult(
            candidates=(
                first,
                second,
            )
        )


def test_design_contracts_are_immutable():
    value = request()

    with pytest.raises(
        FrozenInstanceError
    ):
        value.description = "Changed"


def test_design_generator_protocol_is_runtime_checkable():
    class FakeGenerator:
        def generate_candidates(
            self,
            request,
        ):
            return CreatorVoiceDesignResult(
                candidates=(
                    designed_listing(),
                )
            )

    assert isinstance(
        FakeGenerator(),
        CreatorVoiceDesignGenerator,
    )


def test_design_generator_protocol_rejects_missing_operation():
    class NotAGenerator:
        pass

    assert not isinstance(
        NotAGenerator(),
        CreatorVoiceDesignGenerator,
    )


def test_design_unavailable_is_runtime_error():
    error = CreatorVoiceDesignUnavailable(
        "Voice Design unavailable"
    )

    assert isinstance(
        error,
        RuntimeError,
    )
