from types import SimpleNamespace

import pytest

import app.speech_output as speech_output
from app.speech_provider_selection import (
    SpeechProviderSelection,
)


class FakeSpeechProvider:
    provider_id = "test-speech"

    def __init__(
        self,
        generated,
        *,
        output="/tmp/generated.wav",
    ):
        self.generated = generated
        self.output = output

    def synthesize(
        self,
        request,
    ):
        self.generated.append(
            request
        )

        return self.output


def configure_test_voice(
    monkeypatch,
    generated,
):
    companion = SimpleNamespace(
        id="rowan",
        display_name="Rowan",
        voice_provider="test-speech",
        voice_name="rowan-canonical",
    )

    selection = SpeechProviderSelection(
        provider_id="test-speech",
        endpoint_url=(
            "http://speech.test"
        ),
        config={
            "runtime": {
                "model": "runtime-a",
            },
        },
    )

    resolved = []

    monkeypatch.setattr(
        speech_output,
        "ACTIVE_COMPANION",
        companion,
    )

    monkeypatch.setattr(
        speech_output,
        "COMPANION_DISPLAY_NAME",
        companion.display_name,
    )

    def resolve(
        provider_id,
        configured_selection,
        *,
        fast_speech=False,
    ):
        resolved.append(
            (
                provider_id,
                configured_selection,
            )
        )

        return FakeSpeechProvider(
            generated
        )

    monkeypatch.setattr(
        speech_output,
        "resolve_runtime_speech_provider",
        resolve,
    )

    return resolved, selection


def test_speech_output_uses_saved_output_device(
    monkeypatch,
):
    generated = []

    resolved, selection = (
        configure_test_voice(
            monkeypatch,
            generated,
        )
    )

    monkeypatch.setattr(
        speech_output,
        "APPLICATION_SETTINGS",
        SimpleNamespace(
            state=lambda: SimpleNamespace(
                output_device_id="sink.usb",
                speech_provider=selection,
                fast_speech=False,
            )
        ),
    )

    seen = []

    monkeypatch.setattr(
        speech_output,
        "play_audio",
        lambda audio_file, **kwargs: (
            seen.append(
                (
                    audio_file,
                    kwargs,
                )
            )
        ),
    )

    speech_output.speak_companion(
        "Hello",
        volume=0.42,
    )

    assert resolved == [
        (
            "test-speech",
            selection,
        )
    ]

    assert len(generated) == 1

    request = generated[0]

    assert request.text == "Hello"
    assert request.companion_id == "rowan"
    assert request.voice_id == "rowan-canonical"

    assert seen == [
        (
            "/tmp/generated.wav",
            {
                "volume": 0.42,
                "output_device_id": (
                    "sink.usb"
                ),
            },
        )
    ]


def test_speech_output_uses_system_default_when_unset(
    monkeypatch,
):
    generated = []

    resolved, selection = (
        configure_test_voice(
            monkeypatch,
            generated,
        )
    )

    monkeypatch.setattr(
        speech_output,
        "APPLICATION_SETTINGS",
        SimpleNamespace(
            state=lambda: SimpleNamespace(
                output_device_id=None,
                speech_provider=selection,
                fast_speech=False,
            )
        ),
    )

    seen = []

    monkeypatch.setattr(
        speech_output,
        "play_audio",
        lambda audio_file, **kwargs: (
            seen.append(kwargs)
        ),
    )

    speech_output.speak_companion(
        "Hello",
        volume=0.5,
    )

    assert resolved == [
        (
            "test-speech",
            selection,
        )
    ]

    assert len(generated) == 1

    assert seen == [
        {
            "volume": 0.5,
            "output_device_id": None,
        }
    ]


def test_speech_output_skips_tts_when_active_companion_has_no_voice(
    monkeypatch,
):
    monkeypatch.setattr(
        speech_output,
        "ACTIVE_COMPANION",
        SimpleNamespace(
            id="silent",
            voice_provider=None,
            voice_name=None,
        ),
    )

    def unexpected_provider(
        provider_id,
        selection,
    ):
        pytest.fail(
            "A no-voice companion must not "
            "resolve a speech provider"
        )

    monkeypatch.setattr(
        speech_output,
        "resolve_runtime_speech_provider",
        unexpected_provider,
    )

    class UnexpectedSettings:
        def state(
            self,
        ):
            pytest.fail(
                "A no-voice companion must not "
                "read speech provider settings"
            )

    monkeypatch.setattr(
        speech_output,
        "APPLICATION_SETTINGS",
        UnexpectedSettings(),
    )

    played = []

    monkeypatch.setattr(
        speech_output,
        "play_audio",
        lambda *args, **kwargs: (
            played.append(
                (
                    args,
                    kwargs,
                )
            )
        ),
    )

    result = (
        speech_output.speak_companion(
            "Hello without a voice."
        )
    )

    assert result is None
    assert played == []


