from copy import deepcopy
from urllib.parse import urlsplit

import lmstudio as lms

from app.lmstudio_context import (
    lmstudio_api_host_from_url,
)
from app.model_catalog import (
    AvailableModel,
    ModelCatalogUnavailable,
)


DEFAULT_PROVIDER_ID = "lmstudio"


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
            "LM Studio endpoint URL is required"
        )

    value = value.strip()

    parsed = urlsplit(
        value
    )

    if parsed.scheme != "http":
        raise ValueError(
            "LM Studio endpoint URL must use http"
        )

    if parsed.hostname is None:
        raise ValueError(
            "LM Studio endpoint URL must contain a hostname"
        )

    try:
        port = parsed.port
    except ValueError as exc:
        raise ValueError(
            "LM Studio endpoint URL must contain "
            "a valid port"
        ) from exc

    if port is None:
        port = 80

    hostname = parsed.hostname

    if ":" in hostname:
        hostname = (
            f"[{hostname}]"
        )

    return (
        f"http://{hostname}:{port}"
    )


def _loaded_model_key(
    handle,
):
    info = handle.get_info()

    value = getattr(
        info,
        "model_key",
        None,
    )

    if (
        not isinstance(
            value,
            str,
        )
        or not value.strip()
    ):
        return None

    return value.strip()


def _load_config_dict(
    handle,
):
    config = handle.get_load_config()

    to_dict = getattr(
        config,
        "to_dict",
        None,
    )

    if not callable(
        to_dict
    ):
        raise ModelCatalogUnavailable(
            "LM Studio loaded model configuration "
            "cannot be serialized"
        )

    value = to_dict()

    if not isinstance(
        value,
        dict,
    ):
        raise ModelCatalogUnavailable(
            "LM Studio loaded model configuration "
            "must serialize to an object"
        )

    return deepcopy(
        value
    )


class LMStudioModelCatalog:
    """
    Read-only discovery for downloaded LM Studio LLMs.

    list_models() may inspect downloaded models and already-loaded model
    instances. It never calls LM Studio's model(), load_new_instance(),
    unload(), or any other lifecycle surface.
    """

    def __init__(
        self,
        endpoint_url,
        *,
        client_factory=None,
    ):
        self.endpoint_url = (
            _canonical_endpoint_url(
                endpoint_url
            )
        )

        self.api_host = (
            lmstudio_api_host_from_url(
                self.endpoint_url
            )
        )

        if client_factory is None:
            client_factory = lms.Client

        if not callable(
            client_factory
        ):
            raise TypeError(
                "client_factory must be callable"
            )

        self._client_factory = (
            client_factory
        )

    def list_models(
        self,
    ):
        client = None

        try:
            client = self._client_factory(
                self.api_host
            )

            downloaded = tuple(
                client.llm.list_downloaded()
            )

            loaded = tuple(
                client.llm.list_loaded()
            )

            loaded_by_key = {}

            for handle in loaded:
                model_key = (
                    _loaded_model_key(
                        handle
                    )
                )

                if model_key is None:
                    continue

                loaded_by_key.setdefault(
                    model_key,
                    [],
                ).append(
                    handle
                )

            models = []

            for item in downloaded:
                info = item.info

                model_key = getattr(
                    info,
                    "model_key",
                    None,
                )

                display_name = getattr(
                    info,
                    "display_name",
                    None,
                )

                if (
                    not isinstance(
                        model_key,
                        str,
                    )
                    or not model_key.strip()
                ):
                    raise ModelCatalogUnavailable(
                        "LM Studio returned a downloaded "
                        "model without model_key"
                    )

                if (
                    not isinstance(
                        display_name,
                        str,
                    )
                    or not display_name.strip()
                ):
                    display_name = (
                        model_key
                    )

                matches = tuple(
                    loaded_by_key.get(
                        model_key,
                        (),
                    )
                )

                instance_identifier = None
                load_config = None

                if len(matches) == 1:
                    identifier = getattr(
                        matches[0],
                        "identifier",
                        None,
                    )

                    if (
                        isinstance(
                            identifier,
                            str,
                        )
                        and identifier.strip()
                    ):
                        instance_identifier = (
                            identifier.strip()
                        )

                    load_config = (
                        _load_config_dict(
                            matches[0]
                        )
                    )

                models.append(
                    AvailableModel(
                        provider_id=(
                            DEFAULT_PROVIDER_ID
                        ),
                        endpoint_url=(
                            self.endpoint_url
                        ),
                        model_key=(
                            model_key
                        ),
                        display_name=(
                            display_name
                        ),
                        size_bytes=getattr(
                            info,
                            "size_bytes",
                            None,
                        ),
                        params_string=getattr(
                            info,
                            "params_string",
                            None,
                        ),
                        architecture=getattr(
                            info,
                            "architecture",
                            None,
                        ),
                        max_context_length=getattr(
                            info,
                            "max_context_length",
                            None,
                        ),
                        format=getattr(
                            info,
                            "format",
                            None,
                        ),
                        vision=bool(
                            getattr(
                                info,
                                "vision",
                                False,
                            )
                        ),
                        trained_for_tool_use=bool(
                            getattr(
                                info,
                                "trained_for_tool_use",
                                False,
                            )
                        ),
                        loaded=bool(
                            matches
                        ),
                        loaded_instance_count=(
                            len(matches)
                        ),
                        loaded_instance_identifier=(
                            instance_identifier
                        ),
                        loaded_load_config=(
                            load_config
                        ),
                    )
                )

            return tuple(
                sorted(
                    models,
                    key=lambda model: (
                        model
                        .display_name
                        .casefold(),
                        model.model_key,
                    ),
                )
            )

        except ModelCatalogUnavailable:
            raise

        except Exception as exc:
            raise ModelCatalogUnavailable(
                "LM Studio model discovery failed"
            ) from exc

        finally:
            if client is not None:
                client.close()
