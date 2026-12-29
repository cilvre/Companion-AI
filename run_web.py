import importlib
import os
import sys
import warnings
from threading import Thread
from urllib.parse import urlsplit

import requests

# Milestone 12 cosmetic: the transcription/audio native stack
# (ctranslate2 via faster_whisper) leaves one multiprocessing
# semaphore registered when the interpreter exits, so
# multiprocessing.resource_tracker prints a "1 leaked semaphore"
# UserWarning at uvicorn shutdown. It is harmless (the OS reclaims
# the resource) and only appears on shutdown. Silence exactly that
# message; every other warning still surfaces.
warnings.filterwarnings(
    "ignore",
    message=r".*leaked semaphore.*",
    module=r"multiprocessing\.resource_tracker",
)

from app.builtin_speech_provider_catalog import (
    BuiltinSpeechProviderCatalog,
)
from app.application_settings import (
    APPLICATION_SETTINGS,
)
from app.creator.creator_draft_storage import (
    CreatorDraftStore,
)
from app.creator.stored_voice_candidates import (
    StoredCreatorVoiceCandidateAccess,
    StoredCreatorVoiceCanonicalAssetStager,
)
from app.creator.voice_candidate_storage import (
    CreatorVoiceCandidateStore,
)
from app.compute_resources import (
    AcceleratorDiscoveryUnavailable,
    ComputeResourceUnavailable,
    DarwinSystemMemoryMonitor,
    LinuxPciAcceleratorDiscovery,
    LinuxAmdSysfsResourceMonitor,
    NvidiaSmiResourceMonitor,
    ProcMeminfoSystemMemoryMonitor,
    SystemMemoryUnavailable,
    WindowsSystemMemoryMonitor,
)
from app.lmstudio_context import (
    lmstudio_api_host_from_url,
)
from app.lmstudio_model_catalog import (
    LMStudioModelCatalog,
)
from app.llamacpp_model_catalog import (
    LlamaCppModelCatalog,
)
from app.lmstudio_model_workload_estimator import (
    LMStudioModelWorkloadEstimator,
)
from app.llamacpp_model_workload_estimator import (
    LlamaCppModelWorkloadEstimator,
)
from app.model_catalog import (
    ModelCatalogUnavailable,
)
from app.qwen_speech_workload_state import (
    QwenSpeechWorkloadStateResolver,
)
from app.qwen_voice_design import (
    QwenCreatorVoiceDesignGenerator,
)
from app.qwen_voice_provisioning import (
    QwenCreatorVoiceDeliveryProvisioner,
)
from app.creator_voice_gpu import (
    CreatorVoiceGpuSwapCoordinator,
    swap_config,
)
from app.resource_fitment import (
    LocalHardwareSnapshot,
)
from app.companion import discover_companions
from app.companion_chooser import (
    BootstrapModelInfo,
)
from app.creator.openai_synthesis import (
    DEFAULT_CREATOR_SYNTHESIS_EXTRA_REQUEST_FIELDS,
    OpenAICompatibleSynthesisBackend,
)
from app.creator.openai_ready_greeting import (
    OpenAICompatibleReadyGreetingGenerator,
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

MODEL_CATALOG_URL_ENV = (
    "COMPANION_LMSTUDIO_URL"
)

RUNTIME_CHAT_URL_ENV = (
    "COMPANION_CHAT_MODEL_URL"
)

RUNTIME_CHAT_MODEL_ENV = (
    "COMPANION_CHAT_MODEL"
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


def _lmstudio_creator_chat_completions_url(
    endpoint_url,
):
    """
    Convert one saved LM Studio server endpoint into the synthesis route.

    Saved model selection owns provider/server/model identity. Any path,
    credentials, query, or fragment on the stored endpoint are deliberately
    excluded from the request URL.
    """

    api_host = (
        lmstudio_api_host_from_url(
            endpoint_url
        )
    )

    return (
        f"http://{api_host}"
        "/v1/chat/completions"
    )


def _chat_completions_url(
    provider_id,
    endpoint_url,
):
    """
    Build the runtime chat-completions URL for any chat provider.

    lmstudio keeps its historical host-normalizing route. llamacpp/vllm
    endpoints are OpenAI-compatible already: a bare root gets /v1/
    chat/completions appended; an explicit completions URL is kept.
    """

    if provider_id == "lmstudio":
        return _lmstudio_creator_chat_completions_url(
            endpoint_url
        )

    parsed = urlsplit(endpoint_url)

    path = parsed.path or ""

    if path.endswith("/chat/completions"):
        return endpoint_url

    root = path.rstrip("/")

    if not root.endswith("/v1"):
        root = f"{root}/v1"

    return f"{parsed.scheme}://{parsed.netloc}{root}/chat/completions"


def _create_lmstudio_loaded_model_post(
    selection,
    *,
    catalog_factory=None,
    post=None,
):
    """
    Guard OpenAI-compatible requests against LM Studio implicit loading.

    The selected model must already exist as exactly one loaded instance.
    Discovery is read-only; this function never loads, unloads, or chooses
    between multiple model instances.
    """

    if catalog_factory is None:
        catalog_factory = (
            LMStudioModelCatalog
        )

    if post is None:
        post = requests.post

    if not callable(
        catalog_factory
    ):
        raise TypeError(
            "catalog_factory must be callable"
        )

    if not callable(
        post
    ):
        raise TypeError(
            "post must be callable"
        )

    endpoint_url = (
        selection.endpoint_url
    )

    model_key = (
        selection.model_key
    )

    def guarded_post(
        url,
        *,
        json,
        timeout,
    ):
        try:
            catalog = (
                catalog_factory(
                    endpoint_url
                )
            )

            models = tuple(
                catalog.list_models()
            )

        except ModelCatalogUnavailable as exc:
            raise requests.ConnectionError(
                "Creator Model availability "
                "could not be checked."
            ) from exc

        matches = tuple(
            model
            for model in models
            if (
                model.provider_id
                == "lmstudio"
                and model.model_key
                == model_key
            )
        )

        if len(matches) != 1:
            raise requests.ConnectionError(
                "Selected Creator Model is not "
                "available from LM Studio."
            )

        model = matches[0]

        if (
            model.loaded_instance_count
            == 0
        ):
            raise requests.ConnectionError(
                "Selected Creator Model is not loaded. "
                "Automatic loading is disabled."
            )

        if (
            model.loaded_instance_count
            != 1
        ):
            raise requests.ConnectionError(
                "Selected Creator Model has multiple "
                "loaded instances. Automatic instance "
                "selection is disabled."
            )

        return post(
            url,
            json=json,
            timeout=timeout,
        )

    return guarded_post


def _resolve_creator_model_generation_target():
    """
    Resolve the externally managed Creator Model generation target once.

    Durable Creator Model selection is authoritative when present.
    Legacy creator-specific environment variables remain the fallback for
    installations that have not saved a Creator Model assignment yet.

    Saved LM Studio selections receive the read-only loaded-instance guard.
    This helper never loads, unloads, starts, stops, or selects a model.
    """

    settings = (
        APPLICATION_SETTINGS.state()
    )

    selection = (
        settings.creator_model
    )

    post = None

    if selection is None:
        provider_id = "lmstudio"

        endpoint_url = os.environ.get(
            CREATOR_SYNTHESIS_URL_ENV,
            DEFAULT_CREATOR_SYNTHESIS_URL,
        )

        model = os.environ.get(
            CREATOR_SYNTHESIS_MODEL_ENV,
            DEFAULT_CREATOR_SYNTHESIS_MODEL,
        )

    else:
        if (
            selection.provider_id
            not in ("lmstudio", "llamacpp", "vllm")
        ):
            raise ValueError(
                "Unsupported Creator Model provider: "
                f"{selection.provider_id}"
            )

        provider_id = selection.provider_id

        if (
            selection.endpoint_url
            is None
        ):
            raise ValueError(
                "Saved Creator Model requires "
                "an endpoint_url"
            )

        if selection.provider_id == "lmstudio":
            endpoint_url = (
                _lmstudio_creator_chat_completions_url(
                    selection.endpoint_url
                )
            )

            post = (
                _create_lmstudio_loaded_model_post(
                    selection
                )
            )
        else:
            endpoint_url = (
                _chat_completions_url(
                    selection.provider_id,
                    selection.endpoint_url,
                )
            )

            post = None

        model = (
            selection.model_key
        )

    return (
        endpoint_url,
        model,
        post,
        provider_id,
    )


def _create_creator_synthesis_backend():
    """
    Build persona synthesis from the shared Creator Model target.
    """

    (
        endpoint_url,
        model,
        post,
        _,
    ) = (
        _resolve_creator_model_generation_target()
    )

    return OpenAICompatibleSynthesisBackend(
        endpoint_url,
        model,
        extra_request_fields=(
            DEFAULT_CREATOR_SYNTHESIS_EXTRA_REQUEST_FIELDS
        ),
        post=post,
    )


def _create_creator_ready_greeting_generator():
    """
    Build Ready greeting generation from the same Creator Model target.

    The greeting adapter has its own provider-neutral domain contract but
    shares Creator Model identity, endpoint policy, provider extensions, and
    the LM Studio loaded-instance guard with persona synthesis.
    """

    (
        endpoint_url,
        model,
        post,
        _,
    ) = (
        _resolve_creator_model_generation_target()
    )

    return OpenAICompatibleReadyGreetingGenerator(
        endpoint_url,
        model,
        extra_request_fields=(
            DEFAULT_CREATOR_SYNTHESIS_EXTRA_REQUEST_FIELDS
        ),
        post=post,
    )


def _create_creator_resource_lifecycle():
    """
    Keep model-server lifecycle ownership outside Companion AI.

    LM Studio and its models are user-managed external infrastructure.
    Companion AI may inspect availability and readiness through read-only
    discovery and health checks, but it must not load, unload, start, stop,
    or otherwise own the selected model's lifecycle.

    Returning None is the chooser contract for an externally managed
    Creator-model backend.
    """

    return None


def _create_creator_voice_design_generator(
    *,
    candidate_store,
    draft_id_provider,
):
    """
    Build the creator-time VoiceDesign capability from durable speech config.

    Qwen is currently the only supported VoiceDesign implementation.

    The ordinary speech endpoint is deliberately ignored here. VoiceDesign
    requires its own explicit provider-owned endpoint under
    config.voice_design.

    Legacy Qwen settings that contain only runtime configuration remain valid
    application settings; they simply do not configure Creator VoiceDesign.
    """

    settings = (
        APPLICATION_SETTINGS.state()
    )

    selection = getattr(
        settings,
        "speech_provider",
        None,
    )

    if (
        selection is None
        or selection.provider_id
        != "qwen"
    ):
        return None

    config = selection.config

    if not isinstance(
        config,
        dict,
    ):
        return None

    if not isinstance(
        config.get(
            "voice_design"
        ),
        dict,
    ):
        return None

    return QwenCreatorVoiceDesignGenerator(
        config=config,
        candidate_store=candidate_store,
        draft_id_provider=(
            draft_id_provider
        ),
    )


def _create_creator_voice_gpu_swap():
    """
    Build the Creator VoiceDesign exclusive-GPU swap coordinator.

    Configured from the same durable Qwen speech selection as the
    delivery provisioner: config.voice_design.swap_command must be
    present, otherwise the swap feature stays off and the VoiceDesign
    service is assumed operator-managed (pre-existing behavior).
    """

    settings = (
        APPLICATION_SETTINGS.state()
    )

    selection = getattr(
        settings,
        "speech_provider",
        None,
    )

    if (
        selection is None
        or selection.provider_id
        != "qwen"
    ):
        return None

    config = selection.config

    if not isinstance(
        config,
        dict,
    ):
        return None

    if not isinstance(
        config.get(
            "voice_design"
        ),
        dict,
    ):
        return None

    swap = swap_config(
        config["voice_design"]
    )

    if swap is None:
        return None

    return CreatorVoiceGpuSwapCoordinator(
        config=config["voice_design"],
    )


def _create_creator_voice_delivery_provisioner():
    """
    Build hidden runtime-delivery provisioning from durable speech config.

    Qwen is currently the only supported delivery provisioner.

    The ordinary speech endpoint is deliberately ignored here. Delivery
    provisioning requires its own explicit provider-owned endpoint under
    config.provisioning and never gains provider lifecycle authority.
    """

    settings = (
        APPLICATION_SETTINGS.state()
    )

    selection = getattr(
        settings,
        "speech_provider",
        None,
    )

    if (
        selection is None
        or selection.provider_id
        != "qwen"
    ):
        return None

    config = selection.config

    if not isinstance(
        config,
        dict,
    ):
        return None

    if not isinstance(
        config.get(
            "provisioning"
        ),
        dict,
    ):
        return None

    return (
        QwenCreatorVoiceDeliveryProvisioner(
            config=config,
        )
    )


def _create_runtime_model_catalog():
    """
    Build read-only model discovery from durable application configuration.

    A saved Model Provider selection is authoritative. The legacy environment
    variable remains a fallback only for installations that have not yet saved
    preflight model-server configuration.
    """

    settings = (
        APPLICATION_SETTINGS.state()
    )

    selection = getattr(
        settings,
        "model_provider",
        None,
    )

    if selection is None:
        endpoint_url = os.environ.get(
            MODEL_CATALOG_URL_ENV,
            DEFAULT_MODEL_CATALOG_URL,
        )

    else:
        if selection.provider_id not in (
            "lmstudio",
            "llamacpp",
        ):
            raise ValueError(
                "Unsupported Model Provider: "
                f"{selection.provider_id}"
            )

        if (
            selection.endpoint_url
            is None
        ):
            raise ValueError(
                "Saved Model Provider requires "
                "an endpoint_url"
            )

        endpoint_url = (
            selection.endpoint_url
        )

        if selection.provider_id == "llamacpp":
            return LlamaCppModelCatalog(
                endpoint_url
            )

    return LMStudioModelCatalog(
        endpoint_url
    )


def _resolve_model_workload_estimator(
    provider_id,
):
    """
    Resolve provider-owned read-only model resource estimation.

    The returned estimator may inspect provider metadata and dry-run resource
    estimates, but it has no lifecycle authority.
    """

    if (
        not isinstance(
            provider_id,
            str,
        )
        or not provider_id.strip()
    ):
        raise ValueError(
            "Model Provider identifier is required"
        )

    provider_id = (
        provider_id.strip()
    )

    if provider_id == "lmstudio":
        return (
            LMStudioModelWorkloadEstimator()
        )

    if provider_id == "llamacpp":
        return (
            LlamaCppModelWorkloadEstimator()
        )

    raise ValueError(
        "Unsupported Model Provider "
        "workload estimator: "
        f"{provider_id}"
    )


def _resolve_speech_workload_state_resolver(
    provider_id,
):
    """
    Resolve provider-owned read-only speech workload state discovery.

    Residency evidence is advisory only. Resolvers do not gain lifecycle
    authority and do not infer deployment or compute placement from URLs.
    """

    if (
        not isinstance(
            provider_id,
            str,
        )
        or not provider_id.strip()
    ):
        raise ValueError(
            "Speech Provider identifier is required"
        )

    provider_id = (
        provider_id.strip()
    )

    if provider_id == "qwen":
        return (
            QwenSpeechWorkloadStateResolver()
        )

    raise ValueError(
        "Unsupported Speech Provider "
        "workload state resolver: "
        f"{provider_id}"
    )


def _create_local_hardware_snapshot():
    """
    Best-effort telemetry for the Companion AI host.

    Missing telemetry is represented by absent snapshot fields rather than by
    guessing. This function never scans model-server state or processes.
    """

    system_memory = None
    detected_accelerators = ()
    accelerators = ()

    try:
        detected_accelerators = (
            LinuxPciAcceleratorDiscovery()
            .discover()
        )
    except AcceleratorDiscoveryUnavailable:
        pass

    try:
        if sys.platform == "darwin":
            system_memory = (
                DarwinSystemMemoryMonitor()
                .snapshot()
            )
        elif sys.platform == "win32":
            system_memory = (
                WindowsSystemMemoryMonitor()
                .snapshot()
            )
        else:
            system_memory = (
                ProcMeminfoSystemMemoryMonitor()
                .snapshot()
            )
    except SystemMemoryUnavailable:
        pass

    try:
        accelerators = (
            NvidiaSmiResourceMonitor()
            .snapshots()
        )
    except ComputeResourceUnavailable:
        pass

    # AMD cards get VRAM telemetry from amdgpu sysfs (no ROCm
    # needed); they join the confirmed list so placement can name them.
    accelerators = accelerators + (
        LinuxAmdSysfsResourceMonitor().snapshots()
    )

    return LocalHardwareSnapshot(
        system_memory=system_memory,
        detected_accelerators=(
            detected_accelerators
        ),
        accelerators=accelerators,
    )


def _create_runtime_speech_provider_catalog():
    """
    Build read-only discovery for speech-provider implementations.

    Provider discovery is application-level and does not depend on whichever
    companion becomes active.
    """

    return BuiltinSpeechProviderCatalog()


def _create_creator_model_info(
    backend,
    provider_id=None,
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
        provider_id=provider_id,
    )


def _create_creator_model_target():
    """
    Build a fresh Creator Model binding from saved settings.

    The chooser calls this after System Setup saves settings so a new
    Creator Model selection takes effect without a process restart.
    """

    (
        _,
        _,
        _,
        provider_id,
    ) = (
        _resolve_creator_model_generation_target()
    )

    backend = _create_creator_synthesis_backend()

    return (
        _create_creator_model_info(backend, provider_id),
        backend,
        _create_creator_ready_greeting_generator(),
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
    (
        _,
        _,
        _,
        creator_provider_id,
    ) = (
        _resolve_creator_model_generation_target()
    )

    synthesis_backend = (
        _create_creator_synthesis_backend()
    )

    ready_greeting_generator = (
        _create_creator_ready_greeting_generator()
    )

    model_info = (
        _create_creator_model_info(
            synthesis_backend,
            creator_provider_id,
        )
    )

    creator_resource_lifecycle = (
        _create_creator_resource_lifecycle()
    )

    # Voice candidates are temporary Creator-draft artifacts. The chooser,
    # candidate store, listing/audition adapter, and VoiceDesign generator
    # therefore share one exact CreatorDraftStore instance.
    draft_store = CreatorDraftStore()

    server_holder = {}

    def active_creator_draft_id():
        server = server_holder.get(
            "server"
        )

        if server is None:
            raise RuntimeError(
                "Creator chooser server "
                "is not ready"
            )

        return (
            server
            .chooser_state
            .creator_state()
            .draft_id()
        )

    candidate_store = (
        CreatorVoiceCandidateStore(
            draft_store
        )
    )

    candidate_access = (
        StoredCreatorVoiceCandidateAccess(
            candidate_store=(
                candidate_store
            ),
            draft_id_provider=(
                active_creator_draft_id
            ),
        )
    )

    canonical_voice_stager = (
        StoredCreatorVoiceCanonicalAssetStager(
            candidate_store=(
                candidate_store
            ),
            draft_store=(
                draft_store
            ),
            draft_id_provider=(
                active_creator_draft_id
            ),
        )
    )

    voice_design_generator = (
        _create_creator_voice_design_generator(
            candidate_store=(
                candidate_store
            ),
            draft_id_provider=(
                active_creator_draft_id
            ),
        )
    )

    voice_delivery_provisioner = (
        _create_creator_voice_delivery_provisioner()
    )

    voice_gpu_swap = _create_creator_voice_gpu_swap()

    chooser_kwargs = dict(
        model_catalog_factory=(
            _create_runtime_model_catalog
        ),
        model_workload_estimator_resolver=(
            _resolve_model_workload_estimator
        ),
        speech_provider_catalog=(
            _create_runtime_speech_provider_catalog()
        ),
        speech_workload_state_resolver=(
            _resolve_speech_workload_state_resolver
        ),
        hardware_snapshot_factory=(
            _create_local_hardware_snapshot
        ),
        synthesis_backend=(
            synthesis_backend
        ),
        creator_ready_greeting_generator=(
            ready_greeting_generator
        ),
        model_info=model_info,
        model_target_factory=(
            _create_creator_model_target
        ),
        draft_store=draft_store,
        creator_resource_lifecycle=(
            creator_resource_lifecycle
        ),
        creator_voice_auditioner=(
            candidate_access
        ),
        creator_voice_candidate_source=(
            candidate_access
        ),
        creator_voice_design_generator=(
            voice_design_generator
        ),
        creator_voice_canonical_asset_stager=(
            canonical_voice_stager
        ),
        creator_voice_canonical_asset_source=(
            canonical_voice_stager
        ),
        creator_voice_delivery_provisioner=(
            voice_delivery_provisioner
        ),
        creator_voice_gpu_swap=(
            voice_gpu_swap
        ),
    )

    from app.webapp.chooser import (
        build_chooser_container,
        create_chooser_app,
    )

    chooser_container = build_chooser_container(
        companions=companions,
        **chooser_kwargs,
    )
    server = chooser_container

    server_holder[
        "server"
    ] = server

    # Crash recovery: if a previous process died while VoiceDesign was
    # resident for the Design subflow, block startup until the runtime
    # speech service is swapped back in (no-op when the marker is
    # absent, which is the normal case).
    try:
        server.chooser_state.reconcile_creator_gpu_swap()
    except Exception:
        pass

    import uvicorn

    chooser_config = uvicorn.Config(
        create_chooser_app(
            chooser_container,
            lan_enabled_provider=lambda: (
                APPLICATION_SETTINGS.state().lan_access_enabled
            ),
        ),
        host=host,
        port=port,
        log_level="warning",
        **_ssl_options(),
    )
    uvicorn_server = uvicorn.Server(chooser_config)
    from app import https_access as _https_access_module

    _https_access_module.register_live_ssl_config(chooser_config)
    thread = Thread(
        target=uvicorn_server.run,
        daemon=True,
        name="companion-chooser",
    )
    thread.start()
    chooser_port = port

    print()
    print("Companion AI companion chooser (FastAPI port)")
    print(
        f"http://{host}:{chooser_port}"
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
        runtime_port = chooser_port

        return companion, runtime_port

    finally:
        uvicorn_server.should_exit = True

        thread.join(
            timeout=5,
        )


def _configure_runtime_chat_model_environment():
    """
    Hand the durable Chat Model selection to the active runtime.

    The runtime receives only connection/model identity. LM Studio remains
    externally managed; this function never loads, unloads, starts, stops,
    or otherwise mutates provider state.

    With no durable Chat Model selection, legacy app.config defaults or
    explicit environment configuration remain available.
    """

    settings = (
        APPLICATION_SETTINGS.state()
    )

    selection = getattr(
        settings,
        "chat_model",
        None,
    )

    if selection is None:
        return

    if (
        selection.provider_id
        not in ("lmstudio", "llamacpp", "vllm")
    ):
        raise ValueError(
            "Unsupported Chat Model provider: "
            f"{selection.provider_id}"
        )

    if (
        selection.endpoint_url
        is None
    ):
        raise ValueError(
            "Saved Chat Model requires "
            "an endpoint_url"
        )

    os.environ[
        RUNTIME_CHAT_URL_ENV
    ] = _chat_completions_url(
        selection.provider_id,
        selection.endpoint_url,
    )

    os.environ[
        RUNTIME_CHAT_MODEL_ENV
    ] = selection.model_key

    os.environ[
        "COMPANION_CHAT_PROVIDER"
    ] = selection.provider_id


def _run_fastapi_chat_server(companion, *, host, port):
    """Serve the chat UI with the FastAPI port.

    The stdlib server was deleted after increment 7's flag flip; this
    is the only chat implementation. Same companion activation order
    as the old runtime path: app.config resolves ACTIVE_COMPANION at
    import time.
    """
    import uvicorn

    _configure_runtime_chat_model_environment()

    os.environ["COMPANION_ACTIVE_ID"] = companion.id

    memory = importlib.import_module("app.memory")
    memory.init_memory()

    web_server = importlib.import_module("app.web_server")
    from app.speech_artifacts import SpeechArtifactStore

    # Crash-safe startup reconcile for speech artifacts.
    try:
        SpeechArtifactStore(companion.id).reconcile_orphans()
    except Exception as exc:
        print(f"Speech orphan reconcile skipped: {exc}")

    # Warm the transcription model on a background thread. The first
    # mic recording otherwise cold-loads Whisper on the request path
    # (MacBook validation: the whole UI stalled ~15s on first use).
    # Daemon thread: never blocks startup, failure is silent because
    # the lazy path in app.transcription still works on demand.
    def _warm_transcription():
        try:
            from app.transcription import _get_whisper

            _get_whisper()
        except Exception as exc:
            print(f"Whisper warmup skipped: {exc}")

    import threading

    threading.Thread(
        target=_warm_transcription,
        daemon=True,
        name="whisper-warmup",
    ).start()

    from app.webapp.chat import create_chat_app

    # The /api/exit route reads the uvicorn server from this holder to
    # request graceful shutdown. The app is built before the server
    # exists, so the factory shares the dict with the route instead of
    # the instance.
    chat_server_holder = {}
    create_chat_app._server_holder = chat_server_holder

    config = uvicorn.Config(
        create_chat_app(
            lan_enabled_provider=lambda: (
                APPLICATION_SETTINGS.state().lan_access_enabled
            ),
        ),
        host=host,
        port=port,
        log_level="info",
        **_ssl_options(),
        # Browsers hold the /api/events SSE stream open indefinitely,
        # so an unbounded graceful shutdown never completes: it wedges
        # both /api/exit (return to menu) and run_web.sh restart.
        # Two seconds is generous for real in-flight requests and
        # forces the streaming connections closed after that.
        timeout_graceful_shutdown=2,
    )
    server = uvicorn.Server(config)
    chat_server_holder["server"] = server
    from app import https_access as _https_access_module

    _https_access_module.register_live_ssl_config(config)

    # Proactive messaging scheduler (daemon; per-companion settings are
    # re-read from disk every tick, so enabling it in Settings needs no
    # restart). Generation reuses the durable conversation path.
    from app.conversation import _generate_durable_response
    from app.proactive_scheduler import ProactiveScheduler
    from app.session import ACTIVE_SESSION

    proactive_scheduler = ProactiveScheduler(
        session=ACTIVE_SESSION,
        companion=companion,
        generate=_generate_durable_response,
    )
    proactive_scheduler.start()

    print()
    print("Companion AI web interface (FastAPI port)")
    print(f"Active companion: {companion.display_name}")
    print(f"http://{host}:{port}")
    print("Press Ctrl+C to stop.")
    print()

    try:
        server.run()
    except KeyboardInterrupt:
        print("\nStopping Companion AI...")


def _ssl_options():
    """uvicorn SSL kwargs when HTTPS is enabled and a cert exists.

    The toggle lives in System Setup; the certificate is generated
    there too. If either is missing the server stays plain HTTP, which
    is the loopback default and always works.
    """

    if not APPLICATION_SETTINGS.state().https_enabled:
        return {}

    from app import https_access

    paths = https_access.ssl_file_paths()
    if paths is None:
        print(
            "HTTPS is enabled but no certificate exists yet; "
            "starting with plain HTTP. Generate the certificate in "
            "System Setup."
        )
        return {}

    cert_path, key_path = paths
    return {
        "ssl_certfile": str(cert_path),
        "ssl_keyfile": str(key_path),
    }


def main():
    host = os.environ.get("COMPANION_WEB_HOST")

    if host is None:
        # Explicit env override wins; otherwise always bind all
        # interfaces (issue #4). The auth middleware in
        # app/webapp/auth.py is the actual boundary: non-loopback
        # clients are refused unless the LAN gate is configured, so
        # the System Setup toggle takes effect on save instead of
        # requiring a restart to re-bind the socket.
        host = "0.0.0.0"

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
        environment=os.environ,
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

    _run_fastapi_chat_server(companion, host=host, port=port)

    # /api/exit asked to return to the chooser. Companion and
    # model bindings resolve at import time inside this process,
    # so the only clean way back to the menu is a fresh process:
    # re-exec with a one-shot marker that forces the chooser for
    # exactly one startup (settings stay untouched; Ctrl+C never
    # sets the marker and still exits normally).
    if os.environ.get("COMPANION_EXIT_TO_MENU") == "1":
        os.environ.pop("COMPANION_EXIT_TO_MENU", None)
        # The chat path pins the active companion into the
        # environment; the chooser must not inherit it.
        os.environ.pop("COMPANION_ACTIVE_ID", None)
        os.environ["COMPANION_FORCE_CHOOSE"] = "1"
        print("\nReturning to the companion menu...")
        try:
            os.execv(sys.executable, [sys.executable, *sys.orig_argv[1:]])
        except OSError as exc:
            print(f"Could not return to the menu: {exc}")
    return


if __name__ == "__main__":
    main()
