from copy import deepcopy

import requests

from app.creator.voice_candidate_storage import (
    CreatorVoiceCandidateStorageError,
    CreatorVoiceCandidateStore,
)
from app.creator.voice_design import (
    CreatorVoiceDesignRequest,
    CreatorVoiceDesignResult,
    CreatorVoiceDesignUnavailable,
)
from app.creator.voice_identity import (
    CreatorVoiceCandidateKind,
)
from app.creator.resource_lifecycle import (
    VoiceWorkloadRequirement,
)
from app.deployment_topology import (
    normalize_provider_deployment,
)


_DEFAULT_TIMEOUT_SECONDS = 180.0

_MIB = 1024 * 1024

QWEN_VOICE_DESIGN_CHARACTERIZED_MODEL_ID = (
    "Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign"
)

QWEN_VOICE_DESIGN_COLD_REQUIRED_VRAM_BYTES = (
    4352 * _MIB
)

QWEN_VOICE_DESIGN_COLD_SAFETY_MARGIN_BYTES = (
    512 * _MIB
)

_VOICE_DESIGN_EXECUTION_TARGETS = frozenset(
    {
        "cpu",
        "mps",
        "accelerator",
    }
)


_VOICE_DESIGN_CONFIG_FIELDS = frozenset(
    {
        "endpoint_url",
        "deployment",
        "execution_target",
        "resource_id",
        "model",
        "attention",
        "generation",
        "timeout_seconds",
        "variants_per_generation",
        # Owned by the GPU swap coordinator (app.creator_voice_gpu);
        # the generator ignores them. Without these the swap feature
        # could never be configured: the factory reads swap_command
        # from this same dict, but validation rejected it at startup.
        "swap_command",
        "swap_timeout_seconds",
        "swap_marker_path",
    }
)

# Variants generated per Creator "generate" click. Each variant is one
# service POST (the service samples naturally, so variants differ).
DEFAULT_VARIANTS_PER_GENERATION = 4
MAX_VARIANTS_PER_GENERATION = 8


def _required_text(
    value,
    *,
    field_name,
):
    if not isinstance(
        value,
        str,
    ):
        raise TypeError(
            f"{field_name} must be a string"
        )

    value = value.strip()

    if not value:
        raise ValueError(
            f"{field_name} is required"
        )

    return value


def _optional_text(
    value,
    *,
    field_name,
):
    if value is None:
        return None

    return _required_text(
        value,
        field_name=field_name,
    )


def _optional_execution_target(
    value,
):
    if value is None:
        return None

    value = _required_text(
        value,
        field_name=(
            "config.voice_design.execution_target"
        ),
    )

    if (
        value
        not in _VOICE_DESIGN_EXECUTION_TARGETS
    ):
        raise ValueError(
            "config.voice_design.execution_target "
            "must be cpu, mps, or accelerator"
        )

    return value


