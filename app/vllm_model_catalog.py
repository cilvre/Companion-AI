"""
vLLM model catalog.

Discovers the models served by one vLLM OpenAI-compatible endpoint using
the read-only HTTP surface:

    GET /v1/models   served model ids (data[].id == served model path)

Unlike the llama.cpp catalog, a vLLM endpoint may serve several models
(--load-format / router style deployments); every listed entry is
reported. Discovery is read-only: this catalog never loads, unloads, or
otherwise mutates provider state.

Response shapes captured against vLLM 0.35.0 live on the 3090box on
2026-12-09 (data[0].id == the served model path).
"""

from pathlib import Path
from urllib.parse import urlsplit

import requests

from app.model_catalog import (
    AvailableModel,
    ModelCatalogUnavailable,
)


DEFAULT_PROVIDER_ID = "vllm"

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
            "endpoint_url must be a non-empty string"
        )

    value = value.strip()

    parsed = urlsplit(value)

    if parsed.scheme not in ("http", "https"):
        raise ValueError(
            "endpoint_url must be an http(s) URL"
        )

    if not parsed.netloc:
        raise ValueError(
            "endpoint_url must include a host"
        )

    return value


def _default_http_get(
    url,
    timeout_seconds,
):
    response = requests.get(
        url,
        timeout=timeout_seconds,
    )

    response.raise_for_status()

    return response.json()


def _base_url(
    endpoint_url,
):
    """
    Derive the server root from any endpoint form.

    Accepts the chat-completions URL (…/v1/chat/completions), an
    explicit /v1 root, or a bare host:port root.
    """

    parsed = urlsplit(endpoint_url)

    path = parsed.path or "/"

    for suffix in (
        "/v1/chat/completions",
        "/chat/completions",
        "/v1",
    ):
        if path.endswith(suffix):
            path = path[: -len(suffix)]
            break

    path = path.rstrip("/")

    return f"{parsed.scheme}://{parsed.netloc}{path}"


def _display_name_for_model_id(
    model_id,
):
    if not model_id:
        return "vLLM model"

    name = model_id.rstrip("/").rsplit("/", 1)[-1]

    return name or model_id


class VllmModelCatalog:
    """
    Read-only discovery for one vLLM OpenAI-compatible endpoint.
    """

    def __init__(
        self,
        endpoint_url,
        *,
        http_get=None,
        timeout_seconds=DEFAULT_TIMEOUT_SECONDS,
    ):
        self.endpoint_url = _canonical_endpoint_url(
            endpoint_url,
        )

        if http_get is None:
            http_get = _default_http_get

        if not callable(http_get):
            raise TypeError(
                "http_get must be callable"
            )

        self._http_get = http_get
        self.timeout_seconds = timeout_seconds

    def list_models(
        self,
    ):
        url = f"{_base_url(self.endpoint_url)}/v1/models"

        try:
            payload = self._http_get(
                url,
                self.timeout_seconds,
            )
        except Exception as exc:
            raise ModelCatalogUnavailable(
                "vLLM model catalog is unavailable"
            ) from exc

        if not isinstance(payload, dict):
            raise ModelCatalogUnavailable(
                "vLLM /v1/models response is invalid"
            )

        data = payload.get("data")

        if not isinstance(data, list):
            raise ModelCatalogUnavailable(
                "vLLM /v1/models response is invalid"
            )

        models = []

        for entry in data:
            if not isinstance(entry, dict):
                continue

            model_id = entry.get("id")

            if not isinstance(model_id, str) or not model_id.strip():
                continue

            models.append(
                AvailableModel(
                    provider_id=DEFAULT_PROVIDER_ID,
                    endpoint_url=self.endpoint_url,
                    model_key=model_id.strip(),
                    display_name=_display_name_for_model_id(
                        model_id.strip(),
                    ),
                    loaded=True,
                    loaded_instance_count=1,
                )
            )

        return tuple(models)
