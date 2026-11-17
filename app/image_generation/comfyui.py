"""ComfyUI image provider implementing the image generation contract.

This is the first provider implementation: text-to-image only,
against a user-declared ComfyUI endpoint (ComfyUI 0.42.x HTTP API).
The workflow template mirrors the operator's validated test workflow
(checkpoint + dual CLIPTextEncode + EmptyLatentImage + KSampler +
VAEDecode + SaveImage) with parameters held in ComfyUIConfig rather
than code.

Lifecycle rules:

* The provider never starts, stops, or loads anything. The endpoint is
  user-declared configuration; an unreachable endpoint is a reported
  failure state, never something to repair by touching processes.
* Generation is asynchronous: submit returns a queued job keyed by
  ComfyUI's prompt id; poll maps ComfyUI history state onto the
  contract's job states; fetch_image downloads completed bytes.
* Reference images are accepted only in identity mode
  (workflow_mode=identity-sdxl-v1): capabilities declare
  supports_reference_images from config, so validate_request still
  rejects refs for text2image endpoints locally before any network
  call. Identity mode resolves artifact ids via an injected
  reference_resolver, uploads them through /upload/image, and
  substitutes them into the operator-provided workflow template.
"""

from dataclasses import dataclass
from datetime import datetime, timezone
import copy
import json
import random
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlparse
from urllib.request import Request, urlopen
from uuid import uuid4

from app.image_generation.contract import (
    ImageContractError,
    ImageJob,
    ImageRequest,
    ImageSize,
    ProviderCapabilities,
    validate_request,
)
from app.image_generation.uploads import upload_reference_images


PROVIDER_ID = "comfyui"
WORKFLOW_VERSION = "text2image-v1"
IDENTITY_WORKFLOW_VERSION = "identity-sdxl-v1"
QWEN_WORKFLOW_VERSION = "qwen-image-v1"

WORKFLOW_MODES = (WORKFLOW_VERSION, IDENTITY_WORKFLOW_VERSION, QWEN_WORKFLOW_VERSION)

# The operator's validated aesthetic baseline for companion imagery
# (skin-quality and anatomy guards). App-wide default now; a request
# may override it via ImageRequest.negative_prompt, and a future
# per-companion configuration surface will populate that field.
DEFAULT_NEGATIVE_PROMPT = (
    "(blemishes, acne, moles, freckles, wrinkles, skin imperfections,"
    " rough skin, spots:1.2), extra fingers, missing fingers,"
    " deformed hands, mutated hands, bad anatomy, cut-off fingers,"
    " multiple hands, cartoon, illustration, drawing, painting,"
    " 3d render, blurry, low resolution"
)

DEFAULT_SIZES = (
    ImageSize(768, 1344),
    ImageSize(1024, 1024),
    ImageSize(1024, 768),
)

MAX_SEED = 2**63 - 1