def _voice_design_config(
    config,
):
    """
    Extract only Qwen configuration owned by creator-time VoiceDesign.

    The separate VoiceDesign endpoint is explicit. It is never inferred from
    the ordinary runtime synthesis endpoint because the two service roles may
    have different deployment locations, processes, or hardware.

    runtime and provisioning configuration remain outside this adapter.
    """

    if config is None:
        config = {}

    if not isinstance(
        config,
        dict,
    ):
        raise TypeError(
            "config must be an object or null"
        )

    voice_design = config.get(
        "voice_design"
    )

    if not isinstance(
        voice_design,
        dict,
    ):
        raise ValueError(
            "config.voice_design must be "
            "an object"
        )

    voice_design = deepcopy(
        voice_design
    )

    unknown = (
        set(voice_design)
        - _VOICE_DESIGN_CONFIG_FIELDS
    )

    if unknown:
        raise ValueError(
            "Unsupported config.voice_design "
            "field: "
            + ", ".join(
                sorted(
                    unknown
                )
            )
        )

    deployment = (
        normalize_provider_deployment(
            voice_design.get(
                "deployment"
            ),
            field_name=(
                "config.voice_design.deployment"
            ),
        )
    )

    execution_target = (
        _optional_execution_target(
            voice_design.get(
                "execution_target"
            )
        )
    )

    resource_id = _optional_text(
        voice_design.get(
            "resource_id"
        ),
        field_name=(
            "config.voice_design.resource_id"
        ),
    )

    if (
        execution_target is not None
        and deployment != "local"
    ):
        raise ValueError(
            "config.voice_design.execution_target "
            "requires deployment 'local'"
        )

    if (
        resource_id is not None
        and deployment != "local"
    ):
        raise ValueError(
            "config.voice_design.resource_id "
            "requires deployment 'local'"
        )

    if (
        execution_target in ("cpu", "mps")
        and resource_id is not None
    ):
        raise ValueError(
            "config.voice_design.resource_id "
            "must be null when execution_target "
            "is "
            + repr(execution_target)
        )

    if (
        execution_target == "accelerator"
        and resource_id is None
    ):
        raise ValueError(
            "config.voice_design.resource_id "
            "is required when execution_target "
            "is 'accelerator'"
        )

    if "endpoint_url" not in voice_design:
        raise ValueError(
            "config.voice_design.endpoint_url "
            "is required"
        )

    endpoint_url = _required_text(
        voice_design[
            "endpoint_url"
        ],
        field_name=(
            "config.voice_design.endpoint_url"
        ),
    )

    if "model" not in voice_design:
        raise ValueError(
            "config.voice_design.model "
            "is required"
        )

    model = _required_text(
        voice_design[
            "model"
        ],
        field_name=(
            "config.voice_design.model"
        ),
    )

    attention = voice_design.get(
        "attention"
    )

    if attention is not None:
        attention = _required_text(
            attention,
            field_name=(
                "config.voice_design.attention"
            ),
        )

    generation = voice_design.get(
        "generation",
        {},
    )

    if not isinstance(
        generation,
        dict,
    ):
        raise TypeError(
            "config.voice_design.generation "
            "must be an object"
        )

    generation = deepcopy(
        generation
    )

    variants = voice_design.get(
        "variants_per_generation",
        DEFAULT_VARIANTS_PER_GENERATION,
    )

    if (
        not isinstance(variants, int)
        or isinstance(variants, bool)
        or variants < 1
        or variants > MAX_VARIANTS_PER_GENERATION
    ):
        raise ValueError(
            "config.voice_design.variants_per_generation "
            "must be an integer between 1 and "
            f"{MAX_VARIANTS_PER_GENERATION}"
        )

    timeout_seconds = (
        voice_design.get(
            "timeout_seconds",
            _DEFAULT_TIMEOUT_SECONDS,
        )
    )

    if (
        isinstance(
            timeout_seconds,
            bool,
        )
        or not isinstance(
            timeout_seconds,
            (
                int,
                float,
            ),
        )
    ):
        raise TypeError(
            "config.voice_design.timeout_seconds "
            "must be a number"
        )

    timeout_seconds = float(
        timeout_seconds
    )

    if timeout_seconds <= 0:
        raise ValueError(
            "config.voice_design.timeout_seconds "
            "must be positive"
        )

    return {
        "endpoint_url": endpoint_url,
        "deployment": deployment,
        "execution_target": execution_target,
        "resource_id": resource_id,
        "model": model,
        "attention": attention,
        "generation": generation,
        "timeout_seconds": timeout_seconds,
        "variants_per_generation": variants,
    }


