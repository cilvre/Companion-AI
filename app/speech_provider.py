from dataclasses import dataclass
from typing import (
    Protocol,
    runtime_checkable,
)


class RuntimeSpeechProviderUnavailable(
    RuntimeError
):
    """
    The active companion's configured runtime speech provider cannot be used.
    """


@dataclass(frozen=True)
class SpeechSynthesisRequest:
    """
    Provider-neutral input for one runtime speech synthesis operation.

    voice_id is the canonical provider-owned voice identifier stored by the
    companion profile. Providers decide how that identifier maps to their
    own runtime assets.
    """

    text: str
    companion_id: str
    voice_id: str

    def __post_init__(
        self,
    ):
        for field_name in (
            "text",
            "companion_id",
            "voice_id",
        ):
            value = getattr(
                self,
                field_name,
            )

            if not isinstance(
                value,
                str,
            ):
                raise TypeError(
                    f"{field_name} must be a string"
                )

            if not value.strip():
                raise ValueError(
                    f"{field_name} is required"
                )


@runtime_checkable
class RuntimeSpeechProvider(
    Protocol,
):
    """
    Runtime speech-synthesis contract.

    Concrete providers own transport, models, reference audio, voice
    materialization, and provider-specific synthesis settings. Runtime
    conversation code only supplies provider-neutral synthesis intent.
    """

    provider_id: str

    def synthesize(
        self,
        request: SpeechSynthesisRequest,
    ) -> str | None:
        ...


def resolve_runtime_speech_provider(
    provider_id,
) -> RuntimeSpeechProvider:
    """
    Resolve one configured provider without exposing provider details to the
    runtime speech-output path.

    Provider imports are deliberately lazy so merely importing the contract
    does not initialize an active-companion TTS backend.
    """

    if provider_id is None:
        raise RuntimeSpeechProviderUnavailable(
            "Active companion has a voice but no "
            "runtime speech provider is configured."
        )

    if not isinstance(
        provider_id,
        str,
    ):
        raise RuntimeSpeechProviderUnavailable(
            "Active companion runtime speech provider "
            "must be a string."
        )

    cleaned = provider_id.strip()

    if not cleaned:
        raise RuntimeSpeechProviderUnavailable(
            "Active companion has a voice but no "
            "runtime speech provider is configured."
        )

    if cleaned == "alltalk":
        from app.alltalk_speech_provider import (
            AllTalkSpeechProvider,
        )

        return AllTalkSpeechProvider()

    raise RuntimeSpeechProviderUnavailable(
        "Unsupported runtime speech provider: "
        f"{cleaned!r}"
    )
