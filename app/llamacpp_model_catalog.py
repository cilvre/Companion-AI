"""
llama.cpp (llama-server) model catalog.

Discovers the single model served by one llama-server endpoint using the
read-only HTTP surface:

    GET /health     liveness / model-loaded check
    GET /props      model_path, served n_ctx, modalities
    GET /v1/models  identity (alias-or-path) + GGUF metadata

Built and response-shapes captured against llama.cpp b12110
(v0.9.0-dev) live on the Dell on 2026-11-06.

Single-model server mode only: one endpoint serves exactly one model.
Router mode (--models-dir) is deliberately not supported here; a router
response with more than one entry fails closed.

Discovery is read-only. This catalog never loads, unloads, or otherwise
mutates provider resources.
"""

from pathlib import Path
from urllib.parse import urlsplit

import requests

from app.model_catalog import (
    AvailableModel,
    ModelCatalogUnavailable,
)


DEFAULT_PROVIDER_ID = "llamacpp"

# llama-server's own --port default.
DEFAULT_LLAMA_SERVER_PORT = 9931

DEFAULT_TIMEOUT_SECONDS = 10.0


def _canonical_endpoint_url(
    value,
):
    if (
        not isinstance(
            value,
            str,
        )
        or not value.strip()
    ):
        raise ValueError(
            "llama.cpp endpoint URL is required"
        )

    value = value.strip()

    parsed = urlsplit(
        value
    )

    if parsed.scheme != "http":
        raise ValueError(
            "llama.cpp endpoint URL must use http"
        )

    if parsed.hostname is None:
        raise ValueError(
            "llama.cpp endpoint URL must contain a hostname"
        )

    try:
        port = parsed.port
    except ValueError as exc:
        raise ValueError(
            "llama.cpp endpoint URL must contain "
            "a valid port"
        ) from exc

    if port is None:
        port = DEFAULT_LLAMA_SERVER_PORT

    hostname = parsed.hostname

    if ":" in hostname:
        hostname = f"[{hostname}]"

    return f"http://{hostname}:{port}"


def _default_http_get(
    url,
    timeout,
):
    response = requests.get(
        url,
        timeout=timeout,
    )

    response.raise_for_status()

    return response.json()


def _params_string(
    value,
):
    """
    Render llama.cpp's raw n_params count as a compact display string.

    4205751296 -> "4.2B". Returns None when absent or implausible so the
    field stays honest instead of guessing.
    """

    if (
        isinstance(
            value,
            bool,
        )
        or not isinstance(
            value,
            int,
        )
        or value <= 0
    ):
        return None

    if value >= 1_000_000_000:
        text = f"{value / 1_000_000_000:.1f}"
        text = text.rstrip("0").rstrip(".")
        return f"{text}B"

    if value >= 1_000_000:
        return f"{value // 1_000_000}M"

    return None


def _positive_int_or_none(
    value,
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
        or value <= 0
    ):
        return None

    return value


def _display_name_for_model_id(
    model_id,
    model_path,
):
    """
    Alias when set, else the GGUF file stem.

    llama-server reports --alias as /v1/models id when one was given;
    otherwise the id is the -m model path. The path form is kept as the
    model_key identity (decision: alias-or-path), but a bare file stem
    reads better as a display name.
    """

    if (
        isinstance(
            model_path,
            str,
        )
        and model_id == model_path.strip()
    ):
        stem = Path(
            model_path
        ).stem

        if stem:
            return stem

    return model_id


