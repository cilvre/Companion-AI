from app.speech_provider_catalog import (
    AvailableSpeechProvider,
)
from app.speech_provider_selection import (
    SpeechProviderSelection,
)


class BuiltinSpeechProviderCatalog:
    """
    Read-only catalog of speech-provider implementations shipped with the app.

    Provider-specific defaults live here rather than in Settings JavaScript.
    Merely listing a provider never changes durable application settings.
    """

    def list_providers(
        self,
    ):
        return (
            AvailableSpeechProvider(
                provider_id="alltalk",
                display_name="AllTalk",
                description=(
                    "Local AllTalk speech synthesis "
                    "server."
                ),
                endpoint_required=True,
                default_selection=(
                    SpeechProviderSelection(
                        provider_id="alltalk",
                        endpoint_url=(
                            "http://127.0.0.1:7851/"
                            "api/tts-generate"
                        ),
                        config={
                            "host_output_dir": (
                                "~/alltalk/outputs"
                            ),
                            "language": "en",
                            "timeout_seconds": 180,
                        },
                    )
                ),
            ),
            AvailableSpeechProvider(
                provider_id="qwen",
                display_name="Qwen3-TTS",
                description=(
                    "External Qwen3-TTS runtime "
                    "speech service."
                ),
                endpoint_required=True,
                default_selection=(
                    SpeechProviderSelection(
                        provider_id="qwen",
                        endpoint_url=(
                            "http://127.0.0.1:9000/"
                            "api/synthesize"
                        ),
                        config={
                            "runtime": {
                                "model": (
                                    "Qwen/"
                                    "Qwen3-TTS-12Hz-"
                                    "0.6B-Base"
                                ),
                                "attention": "sdpa",
                            },
                        },
                    )
                ),
            ),
        )
