from app.speech_provider_catalog import (
    AvailableSpeechProvider,
)
from app.speech_provider_selection import (
    SpeechProviderSelection,
)
from app.resource_fitment import (
    ACCELERATOR_MEMORY,
    WorkloadFitmentMode,
    WorkloadFitmentRequirement,
)


_GIB = 1024 * 1024 * 1024
_MIB = 1024 * 1024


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
                                    "1.7B-CustomVoice"
                                ),
                                "attention": "sdpa",
                            },
                            "voice_design": {
                                "endpoint_url": (
                                    "http://127.0.0.1:9001/"
                                    "api/voice-design"
                                ),
                                "deployment": "local",
                                "execution_target": None,
                                "model": (
                                    "Qwen/"
                                    "Qwen3-TTS-12Hz-"
                                    "1.7B-VoiceDesign"
                                ),
                                "attention": "sdpa",
                                "generation": {},
                            },
                        },
                    )
                ),
                runtime_fitment=(
                    WorkloadFitmentRequirement(
                        workload_id=(
                            "speech:qwen:"
                            "Qwen3-TTS-12Hz-"
                            "1.7B-CustomVoice"
                        ),
                        modes=(
                            WorkloadFitmentMode(
                                mode_id=(
                                    "nvidia_gpu"
                                ),
                                resource_kind=(
                                    ACCELERATOR_MEMORY
                                ),
                                required_memory_bytes=(
                                    5
                                    * _GIB
                                ),
                                safety_margin_bytes=(
                                    512
                                    * _MIB
                                ),
                                supported_backends=(
                                    "nvidia",
                                ),
                            ),
                        ),
                    )
                ),
                advisory_notes=(
                    (
                        "Qwen CPU execution is "
                        "available through the "
                        "external service, but "
                        "CPU RAM and performance "
                        "have not yet been "
                        "characterized for "
                        "fitment."
                    ),
                    (
                        "The NVIDIA estimate is "
                        "a conservative advisory "
                        "runtime profile, not a "
                        "memory reservation."
                    ),
                ),
            ),
        )
