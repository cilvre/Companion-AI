"""
llama.cpp (llama-server) read-only workload estimator.

llama.cpp exposes no dry-run estimation surface (unlike LM Studio's
`lms load --estimate-only`), so this estimator computes an advisory
full-offload VRAM estimate from endpoint metadata:

    accelerator_bytes = weights + kv_cache + fixed_overhead

    weights      = /v1/models meta.size (GGUF file size)
    kv_cache     = kv_slope_bytes_per_1k * served_n_ctx / 1024
    fixed_overhead = compute buffers + graph + CUDA context

Calibration (Dell RTX 2000 Ada, 8188 MiB, llama.cpp b12110,
2026-11-06, co-resident with the Qwen TTS runtime):

    Qwen3.5-4B Q4_K_M, -ngl 99:
        -c  8192 -> 3228 MiB measured (weights 2572 MiB)
        -c 16384 -> 3492 MiB measured
        KV slope: 264 MiB / 8192 tokens = 33 MiB per 1k tokens
        fixed overhead at 8k: 3228 - 2572 - 264 = 392 MiB

The slope is model-architecture dependent (KV heads, layers, head dim).
It is not derivable from the fields llama.cpp exposes, so the calibrated
default is used unless overridden. Estimates are advisory and assume
full GPU offload: llama-server does not report its --n-gpu-layers value
over HTTP, so partial-offload servers are over-estimated (safe for
fitment checks, which ask "does it fit on GPU?").

This adapter never loads, unloads, or mutates provider resources.
"""

from app.llamacpp_model_catalog import (
    LlamaCppModelCatalog,
    _default_http_get,
)
from app.model_workload_estimator import (
    ModelWorkloadEstimate,
    ModelWorkloadEstimationUnavailable,
)


LMACPP_PROVIDER_ID = "llamacpp"

# Measured on the Dell (see module docstring).
DEFAULT_KV_SLOPE_BYTES_PER_1K_TOKENS = 33 * 1024 * 1024

DEFAULT_FIXED_OVERHEAD_BYTES = 392 * 1024 * 1024

# Host-side reserve for mmap/buffers alongside a GPU-resident model.
DEFAULT_HOST_RESERVE_BYTES = 512 * 1024 * 1024


class LlamaCppModelWorkloadEstimator:
    """
    Advisory full-offload VRAM estimate for one llama-server endpoint.

    The served model must match the saved selection's model_key;
    a mismatch fails closed rather than estimating the wrong model.
    """

    def __init__(
        self,
        *,
        http_get=None,
        timeout_seconds=10.0,
        kv_slope_bytes_per_1k_tokens=(
            DEFAULT_KV_SLOPE_BYTES_PER_1K_TOKENS
        ),
        fixed_overhead_bytes=(
            DEFAULT_FIXED_OVERHEAD_BYTES
        ),
        host_reserve_bytes=(
            DEFAULT_HOST_RESERVE_BYTES
        ),
    ):
        if http_get is None:
            http_get = _default_http_get

        if not callable(
            http_get
        ):
            raise TypeError(
                "http_get must be callable"
            )

        for name, value in (
            (
                "kv_slope_bytes_per_1k_tokens",
                kv_slope_bytes_per_1k_tokens,
            ),
            (
                "fixed_overhead_bytes",
                fixed_overhead_bytes,
            ),
            (
                "host_reserve_bytes",
                host_reserve_bytes,
            ),
        ):
            if (
                isinstance(
                    value,
                    bool,
                )
                or not isinstance(
                    value,
                    int,
                )
                or value < 0
            ):
                raise ValueError(
                    f"{name} must be a non-negative integer"
                )

        self._http_get = http_get
        self._timeout_seconds = timeout_seconds
        self._kv_slope = (
            kv_slope_bytes_per_1k_tokens
        )
        self._fixed_overhead = (
            fixed_overhead_bytes
        )
        self._host_reserve = (
            host_reserve_bytes
        )

    def estimate(
        self,
        selection,
    ):
        if (
            getattr(
                selection,
                "provider_id",
                None,
            )
            != LMACPP_PROVIDER_ID
        ):
            raise ModelWorkloadEstimationUnavailable(
                "llama.cpp estimator requires a "
                "provider_id='llamacpp' selection"
            )

        endpoint_url = getattr(
            selection,
            "endpoint_url",
            None,
        )

        if (
            not isinstance(
                endpoint_url,
                str,
            )
            or not endpoint_url.strip()
        ):
            raise ModelWorkloadEstimationUnavailable(
                "llama.cpp estimator requires a "
                "selection endpoint_url"
            )

        model_key = getattr(
            selection,
            "model_key",
            None,
        )

        catalog = LlamaCppModelCatalog(
            endpoint_url,
            http_get=self._http_get,
            timeout_seconds=(
                self._timeout_seconds
            ),
        )

        try:
            discovered = tuple(
                catalog.list_models()
            )
        except Exception as exc:
            raise (
                ModelWorkloadEstimationUnavailable(
                    "llama.cpp workload estimation "
                    "failed: endpoint discovery error"
                )
            ) from exc

        matches = tuple(
            model
            for model in discovered
            if model.model_key == model_key
        )

        if len(matches) != 1:
            served_names = ", ".join(
                model.model_key
                for model in discovered
            )

            raise (
                ModelWorkloadEstimationUnavailable(
                    "llama.cpp endpoint serves "
                    f"'{served_names}', not the "
                    "selected model"
                )
            )

        served = matches[0]

        if (
            served.size_bytes is None
            or served.max_context_length
            is None
        ):
            raise (
                ModelWorkloadEstimationUnavailable(
                    "llama.cpp endpoint is missing "
                    "size or context metadata"
                )
            )

        kv_bytes = (
            served.max_context_length
            * self._kv_slope
            // 1024
        )

        accelerator_bytes = (
            served.size_bytes
            + kv_bytes
            + self._fixed_overhead
        )

        total_bytes = (
            accelerator_bytes
            + self._host_reserve
        )

        return ModelWorkloadEstimate(
            provider_id=(
                LMACPP_PROVIDER_ID
            ),
            endpoint_url=(
                catalog.endpoint_url
            ),
            model_key=served.model_key,
            provider_resource_id=(
                (
                    served.loaded_load_config
                    or {}
                ).get(
                    "model_path",
                    served.model_key,
                )
            ),
            estimated_accelerator_memory_bytes=(
                accelerator_bytes
            ),
            estimated_total_memory_bytes=(
                total_bytes
            ),
            source="endpoint-metadata+measured-slope",
            confidence="medium",
            notes=(
                "Full-offload estimate: weights "
                "(GGUF size) + KV cache (served n_ctx "
                "x measured slope) + fixed overhead.",
                "KV slope calibrated on Dell RTX 2000 "
                "Ada with Qwen3.5-4B Q4_K_M (33 MiB "
                "per 1k tokens); other architectures "
                "vary.",
                "llama-server does not report "
                "--n-gpu-layers over HTTP, so "
                "partial-offload servers are "
                "over-estimated.",
            ),
        )
