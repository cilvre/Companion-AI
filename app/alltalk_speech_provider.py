from app.speech_provider import (
    SpeechSynthesisRequest,
)


class AllTalkSpeechProvider:
    """
    Runtime compatibility provider for the existing AllTalk adapter.

    app.tts remains unchanged during the provider-boundary migration. It
    still owns the existing AllTalk request and host-output-path behavior.

    The provider-neutral request already carries companion_id and voice_id
    so future providers do not need to depend on app.config globals.
    """

    provider_id = "alltalk"

    def __init__(
        self,
        *,
        generate=None,
    ):
        if (
            generate is not None
            and not callable(generate)
        ):
            raise TypeError(
                "generate must be callable"
            )

        self._generate = generate

    def synthesize(
        self,
        request: SpeechSynthesisRequest,
    ) -> str | None:
        if not isinstance(
            request,
            SpeechSynthesisRequest,
        ):
            raise TypeError(
                "request must be a "
                "SpeechSynthesisRequest"
            )

        generate = self._generate

        if generate is None:
            # Lazy import preserves the existing AllTalk adapter while
            # preventing provider-specific imports from leaking into the
            # generic runtime speech path.
            from app.tts import generate_voice

            generate = generate_voice

        return generate(
            request.text
        )