class ComfyUIConfig:
    """Declared configuration for one ComfyUI endpoint.

    endpoint is user-declared configuration. Nothing here infers
    topology from hostnames, reachability, or running processes.
    """

    def __init__(
        self,
        endpoint,
        *,
        checkpoint="juggernautXL_ragnarok.safetensors",
        default_negative_prompt=DEFAULT_NEGATIVE_PROMPT,
        steps=35,
        cfg=6.0,
        sampler_name="dpmpp_2m",
        scheduler="karras",
        output_prefix="companion",
        request_timeout=15.0,
        supported_sizes=DEFAULT_SIZES,
        workflow_mode=WORKFLOW_VERSION,
        supports_reference_images=False,
        max_reference_images=0,
        identity_workflow=None,
        instantid_weight=0.8,
        instantid_control_weight=0.5,
        ipadapter_faceid_weight=0.8,
        facedetailer_denoise=0.35,
        unet=None,
        clip=None,
        vae=None,
        lora_name=None,
        lora_strength=0.9,
        qwen_shift=3.1,
    ):
        if not isinstance(endpoint, str) or not endpoint.strip():
            raise ImageContractError(
                "ComfyUI endpoint must be user-declared and non-empty"
            )

        parsed = urlparse(endpoint.strip())
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ImageContractError(
                "ComfyUI endpoint must be an http(s) URL"
            )

        if not isinstance(checkpoint, str) or not checkpoint.strip():
            raise ImageContractError("checkpoint is required")

        if (
            not isinstance(default_negative_prompt, str)
            or not default_negative_prompt.strip()
        ):
            raise ImageContractError(
                "default_negative_prompt must be a non-empty string"
            )

        if (
            isinstance(steps, bool)
            or not isinstance(steps, int)
            or steps < 1
        ):
            raise ImageContractError("steps must be a positive integer")

        if (
            isinstance(cfg, bool)
            or not isinstance(cfg, (int, float))
            or cfg <= 0
        ):
            raise ImageContractError("cfg must be a positive number")

        if not isinstance(supported_sizes, tuple) or not supported_sizes:
            raise ImageContractError(
                "supported_sizes must be a non-empty tuple of ImageSize"
            )

        for size in supported_sizes:
            if not isinstance(size, ImageSize):
                raise ImageContractError(
                    "supported_sizes entries must be ImageSize"
                )

        if workflow_mode not in WORKFLOW_MODES:
            raise ImageContractError(
                f"workflow_mode must be one of {WORKFLOW_MODES}"
            )

        if not isinstance(supports_reference_images, bool):
            raise ImageContractError(
                "supports_reference_images must be a boolean"
            )

        if (
            isinstance(max_reference_images, bool)
            or not isinstance(max_reference_images, int)
            or max_reference_images < 0
        ):
            raise ImageContractError(
                "max_reference_images must be a non-negative integer"
            )

        if supports_reference_images and max_reference_images < 1:
            raise ImageContractError(
                "supports_reference_images requires "
                "max_reference_images >= 1"
            )

        if identity_workflow is not None:
            if not isinstance(identity_workflow, dict) or not identity_workflow:
                raise ImageContractError(
                    "identity_workflow must be a non-empty dict or None"
                )

        if (
            workflow_mode == IDENTITY_WORKFLOW_VERSION
            and identity_workflow is None
        ):
            raise ImageContractError(
                "identity-sdxl-v1 workflow_mode requires an "
                "identity_workflow template"
            )

        if workflow_mode == QWEN_WORKFLOW_VERSION:
            for name in ("unet", "clip", "vae"):
                value = locals()[name]
                if not isinstance(value, str) or not value.strip():
                    raise ImageContractError(
                        f"{name} is required for qwen-image-v1 mode"
                    )
            if lora_name is not None and (
                not isinstance(lora_name, str) or not lora_name.strip()
            ):
                raise ImageContractError(
                    "lora_name must be a non-empty string or None"
                )
            if (
                isinstance(lora_strength, bool)
                or not isinstance(lora_strength, (int, float))
                or not 0.0 <= float(lora_strength) <= 2.0
            ):
                raise ImageContractError(
                    "lora_strength must be a number between 0.0 and 2.0"
                )
            if (
                isinstance(qwen_shift, bool)
                or not isinstance(qwen_shift, (int, float))
                or qwen_shift <= 0
            ):
                raise ImageContractError(
                    "qwen_shift must be a positive number"
                )

        for name in (
            "instantid_weight",
            "instantid_control_weight",
            "ipadapter_faceid_weight",
            "facedetailer_denoise",
        ):
            value = locals()[name]
            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not 0.0 <= float(value) <= 2.0
            ):
                raise ImageContractError(
                    f"{name} must be a number between 0.0 and 2.0"
                )

        self.workflow_mode = workflow_mode
        self.supports_reference_images = supports_reference_images
        self.max_reference_images = max_reference_images
        self.identity_workflow = identity_workflow
        self.instantid_weight = float(instantid_weight)
        self.instantid_control_weight = float(instantid_control_weight)
        self.ipadapter_faceid_weight = float(ipadapter_faceid_weight)
        self.facedetailer_denoise = float(facedetailer_denoise)

        self.endpoint = endpoint.strip().rstrip("/")
        self.checkpoint = checkpoint.strip()
        self.default_negative_prompt = default_negative_prompt
        self.steps = steps
        self.cfg = float(cfg)
        self.sampler_name = sampler_name
        self.scheduler = scheduler
        self.output_prefix = output_prefix
        self.request_timeout = float(request_timeout)
        self.supported_sizes = supported_sizes
        self.unet = unet.strip() if isinstance(unet, str) else None
        self.clip = clip.strip() if isinstance(clip, str) else None
        self.vae = vae.strip() if isinstance(vae, str) else None
        self.lora_name = lora_name.strip() if isinstance(lora_name, str) else None
        self.lora_strength = float(lora_strength)
        self.qwen_shift = float(qwen_shift)


