import importlib
import os
from threading import Thread
from urllib.parse import urlsplit

from app.alltalk_voice_catalog import (
    AllTalkVoiceCatalog,
)
from app.application_settings import (
    APPLICATION_SETTINGS,
)
from app.lmstudio_model_catalog import (
    LMStudioModelCatalog,
)
from app.companion import discover_companions
from app.companion_chooser import (
    BootstrapModelInfo,
    create_companion_chooser_server,
)
from app.creator.openai_synthesis import (
    DEFAULT_CREATOR_SYNTHESIS_EXTRA_REQUEST_FIELDS,
    OpenAICompatibleSynthesisBackend,
)
from app.startup_selection import (
    resolve_startup_companion,
)


CREATOR_SYNTHESIS_URL_ENV = (
    "COMPANION_CREATOR_SYNTHESIS_URL"
)
CREATOR_SYNTHESIS_MODEL_ENV = (
    "COMPANION_CREATOR_SYNTHESIS_MODEL"
)

CREATOR_VOICE_CATALOG_URL_ENV = (
    "COMPANION_CREATOR_VOICE_CATALOG_URL"
)

MODEL_CATALOG_URL_ENV = (
    "COMPANION_LMSTUDIO_URL"
)

DEFAULT_MODEL_CATALOG_URL = (
    "http://127.0.0.1:1234"
)

DEFAULT_CREATOR_SYNTHESIS_URL = (
    "http://127.0.0.1:1234/v1/chat/completions"
)
DEFAULT_CREATOR_SYNTHESIS_MODEL = (
    "hermes-3-llama-3.1-8b"
)

DEFAULT_CREATOR_VOICE_CATALOG_URL = (
    "http://127.0.0.1:7851/api/voices"
)


def _create_creator_synthesis_backend():
    """
    Build the pre-runtime creator backend without importing app.config.

    Creator-specific environment variables can override the local defaults
    independently of whichever companion is eventually activated.
    """

    endpoint_url = os.environ.get(
        CREATOR_SYNTHESIS_URL_ENV,
        DEFAULT_CREATOR_SYNTHESIS_URL,
    )

    model = os.environ.get(
        CREATOR_SYNTHESIS_MODEL_ENV,
        DEFAULT_CREATOR_SYNTHESIS_MODEL,
    )

    return OpenAICompatibleSynthesisBackend(
        endpoint_url,
        model,
        extra_request_fields=(
            DEFAULT_CREATOR_SYNTHESIS_EXTRA_REQUEST_FIELDS
        ),
    )


def _create_creator_voice_catalog():
    """
    Build pre-runtime installed-voice discovery without importing app.config.
    """

    endpoint_url = os.environ.get(
        CREATOR_VOICE_CATALOG_URL_ENV,
        DEFAULT_CREATOR_VOICE_CATALOG_URL,
    )

    return AllTalkVoiceCatalog(
        endpoint_url
    )


def _create_runtime_model_catalog():
    """
    Build read-only model discovery independently of active runtime config.
    """

    endpoint_url = os.environ.get(
        MODEL_CATALOG_URL_ENV,
        DEFAULT_MODEL_CATALOG_URL,
    )

    return LMStudioModelCatalog(
        endpoint_url
    )


def _create_creator_model_info(
    backend,
):
    """
    Extract only safe display metadata from the configured endpoint.

    URL credentials, query strings, fragments, headers, and request fields
    are deliberately excluded.
    """

    parsed = urlsplit(
        backend.endpoint_url
    )

    host = parsed.hostname

    if not host:
        raise ValueError(
            "Creator synthesis endpoint must "
            "include a host"
        )

    port = parsed.port

    if port is not None:
        host = f"{host}:{port}"

    return BootstrapModelInfo(
        host=host,
        endpoint=(
            parsed.path
            or "/"
        ),
        requested_model=backend.model,
    )


def _choose_companion(
    companions,
    *,
    host,
    port,
):
    """
    Run the bootstrap-safe chooser until a companion is selected.

    No active-companion runtime modules have been imported yet.
    """
    synthesis_backend = (
        _create_creator_synthesis_backend()
    )

    model_info = (
        _create_creator_model_info(
            synthesis_backend
        )
    )

    voice_catalog = (
        _create_creator_voice_catalog()
    )

    server = create_companion_chooser_server(
        companions,
        synthesis_backend=(
            synthesis_backend
        ),
        model_info=model_info,
        voice_catalog=voice_catalog,
        host=host,
        port=port,
    )

    thread = Thread(
        target=server.serve_forever,
        daemon=True,
        name="companion-chooser",
    )

    thread.start()

    print()
    print("Companion AI companion chooser")
    print(
        f"http://{host}:{server.server_port}"
    )
    print("Choose a companion to continue.")
    print("Press Ctrl+C to stop.")
    print()

    try:
        companion = (
            server
            .chooser_state
            .wait_for_selection()
        )

        if companion is None:
            raise RuntimeError(
                "Companion chooser ended without "
                "a selection."
            )

        # When port=0 is used, preserve the chooser's actual
        # assigned port for the runtime server so the browser
        # stays on one address.
        runtime_port = server.server_port

        return companion, runtime_port

    finally:
        server.shutdown()
        server.server_close()

        thread.join(
            timeout=2,
        )


def _create_runtime_server(
    companion,
    *,
    host,
    port,
):
    """
    Activate one companion before importing runtime modules.

    app.config resolves ACTIVE_COMPANION at import time, so the
    environment must be established before app.memory or
    app.web_server can be imported.
    """
    os.environ[
        "COMPANION_ACTIVE_ID"
    ] = companion.id

    memory = importlib.import_module(
        "app.memory"
    )

    web_server = importlib.import_module(
        "app.web_server"
    )

    memory.init_memory()

    model_catalog = (
        _create_runtime_model_catalog()
    )

    return web_server.create_server(
        host=host,
        port=port,
        model_catalog=model_catalog,
    )


def main():
    host = os.environ.get(
        "COMPANION_WEB_HOST",
        "127.0.0.1",
    )

    port = int(
        os.environ.get(
            "COMPANION_WEB_PORT",
            "8765",
        )
    )

    companions = discover_companions()

    selection = resolve_startup_companion(
        APPLICATION_SETTINGS.state(),
        companions,
    )

    companion = selection.companion

    if companion is None:
        try:
            companion, port = _choose_companion(
                companions,
                host=host,
                port=port,
            )
        except KeyboardInterrupt:
            print()
            return

    server = _create_runtime_server(
        companion,
        host=host,
        port=port,
    )

    print()
    print(
        "Companion AI web interface"
    )
    print(
        f"Active companion: "
        f"{companion.display_name}"
    )
    print(
        f"http://{host}:{server.server_port}"
    )
    print("Press Ctrl+C to stop.")
    print()

    try:
        server.serve_forever()

    except KeyboardInterrupt:
        print(
            "\nStopping Companion AI..."
        )

    finally:
        server.server_close()


if __name__ == "__main__":
    main()
