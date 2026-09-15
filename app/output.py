from dataclasses import dataclass
from threading import RLock

from app.speech_output import speak_companion


@dataclass(frozen=True)
class AudioOutputState:
    voice_enabled: bool
    volume: float


class CompanionAudioOutput:
    """
    Runtime companion speech-output settings.

    Input modality is deliberately irrelevant here. Typed and spoken
    turns may both produce TTS when voice output is enabled.

    Settings are session-local for now. Persistence can be added later
    without changing the conversation path.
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
    ) -> bool:
        if not text or not text.strip():
            return False

        with self._lock:
            enabled = self._voice_enabled
            volume = self._volume

        if not enabled:
            return False

        # Keep AllTalk generation and playback serialized even if
        # multiple future UI requests arrive close together.
        with self._speech_lock:
            speak_companion(
                text,
                volume=volume,
            )

        return True


AUDIO_OUTPUT = CompanionAudioOutput()