class LlamaCppModelCatalog:
    """
    Read-only llama.cpp model discovery for one llama-server endpoint.

    The endpoint is treated as serving exactly one model (single-model
    server mode). A healthy /health response is the load evidence: in
    single-model mode the server only reports ok once its model is
    loaded, so the discovered model is reported as loaded with a single
    instance.
    """

    def __init__(
        self,
        endpoint_url,
        *,
        http_get=None,
        timeout_seconds=(
            DEFAULT_TIMEOUT_SECONDS
        ),
    ):
        self.endpoint_url = (
            _canonical_endpoint_url(
                endpoint_url
            )
        )

        if http_get is None:
            http_get = _default_http_get

        if not callable(
            http_get
        ):
            raise TypeError(
                "http_get must be callable"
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
            or timeout_seconds <= 0
        ):
            raise ValueError(
                "timeout_seconds must be positive"
            )

        self._http_get = http_get
        self._timeout_seconds = (
            timeout_seconds
        )

    def _get_json(
        self,
        path,
    ):
        return self._http_get(
            f"{self.endpoint_url}{path}",
            self._timeout_seconds,
        )

    def list_models(
        self,
    ):
        try:
            health = self._get_json(
                "/health"
            )

            props = self._get_json(
                "/props"
            )

            models = self._get_json(
                "/v1/models"
            )

        except ModelCatalogUnavailable:
            raise

        except Exception as exc:
            raise ModelCatalogUnavailable(
                "llama.cpp model discovery failed"
            ) from exc

        if (
            not isinstance(
                health,
                dict,
            )
            or health.get(
                "status"
            )
            != "ok"
        ):
            raise ModelCatalogUnavailable(
                "llama.cpp server is not ready"
            )

        return (
            self._available_model(
                props=props,
                models=models,
            ),
        )

    def _available_model(
        self,
        *,
        props,
        models,
    ):
        if not isinstance(
            props,
            dict,
        ):
            raise ModelCatalogUnavailable(
                "llama.cpp /props response is invalid"
            )

        model_path = props.get(
            "model_path"
        )

        if not isinstance(
            model_path,
            str,
        ):
            model_path = None

        modalities = props.get(
            "modalities"
        )

        vision = bool(
            isinstance(
                modalities,
                dict,
            )
            and modalities.get(
                "vision"
            )
        )

        generation_settings = (
            props.get(
                "default_generation_settings"
            )
        )

        served_n_ctx = None

        if isinstance(
            generation_settings,
            dict,
        ):
            served_n_ctx = _positive_int_or_none(
                generation_settings.get(
                    "n_ctx"
                )
            )

        data = (
            models.get(
                "data"
            )
            if isinstance(
                models,
                dict,
            )
            else None
        )

        if (
            not isinstance(
                data,
                list,
            )
            or len(data) != 1
        ):
            raise ModelCatalogUnavailable(
                "llama.cpp /v1/models must report "
                "exactly one model"
            )

        entry = data[
            0
        ]

        if not isinstance(
            entry,
            dict,
        ):
            raise ModelCatalogUnavailable(
                "llama.cpp /v1/models entry is invalid"
            )

        model_id = entry.get(
            "id"
        )

        if (
            not isinstance(
                model_id,
                str,
            )
            or not model_id.strip()
        ):
            raise ModelCatalogUnavailable(
                "llama.cpp model identity is missing"
            )

        model_id = model_id.strip()

        meta = entry.get(
            "meta"
        )

        if (
            not isinstance(
                meta,
                dict,
            )
            or not meta
        ):
            raise ModelCatalogUnavailable(
                "llama.cpp model metadata is missing"
            )

        max_context_length = (
            served_n_ctx
            or _positive_int_or_none(
                meta.get(
                    "n_ctx"
                )
            )
        )

        load_config = {}

        if model_path:
            load_config[
                "model_path"
            ] = model_path

        if max_context_length is not None:
            load_config[
                "n_ctx"
            ] = max_context_length

        build_info = props.get(
            "build_info"
        )

        if isinstance(
            build_info,
            str,
        ) and build_info.strip():
            load_config[
                "build_info"
            ] = build_info.strip()

        return (AvailableModel(
            provider_id=(
                DEFAULT_PROVIDER_ID
            ),
            endpoint_url=(
                self.endpoint_url
            ),
            model_key=model_id,
            display_name=(
                _display_name_for_model_id(
                    model_id,
                    model_path,
                )
            ),
            size_bytes=_positive_int_or_none(
                meta.get(
                    "size"
                )
            ),
            params_string=_params_string(
                meta.get(
                    "n_params"
                )
            ),
            max_context_length=(
                max_context_length
            ),
            format="gguf",
            vision=vision,
            trained_for_tool_use=False,
            loaded=True,
            loaded_instance_count=1,
            loaded_instance_identifier=None,
            loaded_load_config=(
                load_config or None
            ),
        ))