def qwen_voice_design_cold_start_requirement(
    config,
):
    """
    Return the characterized cold-start requirement when it applies.

    The current profile is intentionally narrow. It represents empirical
    NVIDIA measurements for the 1.7B VoiceDesign model using SDPA. It is not
    silently reused for another model, attention implementation, backend,
    remote deployment, or an unconfirmed local accelerator.

    The requirement is incremental from current free VRAM through a resident
    service and a supported maximum-size generation request. Lifecycle
    decisions remain outside this provider adapter.
    """

    voice_design = _voice_design_config(
        config
    )

    resource_id = (
        voice_design[
            "resource_id"
        ]
    )

    execution_target = (
        voice_design[
            "execution_target"
        ]
    )

    if (
        voice_design[
            "deployment"
        ]
        != "local"
        or execution_target
        not in {
            None,
            "accelerator",
        }
        or resource_id is None
        or not resource_id.startswith(
            (
                "nvidia:",
                "rocm:",
            )
        )
        or voice_design[
            "model"
        ]
        != QWEN_VOICE_DESIGN_CHARACTERIZED_MODEL_ID
        or voice_design[
            "attention"
        ]
        != "sdpa"
    ):
        return None

    return VoiceWorkloadRequirement(
        resource_id=resource_id,
        required_vram_bytes=(
            QWEN_VOICE_DESIGN_COLD_REQUIRED_VRAM_BYTES
        ),
        safety_margin_bytes=(
            QWEN_VOICE_DESIGN_COLD_SAFETY_MARGIN_BYTES
        ),
    )


def _response_audio(
    response,
):
    try:
        content = response.content
    except AttributeError as exc:
        raise CreatorVoiceDesignUnavailable(
            "Qwen VoiceDesign returned an "
            "invalid response"
        ) from exc

    if not isinstance(
        content,
        (
            bytes,
            bytearray,
        ),
    ):
        raise CreatorVoiceDesignUnavailable(
            "Qwen VoiceDesign returned invalid "
            "audio data"
        )

    content = bytes(
        content
    )

    if (
        len(content) < 12
        or content[:4] != b"RIFF"
        or content[8:12] != b"WAVE"
    ):
        raise CreatorVoiceDesignUnavailable(
            "Qwen VoiceDesign did not return "
            "WAV audio"
        )

    return content


def _raise_for_response_error(
    response,
):
    try:
        response.raise_for_status()
    except requests.HTTPError as exc:
        detail = ""

        try:
            detail = (
                response.text
                .strip()
            )
        except (
            AttributeError,
            TypeError,
        ):
            pass

        message = (
            "Qwen VoiceDesign request failed: "
            f"{exc}"
        )

        if detail:
            message += (
                f" Response: {detail[:1000]}"
            )

        raise CreatorVoiceDesignUnavailable(
            message
        ) from exc