class UrllibTransport:
    """Minimal HTTP transport. Injectable for deterministic tests."""

    def __init__(self, timeout):
        self._timeout = timeout

    def post_json(self, url, payload):
        body = json.dumps(payload).encode("utf-8")
        request = Request(
            url,
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(request, timeout=self._timeout) as response:
            return (response.status, response.read())

    def get(self, url):
        with urlopen(url, timeout=self._timeout) as response:
            return (response.status, response.read())

    def post_multipart(self, url, fields, filename, filedata):
        """POST multipart/form-data with one file part named 'image'.

        Matches ComfyUI's /upload/image contract (overwrite/type
        fields plus the image file).
        """

        boundary = f"----companion-{uuid4().hex}"
        parts = []
        for key, value in fields.items():
            parts.append(
                f"--{boundary}\r\n"
                f'Content-Disposition: form-data; name="{key}"\r\n\r\n'
                f"{value}\r\n"
            )
        parts.append(
            f"--{boundary}\r\n"
            'Content-Disposition: form-data; name="image"; '
            f'filename="{filename}"\r\n'
            "Content-Type: application/octet-stream\r\n\r\n"
        )
        body = b"".join(
            [part.encode("utf-8") for part in parts]
            + [
                bytes(filedata),
                f"\r\n--{boundary}--\r\n".encode("utf-8"),
            ]
        )
        request = Request(
            url,
            data=body,
            headers={
                "Content-Type": (
                    f"multipart/form-data; boundary={boundary}"
                )
            },
            method="POST",
        )
        with urlopen(request, timeout=self._timeout) as response:
            return (response.status, response.read())


def _http_error_body(exc):
    """Best-effort decoded JSON body from an HTTPError."""
    try:
        return json.loads(exc.read().decode("utf-8"))
    except Exception:
        return {}


def _classify_submit_failure(status, body):
    """Map a /prompt rejection onto the contract error taxonomy."""

    text = json.dumps(body).lower() if body else ""

    if "not found" in text or "does not exist" in text:
        # ComfyUI reports missing checkpoints/models this way.
        return "model_not_loaded"

    if status == 400:
        return "invalid_request"

    return "generation_failed"


def _classify_history_failure(status_entry):
    """Map a failed ComfyUI history status onto the taxonomy."""

    try:
        messages = status_entry.get("messages") or []
        text = json.dumps(messages).lower()
    except TypeError:
        text = ""

    if "not found" in text or "does not exist" in text:
        return "model_not_loaded"

    return "generation_failed"


class ComfyUIProvider:
    """Image provider for one declared ComfyUI endpoint.

    workflow_mode selects the graph: text2image-v1 (default) or
    identity-sdxl-v1 (reference-image conditioned, operator-provided
    workflow template). In identity mode a reference_resolver
    callable maps artifact ids -> (filename, bytes) pairs; the
    provider uploads them via /upload/image before submitting.
    """

    provider_id = PROVIDER_ID

    def __init__(self, config, transport=None, reference_resolver=None):
        if not isinstance(config, ComfyUIConfig):
            raise ImageContractError(
                "config must be a ComfyUIConfig"
            )

        if reference_resolver is not None and not callable(
            reference_resolver
        ):
            raise ImageContractError(
                "reference_resolver must be callable or None"
            )

        self._config = config
        self._transport = transport or UrllibTransport(
            config.request_timeout
        )
        self._reference_resolver = reference_resolver
        self._client_id = str(uuid4())

        # Completed-job metadata keyed by job id.
        self._image_refs = {}
        self._seeds = {}

    # -- capabilities ---------------------------------------------------

    @property
    def capabilities(self):
        return ProviderCapabilities(
            provider_id=self.provider_id,
            endpoint=self._config.endpoint,
            supported_sizes=self._config.supported_sizes,
            supports_reference_images=(
                self._config.supports_reference_images
            ),
            max_reference_images=self._config.max_reference_images,
        )

    @property
    def workflow_version(self):
        return self._config.workflow_mode

    @property
    def model_name(self):
        if self._config.workflow_mode == QWEN_WORKFLOW_VERSION:
            return self._config.unet
        return self._config.checkpoint

    def seed_used(self, job_id):
        """The seed actually used for a submitted job (for provenance)."""
        return self._seeds.get(job_id)

    # -- workflow template ----------------------------------------------

    def build_workflow(self, request, seed):
        """API-format workflow for one text-to-image request.

        Mirrors the operator's validated test workflow, minus the
        identity nodes (reserved for the identity increment) and with
        SaveImage replacing the UI-only PreviewImage.
        """

        negative = (
            request.negative_prompt
            if request.negative_prompt is not None
            else self._config.default_negative_prompt
        )

        return {
            "1": {
                "class_type": "CheckpointLoaderSimple",
                "inputs": {"ckpt_name": self._config.checkpoint},
            },
            "2": {
                "class_type": "CLIPTextEncode",
                "inputs": {
                    "text": request.prompt,
                    "clip": ["1", 1],
                },
            },
            "3": {
                "class_type": "CLIPTextEncode",
                "inputs": {
                    "text": negative,
                    "clip": ["1", 1],
                },
            },
            "4": {
                "class_type": "EmptyLatentImage",
                "inputs": {
                    "width": request.size.width,
                    "height": request.size.height,
                    "batch_size": 1,
                },
            },
            "5": {
                "class_type": "KSampler",
                "inputs": {
                    "seed": seed,
                    "steps": self._config.steps,
                    "cfg": self._config.cfg,
                    "sampler_name": self._config.sampler_name,
                    "scheduler": self._config.scheduler,
                    "denoise": 1.0,
                    "model": ["1", 0],
                    "positive": ["2", 0],
                    "negative": ["3", 0],
                    "latent_image": ["4", 0],
                },
            },
            "6": {
                "class_type": "VAEDecode",
                "inputs": {"samples": ["5", 0], "vae": ["1", 2]},
            },
            "7": {
                "class_type": "SaveImage",
                "inputs": {
                    "images": ["6", 0],
                    "filename_prefix": (
                        f"{self._config.output_prefix}/"
                        f"{request.companion_id}"
                    ),
                },
            },
        }

    def build_qwen_workflow(self, request, seed):
        """API-format workflow for the qwen-image-v1 graph.

        Mirrors the operator's validated Qwen-Image eval graph:
        quantized UNET with AuraFlow sampling and CFG norm, the
        Qwen 2.5-VL text encoder loaded via CLIPLoader, an optional
        character LoRA at fixed strength, and the euler/simple
        low-CFG sampler settings the LoRA was trained and
        eye-tested against.
        """

        negative = (
            request.negative_prompt
            if request.negative_prompt is not None
            else self._config.default_negative_prompt
        )

        graph = {
            "1": {
                "class_type": "UNETLoader",
                "inputs": {
                    "unet_name": self._config.unet,
                    "weight_dtype": "default",
                },
            },
            "67": {
                "class_type": "ModelSamplingAuraFlow",
                "inputs": {
                    "model": ["1", 0],
                    "shift": self._config.qwen_shift,
                },
            },
            "64": {
                "class_type": "CFGNorm",
                "inputs": {"model": ["67", 0], "strength": 1.0},
            },
            "10": {
                "class_type": "VAELoader",
                "inputs": {"vae_name": self._config.vae},
            },
            "61": {
                "class_type": "CLIPLoader",
                "inputs": {
                    "clip_name": self._config.clip,
                    "type": "qwen_image",
                },
            },
            "60": {
                "class_type": "EmptyLatentImage",
                "inputs": {
                    "width": request.size.width,
                    "height": request.size.height,
                    "batch_size": 1,
                },
            },
        }

        model_src = ["64", 0]
        clip_src = ["61", 0]

        if self._config.lora_name is not None:
            graph["90"] = {
                "class_type": "LoraLoader",
                "inputs": {
                    "model": ["64", 0],
                    "clip": ["61", 0],
                    "lora_name": self._config.lora_name,
                    "strength_model": self._config.lora_strength,
                    "strength_clip": self._config.lora_strength,
                },
            }
            model_src = ["90", 0]
            clip_src = ["90", 1]

        graph["62"] = {
            "class_type": "CLIPTextEncode",
            "inputs": {"clip": clip_src, "text": request.prompt},
        }
        graph["63"] = {
            "class_type": "CLIPTextEncode",
            "inputs": {"clip": clip_src, "text": negative},
        }
        graph["65"] = {
            "class_type": "KSampler",
            "inputs": {
                "model": model_src,
                "positive": ["62", 0],
                "negative": ["63", 0],
                "latent_image": ["60", 0],
                "seed": seed,
                "steps": self._config.steps,
                "cfg": self._config.cfg,
                "sampler_name": self._config.sampler_name,
                "scheduler": self._config.scheduler,
                "denoise": 1.0,
            },
        }
        graph["8"] = {
            "class_type": "VAEDecode",
            "inputs": {"samples": ["65", 0], "vae": ["10", 0]},
        }
        graph["9"] = {
            "class_type": "SaveImage",
            "inputs": {
                "images": ["8", 0],
                "filename_prefix": (
                    f"{self._config.output_prefix}/"
                    f"{request.companion_id}"
                ),
            },
        }

        return graph

    # -- job lifecycle ----------------------------------------------------

    def build_identity_workflow(self, request, seed, reference_names):
        """API-format workflow for one identity request.

        The graph itself is operator-provided configuration
        (config.identity_workflow, API-format dict exported from
        ComfyUI) because the InstantID/IPAdapter/FaceDetailer node
        set is the operator's validated chain, not ours to guess.
        The builder deep-copies the template and substitutes
        placeholder tokens:

            __PROMPT__ __NEGATIVE_PROMPT__ __SEED__ __WIDTH__
            __HEIGHT__ __INSTANTID_WEIGHT__
            __INSTANTID_CONTROL_WEIGHT__
            __IPADAPTER_FACEID_WEIGHT__ __FACEDETAILER_DENOISE__
            __REFERENCE_0__ ... __REFERENCE_N__

        A token equal to a placeholder is replaced with the typed
        value (int/float preserved); tokens embedded in longer
        strings are replaced textually. Unresolved reference tokens
        or out-of-range reference indices fail closed.
        """

        template = self._config.identity_workflow

        if not isinstance(template, dict) or not template:
            raise ImageContractError(
                "identity mode requires an identity_workflow template"
            )

        negative = (
            request.negative_prompt
            if request.negative_prompt is not None
            else self._config.default_negative_prompt
        )

        mapping = {
            "__PROMPT__": request.prompt,
            "__NEGATIVE_PROMPT__": negative,
            "__SEED__": seed,
            "__WIDTH__": request.size.width,
            "__HEIGHT__": request.size.height,
            "__INSTANTID_WEIGHT__": self._config.instantid_weight,
            "__INSTANTID_CONTROL_WEIGHT__": (
                self._config.instantid_control_weight
            ),
            "__IPADAPTER_FACEID_WEIGHT__": (
                self._config.ipadapter_faceid_weight
            ),
            "__FACEDETAILER_DENOISE__": (
                self._config.facedetailer_denoise
            ),
        }

        for index, name in enumerate(reference_names):
            mapping[f"__REFERENCE_{index}__"] = name

        workflow = self._substitute(copy.deepcopy(template), mapping)

        leftover = self._find_placeholder(workflow)
        if leftover:
            raise ImageContractError(
                f"identity workflow template has unresolved "
                f"placeholder: {leftover}"
            )

        return workflow

    @staticmethod
    def _substitute(node, mapping):
        if isinstance(node, dict):
            return {
                key: ComfyUIProvider._substitute(value, mapping)
                for key, value in node.items()
            }

        if isinstance(node, list):
            return [
                ComfyUIProvider._substitute(item, mapping)
                for item in node
            ]

        if isinstance(node, str):
            if node in mapping:
                return mapping[node]
            for token, value in mapping.items():
                if token in node and isinstance(value, str):
                    node = node.replace(token, value)
            return node

        return node

    @staticmethod
    def _find_placeholder(node):
        if isinstance(node, dict):
            for value in node.values():
                found = ComfyUIProvider._find_placeholder(value)
                if found:
                    return found
            return ""

        if isinstance(node, list):
            for item in node:
                found = ComfyUIProvider._find_placeholder(item)
                if found:
                    return found
            return ""

        if isinstance(node, str) and node.startswith("__") and node.endswith("__"):
            return node

        return ""

    def _workflow_for(self, request, seed):
        """Build the workflow for the configured mode.

        Identity mode resolves request.reference_images through the
        injected resolver and uploads them before substitution.
        Raises ImageContractError on resolver gaps or upload
        rejection: a local, truthful rejection before any queueing.
        """

        if self._config.workflow_mode == QWEN_WORKFLOW_VERSION:
            return self.build_qwen_workflow(request, seed)

        if self._config.workflow_mode != IDENTITY_WORKFLOW_VERSION:
            return self.build_workflow(request, seed)

        if self._reference_resolver is None:
            raise ImageContractError(
                "identity mode requires a reference_resolver"
            )

        images = self._reference_resolver(request.reference_images)

        reference_names = upload_reference_images(
            self._transport,
            self._config.endpoint,
            images,
        )

        return self.build_identity_workflow(
            request, seed, reference_names
        )

    def submit(self, request):
        """Validate locally, then queue the workflow on the endpoint.

        Returns a queued ImageJob on success, or a failed ImageJob
        with a contract error code when the endpoint rejects or
        cannot be reached. Capability violations raise
        ImageContractError before any network call.
        """

        validate_request(request, self.capabilities)

        seed = (
            request.seed
            if request.seed is not None
            else random.randint(0, MAX_SEED)
        )

        workflow = self._workflow_for(request, seed)

        now = datetime.now(timezone.utc)

        try:
            status, body = self._transport.post_json(
                f"{self._config.endpoint}/prompt",
                {"prompt": workflow, "client_id": self._client_id},
            )
        except HTTPError as exc:
            # The service responded with an error status: classify
            # the rejection rather than reporting unreachability.
            return ImageJob(
                job_id=f"rejected-{uuid4()}",
                request=request,
                provider_id=self.provider_id,
                state="failed",
                error_code=_classify_submit_failure(
                    exc.code,
                    _http_error_body(exc),
                ),
                created_at=now,
                updated_at=now,
            )
        except (URLError, OSError):
            # Connection refused, DNS failure, timeout: the endpoint
            # itself could not be reached. Never repaired implicitly.
            return ImageJob(
                job_id=f"unroutable-{uuid4()}",
                request=request,
                provider_id=self.provider_id,
                state="failed",
                error_code="provider_unreachable",
                created_at=now,
                updated_at=now,
            )

        try:
            payload = json.loads(body.decode("utf-8"))
        except (AttributeError, json.JSONDecodeError):
            payload = {}

        if status != 200:
            return ImageJob(
                job_id=f"rejected-{uuid4()}",
                request=request,
                provider_id=self.provider_id,
                state="failed",
                error_code=_classify_submit_failure(status, payload),
                created_at=now,
                updated_at=now,
            )

        prompt_id = payload.get("prompt_id")

        node_errors = payload.get("node_errors") or {}

        if not prompt_id:
            # A 200 response without a prompt id is a malformed
            # success: the contract cannot track work that has no
            # identity. Report it as an invalid request.
            return ImageJob(
                job_id=f"rejected-{uuid4()}",
                request=request,
                provider_id=self.provider_id,
                state="failed",
                error_code="invalid_request",
                created_at=now,
                updated_at=now,
            )

        if node_errors:
            return ImageJob(
                job_id=str(prompt_id),
                request=request,
                provider_id=self.provider_id,
                state="failed",
                error_code=_classify_submit_failure(400, node_errors),
                created_at=now,
                updated_at=now,
            )

        self._seeds[prompt_id] = seed

        return ImageJob(
            job_id=str(prompt_id),
            request=request,
            provider_id=self.provider_id,
            state="queued",
            created_at=now,
            updated_at=now,
        )

    def poll(self, job):
        """Map ComfyUI history state onto a contract job state.

        Returns a new ImageJob reflecting current state. A job whose
        id was not produced by this provider instance fails closed
        with provider_unreachable rather than guessing.
        """

        if not isinstance(job, ImageJob):
            raise ImageContractError("job must be an ImageJob")

        if job.state in ("completed", "failed"):
            return job

        now = datetime.now(timezone.utc)

        try:
            status, body = self._transport.get(
                f"{self._config.endpoint}/history/{job.job_id}"
            )
        except HTTPError:
            return ImageJob(
                job_id=job.job_id,
                request=job.request,
                provider_id=self.provider_id,
                state="failed",
                error_code="provider_unreachable",
                created_at=job.created_at,
                updated_at=now,
            )
        except (URLError, OSError):
            return ImageJob(
                job_id=job.job_id,
                request=job.request,
                provider_id=self.provider_id,
                state="failed",
                error_code="provider_unreachable",
                created_at=job.created_at,
                updated_at=now,
            )

        if status != 200:
            return ImageJob(
                job_id=job.job_id,
                request=job.request,
                provider_id=self.provider_id,
                state="failed",
                error_code="provider_unreachable",
                created_at=job.created_at,
                updated_at=now,
            )

        try:
            payload = json.loads(body.decode("utf-8"))
        except (AttributeError, json.JSONDecodeError):
            payload = {}

        entry = payload.get(job.job_id) if isinstance(payload, dict) else None

        if not entry:
            # History has no record yet: still queued or running.
            return ImageJob(
                job_id=job.job_id,
                request=job.request,
                provider_id=self.provider_id,
                state="running",
                created_at=job.created_at,
                updated_at=now,
            )

        status_entry = entry.get("status") or {}

        if status_entry.get("status_str") == "error":
            return ImageJob(
                job_id=job.job_id,
                request=job.request,
                provider_id=self.provider_id,
                state="failed",
                error_code=_classify_history_failure(status_entry),
                created_at=job.created_at,
                updated_at=now,
            )

        outputs = entry.get("outputs") or {}

        image_ref = None

        for node_output in outputs.values():
            images = (
                node_output.get("images")
                if isinstance(node_output, dict)
                else None
            )
            if images:
                image_ref = images[0]
                break

        if image_ref is None:
            # Completed history entry without an image output is not a
            # result this contract can deliver; report truthfully.
            return ImageJob(
                job_id=job.job_id,
                request=job.request,
                provider_id=self.provider_id,
                state="failed",
                error_code="generation_failed",
                created_at=job.created_at,
                updated_at=now,
            )

        self._image_refs[job.job_id] = {
            "filename": image_ref.get("filename", ""),
            "subfolder": image_ref.get("subfolder", ""),
            "type": image_ref.get("type", "output"),
        }

        return ImageJob(
            job_id=job.job_id,
            request=job.request,
            provider_id=self.provider_id,
            state="completed",
            artifact_id=job.job_id,
            created_at=job.created_at,
            updated_at=now,
        )

    def fetch_image(self, job):
        """Download completed image bytes for a completed job.

        Returns (bytes, image_ref). Raises ImageContractError when
        the job is not a completed job of this provider instance.
        """

        if not isinstance(job, ImageJob) or job.state != "completed":
            raise ImageContractError(
                "only a completed job can fetch image bytes"
            )

        image_ref = self._image_refs.get(job.job_id)

        if image_ref is None or not image_ref["filename"]:
            raise ImageContractError(
                "completed job has no stored image reference"
            )

        url = (
            f"{self._config.endpoint}/view"
            f"?filename={quote(image_ref['filename'])}"
            f"&subfolder={quote(image_ref['subfolder'])}"
            f"&type={quote(image_ref['type'])}"
        )

        try:
            status, body = self._transport.get(url)
        except (URLError, OSError) as exc:
            raise ImageContractError(
                f"could not fetch image bytes: {exc}"
            ) from exc

        if status != 200:
            raise ImageContractError(
                f"image fetch failed with status {status}"
            )

        return (body, image_ref)