class StreamingFakeProvider:
    """Provider implementing the optional streaming contract."""

    provider_id = "test-speech"

    def __init__(self, chunk_paths):
        self.chunk_paths = chunk_paths
        self.requests = []

    def synthesize(self, request):
        raise AssertionError(
            "blocking synthesize must not run when streaming"
        )

    def synthesize_streaming(self, request, on_chunk):
        self.requests.append(request)
        for path in self.chunk_paths:
            if not on_chunk(path):
                return "/tmp/stitched.wav"
        return None


def configure_streaming_provider(
    monkeypatch,
    provider,
):
    companion = SimpleNamespace(
        id="rowan",
        display_name="Rowan",
        voice_provider="test-speech",
        voice_name="rowan-canonical",
    )

    selection = SpeechProviderSelection(
        provider_id="test-speech",
        endpoint_url="http://speech.test",
        config={"runtime": {"model": "runtime-a"}},
    )

    monkeypatch.setattr(
        speech_output,
        "ACTIVE_COMPANION",
        companion,
    )
    monkeypatch.setattr(
        speech_output,
        "COMPANION_DISPLAY_NAME",
        companion.display_name,
    )
    monkeypatch.setattr(
        speech_output,
        "resolve_runtime_speech_provider",
        lambda provider_id, configured_selection, **kwargs: provider,
    )
    monkeypatch.setattr(
        speech_output,
        "APPLICATION_SETTINGS",
        SimpleNamespace(
            state=lambda: SimpleNamespace(
                output_device_id="sink.usb",
                speech_provider=selection,
                fast_speech=False,
            )
        ),
    )

    played = []

    def fake_play(audio_file, **kwargs):
        played.append((audio_file, kwargs))
        return SimpleNamespace(
            fallback=False,
            effective_volume=kwargs.get("volume"),
            requested_output_device_id=kwargs.get(
                "output_device_id"
            ),
            fallback_reason=None,
        )

    monkeypatch.setattr(
        speech_output,
        "play_audio",
        fake_play,
    )

    return played


def test_speak_companion_streams_chunks_by_default(monkeypatch):
    provider = StreamingFakeProvider(
        ["/tmp/chunk1.wav", "/tmp/chunk2.wav"]
    )
    played = configure_streaming_provider(monkeypatch, provider)

    result = speech_output.speak_companion(
        "Hello there, friend.",
        volume=0.5,
    )

    # Each streamed chunk was played through play_audio with the
    # caller's volume and the saved output device.
    assert [path for path, _ in played] == [
        "/tmp/chunk1.wav",
        "/tmp/chunk2.wav",
    ]
    assert all(
        kwargs["volume"] == 0.5 for _, kwargs in played
    )
    assert all(
        kwargs["output_device_id"] == "sink.usb"
        for _, kwargs in played
    )
    assert result is not None
    assert len(provider.requests) == 1


def test_speak_companion_plays_stitched_fallback_when_stream_declined(
    monkeypatch,
):
    class DecliningProvider(StreamingFakeProvider):
        def synthesize_streaming(self, request, on_chunk):
            if not on_chunk("/tmp/chunk1.wav"):
                return "/tmp/stitched.wav"
            return None

    provider = DecliningProvider(["/tmp/chunk1.wav"])
    played = configure_streaming_provider(monkeypatch, provider)

    # A caller callback that declines chunks routes to the stitched
    # blocking fallback path.
    result = speech_output.speak_companion(
        "Hello there, friend.",
        on_chunk=lambda path: False,
    )

    assert [path for path, _ in played] == ["/tmp/stitched.wav"]
    assert result is not None


def test_speak_companion_reports_streaming_playback_error(monkeypatch):
    provider = StreamingFakeProvider(["/tmp/chunk1.wav"])
    played = configure_streaming_provider(monkeypatch, provider)

    def broken_play(audio_file, **kwargs):
        played.append((audio_file, kwargs))
        raise RuntimeError("no such device")

    monkeypatch.setattr(
        speech_output,
        "play_audio",
        broken_play,
    )

    # A playback failure must not raise out of speak_companion.
    result = speech_output.speak_companion(
        "Hello there, friend.",
    )

    assert result is None
    assert [path for path, _ in played] == ["/tmp/chunk1.wav"]
