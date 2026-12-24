from dataclasses import dataclass
from typing import (
    Protocol,
    runtime_checkable,
)

from app.speech_provider_selection import (
    SpeechProviderSelection,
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
    emotion: str | None = None
    speech_seed: int | None = None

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

        if self.emotion is not None:
            if not isinstance(self.emotion, str):
                raise TypeError(
                    "emotion must be a string or None"
                )
            if not self.emotion.strip():
                raise ValueError(
                    "emotion must not be blank"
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

    # Providers MAY also implement streaming synthesis:
    #
    #     def synthesize_streaming(
    #         self,
    #         request: SpeechSynthesisRequest,
    #         on_chunk,
    #     ) -> str | None: ...
    #
    # on_chunk(path) is called with each finished chunk WAV as soon as
    # it is ready; returning True means the callback took playback
    # ownership. The call returns None when everything was streamed,
    # or a full-reply WAV path as the blocking fallback when the
    # callback never takes ownership. Callers must duck-type via
    # hasattr(provider, "synthesize_streaming") — it is optional and
    # deliberately not part of the required protocol surface.


def _companion_provider_id(
    value,
) -> str:
    if value is None:
        raise RuntimeSpeechProviderUnavailable(
            "Active companion has a voice but "
            "no voice provider is configured."
        )

    if not isinstance(
        value,
        str,
    ):
        raise RuntimeSpeechProviderUnavailable(
            "Active companion voice provider "
            "must be a string."
        )

    cleaned = value.strip()

    if not cleaned:
        raise RuntimeSpeechProviderUnavailable(
            "Active companion has a voice but "
            "no voice provider is configured."
        )

    return cleaned


def resolve_runtime_speech_provider(
    companion_provider_id,
    selection,
    *,
    fast_speech=False,
) -> RuntimeSpeechProvider:
    """
    Resolve runtime speech from two separate authorities.

    The active companion owns canonical voice identity, including which
    provider owns that voice. Application settings own provider transport
    and provider-specific runtime configuration.

    Both authorities must identify the same provider. Missing or mismatched
    configuration fails closed instead of falling back to a hard-coded
    provider endpoint.
    """

    provider_id = _companion_provider_id(
        companion_provider_id
    )

    if selection is None:
        raise RuntimeSpeechProviderUnavailable(
            "No application speech provider is "
            "configured for the active companion."
        )

    if not isinstance(
        selection,
        SpeechProviderSelection,
    ):
        raise RuntimeSpeechProviderUnavailable(
            "Application speech provider "
            "configuration is invalid."
        )

    if (
        selection.provider_id
        != provider_id
    ):
        raise RuntimeSpeechProviderUnavailable(
            "Active companion voice provider "
            f"{provider_id!r} does not match "
            "configured application speech "
            f"provider {selection.provider_id!r}."
        )

    if provider_id == "qwen":
        from app.qwen_speech_provider import (
            QwenSpeechProvider,
        )

        # Token streaming is the preferred path whenever the sidecar
        # supports it, and the provider negotiates automatically: an
        # absent stream endpoint (404/405/501 or connection error)
        # falls back to the word-chunk contract before any audio is
        # delivered. So the default is ON unless the config explicitly
        # says otherwise - a stored True/False stays an operator
        # override (e.g. pinning an old sidecar to chunking).
        config = selection.config
        if isinstance(config, dict) and "token_streaming" not in config:
            config = {**config, "token_streaming": True}

        try:
            return QwenSpeechProvider(
                endpoint_url=(
                    selection.endpoint_url
                ),
                config=config,
                fast_speech=fast_speech,
            )
        except (
            TypeError,
            ValueError,
        ) as exc:
            raise RuntimeSpeechProviderUnavailable(
                "Qwen runtime speech provider "
                f"configuration is invalid: {exc}"
            ) from exc

    raise RuntimeSpeechProviderUnavailable(
        "Unsupported runtime speech provider: "
        f"{provider_id!r}"
    )
