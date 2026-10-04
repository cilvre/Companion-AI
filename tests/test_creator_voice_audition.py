import pytest

from app.creator.voice_audition import (
    CreatorVoiceAuditionRequest,
)
from app.creator.voice_identity import (
    CreatorVoiceCandidate,
)
from app.voice_catalog import (
    AvailableVoice,
)


def test_audition_request_accepts_installed_voice_target():
    target = AvailableVoice(
        provider_id="speech-provider",
        voice_id="voice-17.wav",
        display_name="Warm Voice",
    )

    request = CreatorVoiceAuditionRequest(
        target=target,
        text="Hello.",
    )

    assert request.target is target
    assert request.text == "Hello."


def test_audition_request_accepts_generated_candidate_target():
    target = CreatorVoiceCandidate(
        provider_id="qwen",
        candidate_id="design-option-2",
        kind="designed",
    )

    request = CreatorVoiceAuditionRequest(
        target=target,
        text="Hello.",
    )

    assert request.target is target
    assert request.text == "Hello."


def test_audition_request_rejects_unstructured_target():
    with pytest.raises(
        TypeError,
        match="target",
    ):
        CreatorVoiceAuditionRequest(
            target="candidate-001",
            text="Hello.",
        )