class QwenCreatorVoiceDesignGenerator:
    """
    Creator-time adapter for the external Qwen VoiceDesign service.

    The provider-neutral request contains only user Voice Setup intent. This
    adapter owns Qwen transport/model configuration and resolves the currently
    active creator draft through an injected callable.

    Generated WAV audio is immediately stored as a draft-owned temporary
    CreatorVoiceCandidate. Generation does not accept that candidate as
    canonical, provision runtime delivery, or mutate creator resolution.
    """

    provider_id = "qwen"

    def __init__(
        self,
        *,
        config,
        candidate_store,
        draft_id_provider,
        post=None,
    ):
        if not isinstance(
            candidate_store,
            CreatorVoiceCandidateStore,
        ):
            raise TypeError(
                "candidate_store must be a "
                "CreatorVoiceCandidateStore"
            )

        if not callable(
            draft_id_provider
        ):
            raise TypeError(
                "draft_id_provider must be callable"
            )

        if (
            post is not None
            and not callable(
                post
            )
        ):
            raise TypeError(
                "post must be callable"
            )

        self._config = (
            _voice_design_config(
                config
            )
        )

        self._candidate_store = (
            candidate_store
        )

        self._draft_id_provider = (
            draft_id_provider
        )

        self._post = (
            requests.post
            if post is None
            else post
        )

    @property
    def voice_design_config(
        self,
    ):
        return deepcopy(
            self._config
        )

    @property
    def candidate_store(
        self,
    ):
        return self._candidate_store

    @property
    def variants_per_generation(
        self,
    ):
        """Variants produced per generate request (config knob)."""

        return int(
            self._config[
                "variants_per_generation"
            ]
        )

    def _active_draft_id(
        self,
    ):
        try:
            draft_id = (
                self._draft_id_provider()
            )
        except Exception as exc:
            raise CreatorVoiceDesignUnavailable(
                "Active creator draft could "
                "not be resolved"
            ) from exc

        if (
            not isinstance(
                draft_id,
                str,
            )
            or not draft_id.strip()
        ):
            raise CreatorVoiceDesignUnavailable(
                "Voice Design requires an "
                "active creator draft"
            )

        return draft_id.strip()

    def generate_candidates(
        self,
        request: CreatorVoiceDesignRequest,
        *,
        progress_callback=None,
    ) -> CreatorVoiceDesignResult:
        """
        Generate the configured number of designed variants for one request.

        Each variant is one independent service POST; the service samples
        naturally, so variants differ without an explicit seed. A variant
        that fails is skipped and counted; generation succeeds if at least
        one variant is stored, so a hiccup on a late variant does not
        discard already-good candidates. If every variant fails, the first
        failure is raised unchanged so callers see the original error.

        progress_callback, when provided, is called as
        ``progress_callback(variant_number, variant_total)`` before each
        variant attempt (1-based). Callback errors are isolated and never
        abort generation.
        """
        if not isinstance(
            request,
            CreatorVoiceDesignRequest,
        ):
            raise TypeError(
                "request must be a "
                "CreatorVoiceDesignRequest"
            )

        if (
            progress_callback is not None
            and not callable(progress_callback)
        ):
            raise TypeError(
                "progress_callback must be callable"
            )

        draft_id = (
            self._active_draft_id()
        )

        config = (
            self._config
        )

        payload = {
            "text": (
                request.preview_text
            ),
            "instruct": (
                request.description
            ),
            "language": (
                request.language
            ),
            "voice_design": {
                "model": (
                    config[
                        "model"
                    ]
                ),
                "attention": (
                    config[
                        "attention"
                    ]
                ),
                "generation": (
                    deepcopy(
                        config[
                            "generation"
                        ]
                    )
                ),
            },
        }

        variants = int(
            config[
                "variants_per_generation"
            ]
        )

        listings = []
        failed_variants = 0
        first_error = None

        for index in range(variants):
            if progress_callback is not None:
                try:
                    progress_callback(
                        index + 1,
                        variants,
                    )
                except Exception:
                    pass

            # Numbering restarts per batch, so the stored description
            # (shown on hover) is what distinguishes batches (#15).
            if variants == 1:
                label = "Voice preview"
            else:
                label = (
                    f"Voice preview {index + 1} of {variants}"
                )

            try:
                response = self._post(
                    config[
                        "endpoint_url"
                    ],
                    json=payload,
                    timeout=(
                        config[
                            "timeout_seconds"
                        ]
                    ),
                )

                _raise_for_response_error(
                    response
                )

                audio = _response_audio(
                    response
                )

                stored = (
                    self
                    ._candidate_store
                    .save_wav(
                        draft_id,
                        provider_id=(
                            self.provider_id
                        ),
                        kind=(
                            CreatorVoiceCandidateKind
                            .DESIGNED
                        ),
                        label=label,
                        content=audio,
                        reference_text=(
                            request.preview_text
                        ),
                        language=(
                            request.language
                        ),
                        media_type=(
                            "audio/wav"
                        ),
                        description=(
                            request.description
                        ),
                    )
                )

            except CreatorVoiceDesignUnavailable as exc:
                failed_variants += 1
                if first_error is None:
                    first_error = exc
                continue
            except requests.RequestException as exc:
                failed_variants += 1
                if first_error is None:
                    first_error = (
                        CreatorVoiceDesignUnavailable(
                            "Qwen VoiceDesign service "
                            "could not be reached"
                        )
                    )
                    first_error.__cause__ = exc
                continue
            except (
                OSError,
                ValueError,
                CreatorVoiceCandidateStorageError,
            ) as exc:
                failed_variants += 1
                if first_error is None:
                    first_error = (
                        CreatorVoiceDesignUnavailable(
                            "Generated Voice Design "
                            "candidate could not be stored"
                        )
                    )
                    first_error.__cause__ = exc
                continue

            listings.append(
                stored.listing
            )

        if not listings:
            if first_error is not None:
                raise first_error

            raise CreatorVoiceDesignUnavailable(
                "Qwen VoiceDesign produced "
                "no candidates"
            )

        return CreatorVoiceDesignResult(
            candidates=tuple(listings),
            failed_variants=failed_variants,
        )
