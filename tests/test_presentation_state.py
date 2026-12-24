"""Milestone 6 increment 1: one presentation state per assistant turn."""

import random

from app.presentation_state import (
    DEGRADED_SPEECH_FAILED,
    DEGRADED_UNKNOWN_EMOTION,
    PresentationState,
    build_presentation_state,
    neutral_presentation_state,
)


class SeededRng:
    """Deterministic rng double: returns queued values in order."""

    def __init__(self, *values):
        self._values = list(values)

    def randint(self, _low, _high):
        return self._values.pop(0)


def test_build_state_carries_emotion_photos_and_seed():
    state = build_presentation_state(
        "warm",
        ["a caption", "  another  "],
        rng=SeededRng(4242),
    )

    assert state.emotion == "warm"
    assert state.photo_requests == ("a caption", "another")
    assert state.speech_seed == 4242
    assert state.degraded == ()


def test_one_seed_per_turn_stable_distinct_across_turns():
    first = build_presentation_state(None, rng=SeededRng(111))
    second = build_presentation_state(None, rng=SeededRng(222))

    assert first.speech_seed == 111
    assert second.speech_seed == 222
    assert first.speech_seed != second.speech_seed


def test_default_rng_produces_int_seed():
    state = build_presentation_state(None)
    assert isinstance(state.speech_seed, int)
    assert state.speech_seed >= 0


def test_unknown_emotion_degrades_never_raises():
    state = build_presentation_state("furious")

    assert state.emotion is None
    assert state.degraded == (DEGRADED_UNKNOWN_EMOTION,)


def test_none_emotion_is_clean_not_degraded():
    assert build_presentation_state(None).degraded == ()


def test_neutral_state_has_no_seed():
    state = neutral_presentation_state()

    assert state.emotion is None
    assert state.speech_seed is None
    assert state.photo_requests == ()
    assert state.degraded == ()


def test_with_degraded_is_idempotent_and_sorted():
    state = neutral_presentation_state()

    once = state.with_degraded(DEGRADED_SPEECH_FAILED)
    twice = once.with_degraded(DEGRADED_SPEECH_FAILED)
    both = twice.with_degraded(DEGRADED_UNKNOWN_EMOTION)

    assert once.degraded == (DEGRADED_SPEECH_FAILED,)
    assert twice.degraded == (DEGRADED_SPEECH_FAILED,)
    assert both.degraded == (
        DEGRADED_SPEECH_FAILED,
        DEGRADED_UNKNOWN_EMOTION,
    )


def test_with_degraded_rejects_unknown_flag():
    try:
        neutral_presentation_state().with_degraded("bogus")
    except ValueError:
        return
    raise AssertionError("unknown flag must raise")


def test_state_rejects_bad_fields():
    for kwargs in (
        {"emotion": "not-a-label"},
        {"speech_seed": -1},
        {"speech_seed": True},
        {"photo_requests": ("ok", "   ")},
        {"photo_requests": ["list"]},
        {"degraded": ("nope",)},
    ):
        try:
            PresentationState(**kwargs)
        except ValueError:
            continue
        raise AssertionError(f"must reject {kwargs}")


def test_state_is_frozen():
    state = neutral_presentation_state()
    try:
        state.emotion = "warm"
    except Exception:
        return
    raise AssertionError("presentation state must be frozen")


def test_speech_seed_reaches_qwen_payload_generation():
    """Provider injects the turn seed into runtime.generation.seed."""

    from app.qwen_speech_provider import QwenSpeechProvider
    from app.speech_provider import SpeechSynthesisRequest

    captured = []

    provider = QwenSpeechProvider.__new__(QwenSpeechProvider)
    provider.fast_speech = False
    provider.runtime_config = {
        "model": "Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice",
        "attention": "sdpa",
    }

    def fake_post(url, json=None, **kwargs):
        captured.append(json)

        class Response:
            def __enter__(self):
                return self

            def read(self):
                return b"RIFF" + b"\x00" * 40

        return Response()

    provider.endpoint_url = "http://tts.test"
    provider._post = fake_post
    provider._store_audio = lambda *args, **kwargs: "/tmp/x.wav"

    request = SpeechSynthesisRequest(
        text="hello",
        companion_id="test",
        voice_id="voice-1",
        emotion="warm",
        speech_seed=999,
    )

    try:
        provider.synthesize(request)
    except Exception:
        pass  # wav decode on stub bytes is irrelevant here

    assert captured, "no synthesis payload captured"
    assert captured[0]["runtime"]["generation"]["seed"] == 999


def test_no_seed_leaves_generation_untouched():
    from app.qwen_speech_provider import QwenSpeechProvider
    from app.speech_provider import SpeechSynthesisRequest

    captured = []

    provider = QwenSpeechProvider.__new__(QwenSpeechProvider)
    provider.fast_speech = False
    provider.runtime_config = {
        "model": "Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice",
    }

    def fake_post(url, json=None, **kwargs):
        captured.append(json)

        class Response:
            def __enter__(self):
                return self

            def read(self):
                return b"RIFF" + b"\x00" * 40

        return Response()

    provider.endpoint_url = "http://tts.test"
    provider._post = fake_post
    provider._store_audio = lambda *args, **kwargs: "/tmp/x.wav"

    request = SpeechSynthesisRequest(
        text="hello",
        companion_id="test",
        voice_id="voice-1",
    )

    try:
        provider.synthesize(request)
    except Exception:
        pass

    assert captured
    assert "generation" not in captured[0].get("runtime", {})
