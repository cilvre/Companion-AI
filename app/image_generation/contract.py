"""Provider-neutral image generation contract.

This module defines the vocabulary the application uses to request
companion images and to track their production. It contains no
provider logic and performs no network access. Provider
implementations (ComfyUI first) translate an ImageRequest plus a
provider's declared ProviderCapabilities into a concrete generation
job and report ImageJob state transitions.

Design invariants:

* Topology is declared, never inferred. A provider's endpoint is
  user-declared configuration; nothing here inspects hostnames,
  reachability, or running processes to guess where generation
  happens.
* The contract carries, but never interprets, presentation_state and
  reference_images. Both fields exist from the first increment so
  identity-consistency and emotion-linked generation can be added
  without changing the contract.
* Generation is asynchronous. ImageJob models the full lifecycle so
  slow remote generation never blocks a conversation turn.
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum


class ImageContractError(ValueError):
    """An image request or job transition is invalid."""


JOB_STATES = (
    "queued",
    "running",
    "completed",
    "failed",
)

# Fixed error taxonomy so the UI can present truthful, actionable
# failure states and offer the correct retry affordance.
IMAGE_ERROR_CODES = (
    "provider_unreachable",
    "model_not_loaded",
    "queue_full",
    "generation_failed",
    "timeout",
    "invalid_request",
)

# Maximum number of reference images the contract will carry. The
# first provider accepts none; the field exists so the identity phase
# can populate it without a contract change.
MAX_REFERENCE_IMAGES = 8


@dataclass(frozen=True)
class ImageSize:
    """A concrete output size in pixels."""

    width: int
    height: int

    def __post_init__(self):
        for name, value in (
            ("width", self.width),
            ("height", self.height),
        ):
            if (
                isinstance(value, bool)
                or not isinstance(value, int)
                or value < 1
            ):
                raise ImageContractError(
                    f"{name} must be a positive integer"
                )

    def as_tuple(self):
        return (self.width, self.height)


@dataclass(frozen=True)
class ImageRequest:
    """One request to generate a companion image.

    companion_id: which companion the image belongs to. The resulting
        artifact lands in that companion's gallery automatically.
    prompt: the final text prompt sent to the provider.
    reference_images: durable artifact ids used for identity
        consistency. Empty in the first provider; reserved now.
    presentation_state: the per-turn emotional/delivery state shared
        with the speech path. Carried, never interpreted here.
    size: requested output size.
    seed: optional deterministic seed for reproducibility.
    negative_prompt: optional request-level negative prompt override.
        When None, the provider's configured default negative prompt
        applies. This is the backend field that a future per-companion
        configuration surface will populate; the app-wide default
        lives in provider configuration.
    """

    companion_id: str
    prompt: str
    size: ImageSize
    reference_images: tuple = ()
    presentation_state: str | None = None
    seed: int | None = None
    negative_prompt: str | None = None

    def __post_init__(self):
        if not isinstance(self.companion_id, str) or not (
            self.companion_id.strip()
        ):
            raise ImageContractError("companion_id is required")

        if not isinstance(self.prompt, str) or not self.prompt.strip():
            raise ImageContractError("prompt is required")

        if not isinstance(self.size, ImageSize):
            raise ImageContractError("size must be an ImageSize")

        if not isinstance(self.reference_images, tuple):
            raise ImageContractError(
                "reference_images must be a tuple of artifact ids"
            )

        if len(self.reference_images) > MAX_REFERENCE_IMAGES:
            raise ImageContractError(
                "reference_images may not exceed "
                f"{MAX_REFERENCE_IMAGES} entries"
            )

        for reference in self.reference_images:
            if not isinstance(reference, str) or not reference.strip():
                raise ImageContractError(
                    "reference_images entries must be non-empty strings"
                )

        if (
            self.presentation_state is not None
            and not isinstance(self.presentation_state, str)
        ):
            raise ImageContractError(
                "presentation_state must be a string or None"
            )

        if self.seed is not None and (
            isinstance(self.seed, bool)
            or not isinstance(self.seed, int)
            or self.seed < 0
        ):
            raise ImageContractError(
                "seed must be a non-negative integer or None"
            )

        if (
            self.negative_prompt is not None
            and (
                not isinstance(self.negative_prompt, str)
                or not self.negative_prompt.strip()
            )
        ):
            raise ImageContractError(
                "negative_prompt must be a non-empty string or None"
            )


@dataclass(frozen=True)
class ProviderCapabilities:
    """What an image provider declares it can do.

    The application checks capabilities before submitting a request
    and fails locally with a clear reason when a request exceeds
    them, rather than letting a provider silently reject or ignore
    unsupported parameters.
    """

    provider_id: str
    endpoint: str
    supported_sizes: tuple
    supports_reference_images: bool = False
    max_reference_images: int = 0
    style_presets: tuple = ()

    def __post_init__(self):
        if not isinstance(self.provider_id, str) or not (
            self.provider_id.strip()
        ):
            raise ImageContractError("provider_id is required")

        if not isinstance(self.endpoint, str) or not self.endpoint.strip():
            raise ImageContractError(
                "endpoint is required and must be user-declared"
            )

        if not isinstance(self.supported_sizes, tuple) or not (
            self.supported_sizes
        ):
            raise ImageContractError(
                "supported_sizes must be a non-empty tuple of ImageSize"
            )

        for size in self.supported_sizes:
            if not isinstance(size, ImageSize):
                raise ImageContractError(
                    "supported_sizes entries must be ImageSize"
                )

        if not isinstance(self.supports_reference_images, bool):
            raise ImageContractError(
                "supports_reference_images must be a boolean"
            )

        if (
            isinstance(self.max_reference_images, bool)
            or not isinstance(self.max_reference_images, int)
            or self.max_reference_images < 0
        ):
            raise ImageContractError(
                "max_reference_images must be a non-negative integer"
            )

        if self.supports_reference_images and (
            self.max_reference_images < 1
        ):
            raise ImageContractError(
                "supports_reference_images requires "
                "max_reference_images >= 1"
            )

        if not isinstance(self.style_presets, tuple):
            raise ImageContractError(
                "style_presets must be a tuple of strings"
            )

        for preset in self.style_presets:
            if not isinstance(preset, str) or not preset.strip():
                raise ImageContractError(
                    "style_presets entries must be non-empty strings"
                )


@dataclass(frozen=True)
class ImageJob:
    """Lifecycle record for one generation attempt.

    state is one of JOB_STATES. error_code is populated only for a
    failed job and is one of IMAGE_ERROR_CODES. artifact_id is
    populated only for a completed job and refers to the durable
    ImageArtifact produced.
    """

    job_id: str
    request: ImageRequest
    provider_id: str
    state: str
    error_code: str | None = None
    artifact_id: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None

    def __post_init__(self):
        if not isinstance(self.job_id, str) or not self.job_id.strip():
            raise ImageContractError("job_id is required")

        if not isinstance(self.request, ImageRequest):
            raise ImageContractError("request must be an ImageRequest")

        if not isinstance(self.provider_id, str) or not (
            self.provider_id.strip()
        ):
            raise ImageContractError("provider_id is required")

        if self.state not in JOB_STATES:
            raise ImageContractError(
                f"state must be one of {JOB_STATES}"
            )

        if self.state == "failed":
            if self.error_code not in IMAGE_ERROR_CODES:
                raise ImageContractError(
                    "a failed job requires a valid error_code"
                )
            if self.artifact_id is not None:
                raise ImageContractError(
                    "a failed job cannot carry an artifact_id"
                )
        else:
            if self.error_code is not None:
                raise ImageContractError(
                    "only a failed job may carry an error_code"
                )

        if self.state == "completed" and not (
            self.artifact_id and self.artifact_id.strip()
        ):
            raise ImageContractError(
                "a completed job requires an artifact_id"
            )

        if self.state != "completed" and self.artifact_id is not None:
            raise ImageContractError(
                "only a completed job may carry an artifact_id"
            )


def validate_request(request, capabilities):
    """Check a request against a provider's declared capabilities.

    Returns the request unchanged when it is compatible. Raises
    ImageContractError with a specific reason when it is not, so the
    application can surface a truthful local failure instead of
    submitting work the provider cannot honor.
    """

    if not isinstance(request, ImageRequest):
        raise ImageContractError("request must be an ImageRequest")

    if not isinstance(capabilities, ProviderCapabilities):
        raise ImageContractError(
            "capabilities must be a ProviderCapabilities"
        )

    if request.size not in capabilities.supported_sizes:
        raise ImageContractError(
            "requested size is not supported by the provider"
        )

    if request.reference_images:
        if not capabilities.supports_reference_images:
            raise ImageContractError(
                "provider does not support reference images"
            )
        if len(request.reference_images) > (
            capabilities.max_reference_images
        ):
            raise ImageContractError(
                "too many reference images for this provider"
            )

    return request
