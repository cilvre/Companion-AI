from dataclasses import dataclass
from threading import RLock

from app.presentation_state import (
    PresentationState,
    neutral_presentation_state,
)
from app.speech_output import speak_companion


@dataclass(frozen=True)
class AudioOutputState:
    voice_enabled: bool
    volume: float


@dataclass(frozen=True)
class AudioPlaybackState:
    fallback_active: bool
    effective_volume: float | None
    requested_output_device_id: str | None
    fallback_reason: str | None


class CompanionAudioOutput:
    """
    Runtime companion speech-output settings.

    Input modality is deliberately irrelevant here. Typed and spoken
    turns may both produce TTS when voice output is enabled.
    """

    def __init__(
        self,
        *,
        voice_enabled: bool = True,
        volume: float = 1.0,
    ):
        self._lock = RLock()
        self._speech_lock = RLock()

        self._voice_enabled = bool(
            voice_enabled
        )

        self._volume = self._validate_volume(
            volume
        )

        self._playback_state = (
            AudioPlaybackState(
                fallback_active=False,
                effective_volume=None,
                requested_output_device_id=None,
                fallback_reason=None,
            )
        )

    @staticmethod
    def _validate_volume(
        volume,
    ) -> float:
        if isinstance(volume, bool) or not isinstance(
            volume,
            (int, float),
        ):
            raise TypeError(
                "volume must be a number"
            )

        value = float(volume)

        if not 0.0 <= value <= 1.0:
            raise ValueError(
                "volume must be between 0.0 and 1.0"
            )

        return value

    def state(self) -> AudioOutputState:
        with self._lock:
            return AudioOutputState(
                voice_enabled=self._voice_enabled,
                volume=self._volume,
            )

    def playback_state(
        self,
    ) -> AudioPlaybackState:
        with self._lock:
            return self._playback_state

    def clear_playback_state(self):
        with self._lock:
            self._playback_state = (
                AudioPlaybackState(
                    fallback_active=False,
                    effective_volume=None,
                    requested_output_device_id=None,
                    fallback_reason=None,
                )
            )

    def set_voice_enabled(
        self,
        enabled: bool,
    ) -> AudioOutputState:
        if not isinstance(enabled, bool):
            raise TypeError(
                "enabled must be a boolean"
            )

        with self._lock:
            self._voice_enabled = enabled
            return self.state()

    def set_volume(
        self,
        volume,
    ) -> AudioOutputState:
        value = self._validate_volume(
            volume
        )

        with self._lock:
            self._volume = value
            return self.state()

    def speak(
        self,
        text: str | None,
        *,
        presentation: PresentationState | None = None,
        emotion: str | None = None,
        on_chunk=None,
        on_artifact=None,
    ) -> bool:
        """Speak one companion reply under its turn's presentation state.

        ``presentation`` is the turn's single delivery decision (emotion,
        speech seed). The bare ``emotion=`` keyword remains as a
        transition shim for callers that have not adopted the state yet;
        when both are given, the state wins.

        ``voice_enabled`` gates delivery, never generation: when the
        toggle is off the reply is still synthesized and retained (the
        transcript message keeps its speech artifact so ▶ replay works
        after the toggle returns), but no chunk is delivered to a
        player and local playback is suppressed.
        """

        if not text or not text.strip():
            return False

        with self._lock:
            enabled = self._voice_enabled
            volume = self._volume

        state = presentation or neutral_presentation_state()

        if not enabled:
            # Claim every streamed chunk without delivering it: the
            # browser must not receive audio for a muted turn, and the
            # provider must not fall back to stitched playback.
            on_chunk = lambda path: True

        with self._speech_lock:
            result = speak_companion(
                text,
                volume=volume,
                emotion=state.emotion or emotion,
                speech_seed=state.speech_seed,
                on_chunk=on_chunk,
                on_artifact=on_artifact,
                deliver=enabled,
            )

        if result is not None:
            with self._lock:
                self._playback_state = (
                    AudioPlaybackState(
                        fallback_active=(
                            result.fallback
                        ),
                        effective_volume=(
                            result.effective_volume
                        ),
                        requested_output_device_id=(
                            result.requested_output_device_id
                        ),
                        fallback_reason=(
                            result.fallback_reason
                        ),
                    )
                )

        return True


AUDIO_OUTPUT = CompanionAudioOutput()
