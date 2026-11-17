"""Provider-neutral companion image generation.

Increment 1 of the image milestone: the contract vocabulary and
durable artifact foundations. No provider logic and no network access
live here; provider implementations (ComfyUI first) consume these
types and guarantee the declared job semantics.
"""

from app.image_generation.artifacts import (
    ImageArtifact,
    ImageArtifactError,
    ImageArtifactStore,
    ImageProvenance,
)
from app.image_generation.comfyui import (
    DEFAULT_NEGATIVE_PROMPT,
    ComfyUIConfig,
    ComfyUIProvider,
    QWEN_WORKFLOW_VERSION,
)
from app.image_generation.contract import (
    IMAGE_ERROR_CODES,
    JOB_STATES,
    ImageContractError,
    ImageJob,
    ImageRequest,
    ImageSize,
    ProviderCapabilities,
    validate_request,
)
from app.image_generation.gallery import CompanionGallery

__all__ = [
    "CompanionGallery",
    "ComfyUIConfig",
    "ComfyUIProvider",
    "QWEN_WORKFLOW_VERSION",
    "DEFAULT_NEGATIVE_PROMPT",
    "IMAGE_ERROR_CODES",
    "JOB_STATES",
    "ImageArtifact",
    "ImageArtifactError",
    "ImageArtifactStore",
    "ImageContractError",
    "ImageJob",
    "ImageProvenance",
    "ImageRequest",
    "ImageSize",
    "ProviderCapabilities",
    "validate_request",
]
