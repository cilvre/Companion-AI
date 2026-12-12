"""Chooser tests: chooser core, companion selection, model status, system setup, speech status.
Split from test_companion_chooser.py on 2026-11-07 (pure motion).
Shared fakes/helpers live in tests/chooser_support.py."""
import pytest
from tests.chooser_support import (
    FakeBrowserVoiceDesignCapability, FakeCreatorSynthesisBackend, HTTPError,
    Path, Request, Thread, ast, chooser, chooser_server,
    complete_browser_creator_to_review, create_voice_design_route_server,
    json, make_profile, post_json, read_json, server_url, urlopen
)




def test_chooser_module_has_no_active_runtime_imports():
    source = Path(
        chooser.__file__
    ).read_text(
        encoding="utf-8"
    )

    tree = ast.parse(
        source
    )

    imported_modules = set()

    for node in ast.walk(tree):
        if isinstance(
            node,
            ast.Import,
        ):
            imported_modules.update(
                alias.name
                for alias in node.names
            )

        elif isinstance(
            node,
            ast.ImportFrom,
        ):
            if node.module:
                imported_modules.add(
                    node.module
                )

    assert "app.config" not in imported_modules
    assert "app.memory" not in imported_modules
    assert "app.web_server" not in imported_modules



def test_companion_api_exposes_profiles(
    chooser_server,
):
    payload = read_json(
        chooser_server,
        "/api/companions",
    )

    assert payload == {
        "companions": [
            {
                "id": "ember",
                "display_name": "Ember",
                "has_avatar": True,
            },
            {
                "id": "rowan",
                "display_name": "Rowan",
                "has_avatar": False,
            },
        ]
    }



def test_chooser_page_contains_new_companion_card(
    chooser_server,
):
    with urlopen(
        server_url(
            chooser_server,
            "/",
        ),
        timeout=2,
    ) as response:
        html = (
            response
            .read()
            .decode("utf-8")
        )

    assert "Meet someone new" in html

    # The card previews the real card shape: portrait geometry
    # with a question mark, not a bare plus sign.
    assert "chooser-new-portrait" in html
    assert "chooser-card-placeholder" in html
    assert "chooser-new-symbol" not in html



def test_avatar_is_served_from_profile(
    chooser_server,
):
    with urlopen(
        server_url(
            chooser_server,
            "/api/avatar?companion_id=ember",
        ),
        timeout=2,
    ) as response:
        assert (
            response.read()
            == b"test-avatar"
        )



def test_select_companion_records_exact_profile(
    chooser_server,
):
    payload = post_json(
        chooser_server,
        "/api/select",
        {
            "companion_id": "rowan",
        },
    )

    assert payload == {
        "selected": {
            "id": "rowan",
            "display_name": "Rowan",
        }
    }

    selected = (
        chooser_server
        .chooser_state
        .selected_companion()
    )

    assert selected is not None
    assert selected.id == "rowan"



def test_unknown_selection_fails_closed(
    chooser_server,
):
    with pytest.raises(
        HTTPError,
    ) as exc_info:
        post_json(
            chooser_server,
            "/api/select",
            {
                "companion_id": "missing",
            },
        )

    error = exc_info.value

    try:

        assert error.code == 404

    finally:

        error.close()

    assert (
        chooser_server
        .chooser_state
        .selected_companion()
        is None
    )



def test_second_different_selection_is_rejected(
    chooser_server,
):
    post_json(
        chooser_server,
        "/api/select",
        {
            "companion_id": "rowan",
        },
    )

    with pytest.raises(
        HTTPError,
    ) as exc_info:
        post_json(
            chooser_server,
            "/api/select",
            {
                "companion_id": "ember",
            },
        )

    error = exc_info.value

    try:

        assert error.code == 409

    finally:

        error.close()

    assert (
        chooser_server
        .chooser_state
        .selected_companion()
        .id
        == "rowan"
    )



def test_empty_chooser_is_supported():
    server = (
        chooser.create_companion_chooser_server(
            [],
            host="127.0.0.1",
            port=0,
        )
    )

    thread = Thread(
        target=server.serve_forever,
        daemon=True,
    )

    thread.start()

    try:
        payload = read_json(
            server,
            "/api/companions",
        )

        assert payload == {
            "companions": []
        }
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)



def test_model_status_exposes_safe_ready_configuration(
    chooser_server,
):
    payload = read_json(
        chooser_server,
        "/api/model/status",
    )

    assert payload["model"] == {
        "state": "ready",
        "ready": True,
        "provider_id": "lmstudio",
        "host": "127.0.0.1:1234",
        "endpoint": "/v1/chat/completions",
        "requested_model": "test-model",
        "reported_model": "test-model",
        "elapsed_seconds": 0.01,
        "failure_kind": None,
        "message": None,
    }



def _cold_cache_server(tmp_path, backend):
    server = (
        chooser.create_companion_chooser_server(
            [
                make_profile(
                    tmp_path,
                    "rowan",
                    "Rowan",
                ),
            ],
            synthesis_backend=backend,
            model_info=(
                chooser.BootstrapModelInfo(
                    host="127.0.0.1:1234",
                    endpoint="/v1/chat/completions",
                    requested_model="test-model",
                )
            ),
            host="127.0.0.1",
            port=0,
        )
    )

    thread = Thread(
        target=server.serve_forever,
        daemon=True,
    )

    thread.start()

    return server, thread


def test_cold_cache_select_self_heals_for_ready_model(
    tmp_path,
):
    # A programmatic select without a prior /api/model/check must
    # not fail on the cold readiness cache when the model is
    # actually ready (the browser page warms the cache on load;
    # scripts do not).
    backend = FakeCreatorSynthesisBackend(ready=True)

    server, thread = _cold_cache_server(tmp_path, backend)

    try:
        payload = post_json(
            server,
            "/api/select",
            {
                "companion_id": "rowan",
            },
        )

        assert payload[
            "selected"
        ][
            "id"
        ] == "rowan"
        assert backend.readiness_calls >= 1
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_selection_fails_closed_when_model_not_ready(
    tmp_path,
):
    # The self-heal probe must not paper over a genuinely
    # unavailable model: select still fails 503, and a warm
    # not-ready cache keeps failing without extra probes.
    backend = FakeCreatorSynthesisBackend(ready=False)

    server, thread = _cold_cache_server(tmp_path, backend)

    try:
        with pytest.raises(
            HTTPError,
        ) as exc_info:
            post_json(
                server,
                "/api/select",
                {
                    "companion_id": "rowan",
                },
            )

        error = exc_info.value

        try:
            assert error.code == 503
        finally:
            error.close()

        # Cache is now warm (not ready); a second select fails
        # without re-probing.
        probes_after_first = backend.readiness_calls

        with pytest.raises(
            HTTPError,
        ) as exc_info:
            post_json(
                server,
                "/api/select",
                {
                    "companion_id": "rowan",
                },
            )

        error = exc_info.value

        try:
            assert error.code == 503
        finally:
            error.close()

        assert backend.readiness_calls == probes_after_first
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)



def test_chooser_page_contains_model_status_panel(
    chooser_server,
):
    with urlopen(
        server_url(
            chooser_server,
            "/",
        ),
        timeout=2,
    ) as response:
        html = (
            response
            .read()
            .decode("utf-8")
        )

    assert "Model status" in html
    assert "model-status-requested" in html
    assert "model-status-loaded" in html
    assert "model-check-button" in html

    # Detail fields are collapsed by default and reachable via the
    # Details toggle (touch) or hover (CSS).
    assert 'id="model-status-details"' in html
    assert "model-details-toggle" in html
    assert 'aria-expanded="false"' in html



def test_chooser_javascript_checks_model_before_actions(
    chooser_server,
):
    with urlopen(
        server_url(
            chooser_server,
            "/chooser.js",
        ),
        timeout=2,
    ) as response:
        javascript = (
            response
            .read()
            .decode("utf-8")
        )

    assert "/api/model/status" in javascript
    assert "/api/model/check" in javascript
    assert "modelReady" in javascript
    assert "updateChooserButtons" in javascript
    assert "initializeModelStatus" in javascript



def test_chooser_main_page_exposes_system_setup(
    chooser_server,
):
    with urlopen(
        server_url(
            chooser_server,
            "/",
        ),
        timeout=2,
    ) as response:
        html = (
            response
            .read()
            .decode("utf-8")
        )

    assert "System Setup" in html
    assert 'href="/settings"' in html



def test_chooser_system_setup_exposes_preflight_only_controls(
    chooser_server,
):
    with urlopen(
        server_url(
            chooser_server,
            "/settings",
        ),
        timeout=2,
    ) as response:
        html = (
            response
            .read()
            .decode("utf-8")
        )

    assert "System Setup" in html
    assert "Model server" in html
    assert "Creator model" in html
    assert "Chat model" in html
    assert "Speech provider" in html

    assert "Memory review" not in html
    assert "Proposed memory" not in html



def test_chooser_preflight_settings_api_exposes_only_infrastructure(
    tmp_path,
):
    from app.application_settings import (
        ApplicationSettingsStore,
    )

    store = ApplicationSettingsStore(
        tmp_path
        / "application-settings.json"
    )

    server = (
        chooser
        .create_companion_chooser_server(
            [],
            application_settings=store,
            host="127.0.0.1",
            port=0,
        )
    )

    thread = Thread(
        target=server.serve_forever,
        daemon=True,
    )

    thread.start()

    try:
        payload = read_json(
            server,
            "/api/settings",
        )

        assert payload["settings"] == {
            "model_provider": None,
            "creator_model": None,
            "creator_compute_resource_id": None,
            "chat_model": None,
            "speech_provider": None,
            "deployment_profile": "auto",
            "remember_last_companion": False,
            "last_companion_id": None,
        }

        saved = post_json(
            server,
            "/api/settings",
            {
                "model_provider": {
                    "provider_id": (
                        "lmstudio"
                    ),
                    "endpoint_url": (
                        "http://models.test:4321"
                    ),
                },
            },
        )

        assert (
            saved["settings"]
            ["model_provider"]
            ["endpoint_url"]
            == "http://models.test:4321"
        )

        request = Request(
            server_url(
                server,
                "/api/settings",
            ),
            data=json.dumps(
                {
                    "microphone_mode": (
                        "push_to_talk"
                    ),
                }
            ).encode("utf-8"),
            headers={
                "Content-Type": (
                    "application/json"
                ),
            },
            method="POST",
        )

        with pytest.raises(
            HTTPError,
        ) as exc_info:
            urlopen(
                request,
                timeout=2,
            )

        error = exc_info.value

        try:
            assert error.code == 409

            body = json.loads(
                error.read()
            )

            assert (
                "Runtime-only"
                in body["error"]
            )
        finally:
            error.close()

        assert (
            store
            .state()
            .microphone_mode
            == "manual"
        )

    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)



def test_chooser_model_discovery_rebuilds_from_saved_server(
    tmp_path,
):
    from app.application_settings import (
        ApplicationSettingsStore,
    )
    from app.model_catalog import (
        AvailableModel,
    )

    store = ApplicationSettingsStore(
        tmp_path
        / "application-settings.json"
    )

    seen = []

    class FakeCatalog:
        def __init__(
            self,
            endpoint_url,
        ):
            self.endpoint_url = (
                endpoint_url
            )

        def list_models(
            self,
        ):
            return (
                AvailableModel(
                    provider_id="lmstudio",
                    endpoint_url=(
                        self.endpoint_url
                    ),
                    model_key="model-a",
                    display_name="Model A",
                    loaded=False,
                    loaded_instance_count=0,
                ),
            )

    def catalog_factory():
        selection = (
            store
            .state()
            .model_provider
        )

        endpoint_url = (
            selection.endpoint_url
            if selection is not None
            else "http://default.test:1234"
        )

        seen.append(
            endpoint_url
        )

        return FakeCatalog(
            endpoint_url
        )

    server = (
        chooser
        .create_companion_chooser_server(
            [],
            application_settings=store,
            model_catalog_factory=(
                catalog_factory
            ),
            host="127.0.0.1",
            port=0,
        )
    )

    thread = Thread(
        target=server.serve_forever,
        daemon=True,
    )

    thread.start()

    try:
        first = read_json(
            server,
            "/api/models",
        )

        assert (
            first["models"][0]
            ["endpoint_url"]
            == "http://default.test:1234"
        )

        post_json(
            server,
            "/api/settings",
            {
                "model_provider": {
                    "provider_id": (
                        "lmstudio"
                    ),
                    "endpoint_url": (
                        "http://saved.test:5678"
                    ),
                },
            },
        )

        second = read_json(
            server,
            "/api/models",
        )

        assert (
            second["models"][0]
            ["endpoint_url"]
            == "http://saved.test:5678"
        )

        assert seen == [
            "http://default.test:1234",
            "http://saved.test:5678",
        ]

    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)



def test_chooser_exposes_speech_provider_discovery_without_memory_routes(
    tmp_path,
):
    from app.application_settings import (
        ApplicationSettingsStore,
    )
    from app.speech_provider_catalog import (
        AvailableSpeechProvider,
    )
    from app.speech_provider_selection import (
        SpeechProviderSelection,
    )

    store = ApplicationSettingsStore(
        tmp_path
        / "application-settings.json"
    )

    class FakeSpeechCatalog:
        def list_providers(
            self,
        ):
            return (
                AvailableSpeechProvider(
                    provider_id="alltalk",
                    display_name="AllTalk",
                    description=(
                        "Local speech server."
                    ),
                    endpoint_required=True,
                    default_selection=(
                        SpeechProviderSelection(
                            provider_id=(
                                "alltalk"
                            ),
                            endpoint_url=(
                                "http://speech.test/"
                                "api/tts-generate"
                            ),
                            config={
                                "host_output_dir": (
                                    "/srv/alltalk/"
                                    "outputs"
                                ),
                            },
                        )
                    ),
                ),
            )

    server = (
        chooser
        .create_companion_chooser_server(
            [],
            application_settings=store,
            speech_provider_catalog=(
                FakeSpeechCatalog()
            ),
            host="127.0.0.1",
            port=0,
        )
    )

    thread = Thread(
        target=server.serve_forever,
        daemon=True,
    )

    thread.start()

    try:
        providers = read_json(
            server,
            "/api/speech/providers",
        )

        assert (
            providers["providers"][0]
            ["provider_id"]
            == "alltalk"
        )

        with pytest.raises(
            HTTPError,
        ) as exc_info:
            urlopen(
                server_url(
                    server,
                    "/api/memory/pending",
                ),
                timeout=2,
            )

        error = exc_info.value

        try:
            assert error.code == 404
        finally:
            error.close()

    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)



def test_system_setup_exposes_deployment_and_hardware_controls(
    tmp_path,
):
    server = (
        chooser
        .create_companion_chooser_server(
            [],
            host="127.0.0.1",
            port=0,
        )
    )

    thread = Thread(
        target=server.serve_forever,
        daemon=True,
    )

    thread.start()

    try:
        with urlopen(
            server_url(
                server,
                "/settings",
            ),
            timeout=2,
        ) as response:
            html = (
                response
                .read()
                .decode("utf-8")
            )

        assert 'id="model-deployment"' in html
        assert 'id="speech-deployment"' in html
        assert "This machine" in html
        assert "Another machine" in html
        assert "Local hardware" in html
        assert 'id="refresh-hardware"' in html

    finally:
        server.shutdown()
        server.server_close()
        thread.join(
            timeout=2
        )



def test_chooser_preflight_hardware_api_uses_injected_local_snapshot(
    tmp_path,
):
    from app.compute_resources import (
        ComputeResourceSnapshot,
        DetectedAccelerator,
        SystemMemorySnapshot,
    )
    from app.resource_fitment import (
        LocalHardwareSnapshot,
    )

    calls = []

    def hardware_snapshot():
        calls.append(
            True
        )

        return LocalHardwareSnapshot(
            system_memory=(
                SystemMemorySnapshot(
                    total_ram_bytes=(
                        32
                        * 1024
                        * 1024
                        * 1024
                    ),
                    available_ram_bytes=(
                        24
                        * 1024
                        * 1024
                        * 1024
                    ),
                )
            ),
            detected_accelerators=(
                DetectedAccelerator(
                    backend="nvidia",
                    pci_address=(
                        "0000:01:00.0"
                    ),
                    display_name=(
                        "NVIDIA GPU 0x28b8"
                    ),
                    vendor_id="0x10de",
                    device_id="0x28b8",
                    driver="nvidia",
                ),
            ),
            accelerators=(
                ComputeResourceSnapshot(
                    resource_id=(
                        "nvidia:GPU-test"
                    ),
                    display_name=(
                        "Example GPU"
                    ),
                    total_vram_bytes=(
                        8
                        * 1024
                        * 1024
                        * 1024
                    ),
                    used_vram_bytes=(
                        3
                        * 1024
                        * 1024
                        * 1024
                    ),
                    free_vram_bytes=(
                        5
                        * 1024
                        * 1024
                        * 1024
                    ),
                ),
            ),
        )

    server = (
        chooser
        .create_companion_chooser_server(
            [],
            hardware_snapshot_factory=(
                hardware_snapshot
            ),
            host="127.0.0.1",
            port=0,
        )
    )

    thread = Thread(
        target=server.serve_forever,
        daemon=True,
    )

    thread.start()

    try:
        payload = read_json(
            server,
            "/api/system/hardware",
        )

        assert calls == [
            True
        ]

        assert payload == {
            "hardware": {
                "system_memory": {
                    "total_ram_bytes": (
                        32
                        * 1024
                        * 1024
                        * 1024
                    ),
                    "available_ram_bytes": (
                        24
                        * 1024
                        * 1024
                        * 1024
                    ),
                },
                "detected_accelerators": [
                    {
                        "backend": "nvidia",
                        "pci_address": (
                            "0000:01:00.0"
                        ),
                        "display_name": (
                            "NVIDIA GPU 0x28b8"
                        ),
                        "vendor_id": "0x10de",
                        "device_id": "0x28b8",
                        "driver": "nvidia",
                    },
                ],
                "accelerators": [
                    {
                        "backend": "nvidia",
                        "resource_id": (
                            "nvidia:GPU-test"
                        ),
                        "display_name": (
                            "Example GPU"
                        ),
                        "total_vram_bytes": (
                            8
                            * 1024
                            * 1024
                            * 1024
                        ),
                        "used_vram_bytes": (
                            3
                            * 1024
                            * 1024
                            * 1024
                        ),
                        "free_vram_bytes": (
                            5
                            * 1024
                            * 1024
                            * 1024
                        ),
                    },
                ],
            },
        }

    finally:
        server.shutdown()
        server.server_close()
        thread.join(
            timeout=2
        )



def test_chooser_preflight_hardware_api_fails_closed_without_factory(
    tmp_path,
):
    server = (
        chooser
        .create_companion_chooser_server(
            [],
            host="127.0.0.1",
            port=0,
        )
    )

    thread = Thread(
        target=server.serve_forever,
        daemon=True,
    )

    thread.start()

    try:
        with pytest.raises(
            HTTPError,
        ) as exc_info:
            urlopen(
                server_url(
                    server,
                    "/api/system/hardware",
                ),
                timeout=2,
            )

        error = exc_info.value

        try:
            assert error.code == 503

            body = json.loads(
                error.read()
                .decode("utf-8")
            )

            assert (
                "telemetry"
                in body["error"].lower()
            )

        finally:
            error.close()

    finally:
        server.shutdown()
        server.server_close()
        thread.join(
            timeout=2
        )



def test_system_setup_recommendations_use_declared_topology_and_hardware(
    tmp_path,
):
    from app.application_settings import (
        ApplicationSettingsStore,
    )
    from app.builtin_speech_provider_catalog import (
        BuiltinSpeechProviderCatalog,
    )
    from app.compute_resources import (
        ComputeResourceSnapshot,
        SystemMemorySnapshot,
    )
    from app.resource_fitment import (
        LocalHardwareSnapshot,
    )
    from app.speech_workload_state import (
        NOT_RESIDENT,
        SpeechWorkloadState,
    )

    gib = (
        1024
        * 1024
        * 1024
    )

    store = ApplicationSettingsStore(
        tmp_path
        / "application-settings.json"
    )

    store.update(
        model_provider={
            "provider_id": "lmstudio",
            "deployment": "local",
            "endpoint_url": (
                "http://127.0.0.1:1234"
            ),
        },
        speech_provider={
            "provider_id": "qwen",
            "deployment": "local",
            "endpoint_url": (
                "http://127.0.0.1:9000/"
                "api/synthesize"
            ),
        },
    )

    def hardware_snapshot():
        return LocalHardwareSnapshot(
            system_memory=(
                SystemMemorySnapshot(
                    total_ram_bytes=(
                        32 * gib
                    ),
                    available_ram_bytes=(
                        24 * gib
                    ),
                )
            ),
            accelerators=(
                ComputeResourceSnapshot(
                    resource_id=(
                        "nvidia:GPU-test"
                    ),
                    display_name=(
                        "Example GPU"
                    ),
                    total_vram_bytes=(
                        8 * gib
                    ),
                    used_vram_bytes=(
                        4 * gib
                    ),
                    free_vram_bytes=(
                        4 * gib
                    ),
                ),
            ),
        )

    resolver_calls = []

    class FakeSpeechStateResolver:
        def inspect(
            self,
            selection,
            descriptor,
        ):
            assert (
                selection.provider_id
                == "qwen"
            )

            return SpeechWorkloadState(
                workload_id=(
                    descriptor
                    .runtime_fitment
                    .workload_id
                ),
                residency=NOT_RESIDENT,
            )

    def speech_state_resolver(
        provider_id,
    ):
        resolver_calls.append(
            provider_id
        )

        return (
            FakeSpeechStateResolver()
        )

    server = (
        chooser
        .create_companion_chooser_server(
            [],
            application_settings=store,
            speech_provider_catalog=(
                BuiltinSpeechProviderCatalog()
            ),
            speech_workload_state_resolver=(
                speech_state_resolver
            ),
            hardware_snapshot_factory=(
                hardware_snapshot
            ),
            host="127.0.0.1",
            port=0,
        )
    )

    thread = Thread(
        target=server.serve_forever,
        daemon=True,
    )

    thread.start()

    try:
        payload = read_json(
            server,
            "/api/system/recommendations",
        )

        values = {
            item["component_id"]: item
            for item
            in payload[
                "recommendations"
            ]
        }

        model = values[
            "model_provider"
        ]

        assert (
            model[
                "status"
            ]
            == "fitment_available"
        )

        assert (
            model[
                "fitment_results"
            ]
            == []
        )

        assert (
            "no Creator or Chat"
            in model[
                "message"
            ]
        )

        speech = values[
            "speech_provider"
        ]

        assert (
            speech["status"]
            == "fitment_available"
        )

        assert (
            speech[
                "fitment_results"
            ][0][
                "classification"
            ]
            == (
                "capacity_fit_headroom_low"
            )
        )

        assert (
            speech[
                "fitment_results"
            ][0][
                "available_memory_bytes"
            ]
            == 4 * gib
        )

        assert any(
            "CPU"
            in note
            for note
            in speech["notes"]
        )

        runtime = values[
            "companion_runtime"
        ]

        assert (
            runtime["status"]
            == "fitment_available"
        )

        assert (
            runtime[
                "fitment_results"
            ][0][
                "classification"
            ]
            == (
                "capacity_fit_headroom_low"
            )
        )

        assert (
            runtime[
                "fitment_results"
            ][0][
                "workload_id"
            ]
            == (
                "phase:companion_runtime"
            )
        )

        assert resolver_calls == [
            "qwen",
        ]

    finally:
        server.shutdown()
        server.server_close()
        thread.join(
            timeout=2
        )



def test_system_setup_contains_performance_suggestions_panel(
    tmp_path,
):
    server = (
        chooser
        .create_companion_chooser_server(
            [],
            host="127.0.0.1",
            port=0,
        )
    )

    thread = Thread(
        target=server.serve_forever,
        daemon=True,
    )

    thread.start()

    try:
        with urlopen(
            server_url(
                server,
                "/settings",
            ),
            timeout=2,
        ) as response:
            html = (
                response
                .read()
                .decode("utf-8")
            )

        assert (
            "Performance suggestions"
            in html
        )

        assert (
            'id="performance-recommendations"'
            in html
        )

        assert (
            'id="refresh-recommendations"'
            in html
        )

    finally:
        server.shutdown()
        server.server_close()
        thread.join(
            timeout=2
        )



def test_system_setup_recommendations_estimate_unloaded_local_model(
    tmp_path,
):
    from app.application_settings import (
        ApplicationSettingsStore,
    )
    from app.compute_resources import (
        ComputeResourceSnapshot,
    )
    from app.model_catalog import (
        AvailableModel,
    )
    from app.model_workload_estimator import (
        ModelWorkloadEstimate,
    )
    from app.resource_fitment import (
        LocalHardwareSnapshot,
    )

    gib = 1024 * 1024 * 1024

    store = ApplicationSettingsStore(
        tmp_path
        / "application-settings.json"
    )

    store.update(
        model_provider={
            "provider_id": "lmstudio",
            "deployment": "local",
            "endpoint_url": (
                "http://models.test:1234"
            ),
        },
        creator_model={
            "provider_id": "lmstudio",
            "endpoint_url": (
                "http://models.test:1234"
            ),
            "model_key": "model-a",
        },
    )

    catalog_calls = []
    resolver_calls = []
    estimate_calls = []

    class FakeCatalog:
        def list_models(
            self,
        ):
            return (
                AvailableModel(
                    provider_id="lmstudio",
                    endpoint_url=(
                        "http://models.test:1234"
                    ),
                    model_key="model-a",
                    display_name="Model A",
                    loaded=False,
                    loaded_instance_count=0,
                ),
            )

    def catalog_factory():
        catalog_calls.append(
            True
        )

        return FakeCatalog()

    class FakeEstimator:
        def estimate(
            self,
            selection,
        ):
            estimate_calls.append(
                selection.model_key
            )

            return ModelWorkloadEstimate(
                provider_id="lmstudio",
                endpoint_url=(
                    "http://models.test:1234"
                ),
                model_key="model-a",
                provider_resource_id=(
                    "provider/model-a"
                ),
                estimated_accelerator_memory_bytes=(
                    2 * gib
                ),
                estimated_total_memory_bytes=(
                    3 * gib
                ),
                source="fake-provider",
            )

    def resolver(
        provider_id,
    ):
        resolver_calls.append(
            provider_id
        )

        return FakeEstimator()

    def hardware_snapshot():
        return LocalHardwareSnapshot(
            accelerators=(
                ComputeResourceSnapshot(
                    resource_id=(
                        "nvidia:GPU-test"
                    ),
                    display_name="Example GPU",
                    total_vram_bytes=(
                        8 * gib
                    ),
                    used_vram_bytes=(
                        3 * gib
                    ),
                    free_vram_bytes=(
                        5 * gib
                    ),
                ),
            ),
        )

    server = (
        chooser
        .create_companion_chooser_server(
            [],
            application_settings=store,
            model_catalog_factory=(
                catalog_factory
            ),
            model_workload_estimator_resolver=(
                resolver
            ),
            hardware_snapshot_factory=(
                hardware_snapshot
            ),
            host="127.0.0.1",
            port=0,
        )
    )

    thread = Thread(
        target=server.serve_forever,
        daemon=True,
    )

    thread.start()

    try:
        payload = read_json(
            server,
            "/api/system/recommendations",
        )

        model = next(
            item
            for item
            in payload[
                "recommendations"
            ]
            if (
                item[
                    "component_id"
                ]
                == "model_provider"
            )
        )

        assert (
            model["status"]
            == "fitment_available"
        )

        assert (
            model[
                "fitment_results"
            ][0][
                "classification"
            ]
            == "fits_now"
        )

        assert (
            model[
                "fitment_results"
            ][0][
                "required_memory_bytes"
            ]
            == 2 * gib
        )

        assert (
            model[
                "fitment_results"
            ][0][
                "safety_margin_bytes"
            ]
            == 0
        )

        assert catalog_calls == [
            True,
        ]

        assert resolver_calls == [
            "lmstudio",
        ]

        assert estimate_calls == [
            "model-a",
        ]

    finally:
        server.shutdown()
        server.server_close()
        thread.join(
            timeout=2
        )



def test_remote_model_recommendations_do_not_invoke_local_estimator_dependencies(
    tmp_path,
):
    from app.application_settings import (
        ApplicationSettingsStore,
    )
    from app.resource_fitment import (
        LocalHardwareSnapshot,
    )

    store = ApplicationSettingsStore(
        tmp_path
        / "application-settings.json"
    )

    store.update(
        model_provider={
            "provider_id": "lmstudio",
            "deployment": "remote",
            "endpoint_url": (
                "http://models.test:1234"
            ),
        },
        creator_model={
            "provider_id": "lmstudio",
            "endpoint_url": (
                "http://models.test:1234"
            ),
            "model_key": "model-a",
        },
    )

    def forbidden_catalog():
        raise AssertionError(
            "remote recommendation must not "
            "query local model discovery"
        )

    def forbidden_resolver(
        _provider_id,
    ):
        raise AssertionError(
            "remote recommendation must not "
            "resolve a local estimator"
        )

    server = (
        chooser
        .create_companion_chooser_server(
            [],
            application_settings=store,
            model_catalog_factory=(
                forbidden_catalog
            ),
            model_workload_estimator_resolver=(
                forbidden_resolver
            ),
            hardware_snapshot_factory=(
                lambda: LocalHardwareSnapshot()
            ),
            host="127.0.0.1",
            port=0,
        )
    )

    thread = Thread(
        target=server.serve_forever,
        daemon=True,
    )

    thread.start()

    try:
        payload = read_json(
            server,
            "/api/system/recommendations",
        )

        model = next(
            item
            for item
            in payload[
                "recommendations"
            ]
            if (
                item[
                    "component_id"
                ]
                == "model_provider"
            )
        )

        assert (
            model["status"]
            == "remote_not_evaluated"
        )

        assert (
            model[
                "fitment_results"
            ]
            == []
        )

    finally:
        server.shutdown()
        server.server_close()
        thread.join(
            timeout=2
        )



def test_model_recommendation_dependency_failure_degrades_to_profile_unavailable(
    tmp_path,
):
    from app.application_settings import (
        ApplicationSettingsStore,
    )
    from app.model_catalog import (
        ModelCatalogUnavailable,
    )
    from app.resource_fitment import (
        LocalHardwareSnapshot,
    )

    store = ApplicationSettingsStore(
        tmp_path
        / "application-settings.json"
    )

    store.update(
        model_provider={
            "provider_id": "lmstudio",
            "deployment": "local",
            "endpoint_url": (
                "http://models.test:1234"
            ),
        },
        creator_model={
            "provider_id": "lmstudio",
            "endpoint_url": (
                "http://models.test:1234"
            ),
            "model_key": "model-a",
        },
    )

    class FailedCatalog:
        def list_models(
            self,
        ):
            raise ModelCatalogUnavailable(
                "provider discovery offline"
            )

    server = (
        chooser
        .create_companion_chooser_server(
            [],
            application_settings=store,
            model_catalog_factory=(
                lambda: FailedCatalog()
            ),
            model_workload_estimator_resolver=(
                lambda _provider_id: (
                    object()
                )
            ),
            hardware_snapshot_factory=(
                lambda: LocalHardwareSnapshot()
            ),
            host="127.0.0.1",
            port=0,
        )
    )

    thread = Thread(
        target=server.serve_forever,
        daemon=True,
    )

    thread.start()

    try:
        payload = read_json(
            server,
            "/api/system/recommendations",
        )

        model = next(
            item
            for item
            in payload[
                "recommendations"
            ]
            if (
                item[
                    "component_id"
                ]
                == "model_provider"
            )
        )

        assert (
            model["status"]
            == "local_profile_unavailable"
        )

        assert (
            "will not guess"
            in model["message"]
        )

    finally:
        server.shutdown()
        server.server_close()
        thread.join(
            timeout=2
        )



def test_leaving_design_subflow_clears_generation_state(
    tmp_path,
):
    capability = (
        FakeBrowserVoiceDesignCapability()
    )

    server, thread, _store = (
        create_voice_design_route_server(
            tmp_path,
            generator=capability,
            candidate_source=capability,
        )
    )

    try:
        complete_browser_creator_to_review(
            server
        )

        post_json(
            server,
            "/api/creator/review/accept",
            {},
        )

        post_json(
            server,
            "/api/creator/voice-setup/flow",
            {
                "flow": "design",
            },
        )

        creator_state = (
            server
            .chooser_state
            .creator_state()
        )

        # Simulate an in-flight batch, then leave the subflow.
        creator_state.begin_voice_design_generation(4)

        payload = read_json(
            server,
            "/api/creator/state",
        )

        assert (
            payload["creator"]["voice_setup"]["generation"]
            ["status"]
            == "generating"
        )

        post_json(
            server,
            "/api/creator/voice-setup/flow",
            {
                "flow": None,
            },
        )

        payload = read_json(
            server,
            "/api/creator/state",
        )

        assert (
            payload["creator"]["voice_setup"]["generation"]
            is None
        )

    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)



def test_speech_status_reports_not_configured(
    tmp_path,
):
    from app.application_settings import (
        ApplicationSettingsStore,
    )

    store = ApplicationSettingsStore(
        tmp_path
        / "application-settings.json"
    )

    server = (
        chooser
        .create_companion_chooser_server(
            [],
            application_settings=store,
            host="127.0.0.1",
            port=0,
        )
    )

    thread = Thread(
        target=server.serve_forever,
        daemon=True,
    )

    thread.start()

    try:
        payload = read_json(
            server,
            "/api/speech/status",
        )

        assert (
            payload[
                "speech"
            ][
                "status"
            ]
            == "not_configured"
        )

    finally:
        server.shutdown()
        server.server_close()
        thread.join(
            timeout=2
        )



def test_speech_status_checks_remote_qwen_provider(
    tmp_path,
):
    from app.application_settings import (
        ApplicationSettingsStore,
    )
    from app.qwen_speech_workload_state import (
        QwenSpeechProviderStatus,
    )

    store = ApplicationSettingsStore(
        tmp_path
        / "application-settings.json"
    )

    store.update(
        speech_provider={
            "provider_id": "qwen",
            "deployment": "remote",
            "endpoint_url": (
                "http://speech.example:9000/"
                "api/synthesize"
            ),
            "config": {
                "runtime": {
                    "model": "qwen-model",
                    "attention": "sdpa",
                },
            },
        }
    )

    resolver_calls = []

    class FakeResolver:
        def inspect_status(
            self,
            selection,
        ):
            assert (
                selection.deployment
                == "remote"
            )

            return QwenSpeechProviderStatus(
                status="ready",
                endpoint_url=(
                    selection.endpoint_url
                ),
                configured_model=(
                    "qwen-model"
                ),
                reported_model=(
                    "qwen-model"
                ),
                configured_attention=(
                    "sdpa"
                ),
                reported_attention=(
                    "sdpa"
                ),
                resource_id=(
                    "nvidia:GPU-remote"
                ),
                notes=(
                    "Remote Qwen is ready.",
                ),
            )

    def resolver_factory(
        provider_id,
    ):
        resolver_calls.append(
            provider_id
        )

        return FakeResolver()

    server = (
        chooser
        .create_companion_chooser_server(
            [],
            application_settings=store,
            speech_workload_state_resolver=(
                resolver_factory
            ),
            host="127.0.0.1",
            port=0,
        )
    )

    thread = Thread(
        target=server.serve_forever,
        daemon=True,
    )

    thread.start()

    try:
        payload = read_json(
            server,
            "/api/speech/status",
        )

        speech = payload[
            "speech"
        ]

        assert (
            speech["status"]
            == "ready"
        )

        assert (
            speech["endpoint_url"]
            == (
                "http://speech.example:9000/"
                "api/synthesize"
            )
        )

        assert (
            speech["resource_id"]
            == "nvidia:GPU-remote"
        )

        assert resolver_calls == [
            "qwen",
        ]

    finally:
        server.shutdown()
        server.server_close()
        thread.join(
            timeout=2
        )


# ---- Creator Model settings rebind (increment 4) ----


def _rebind_store(tmp_path):
    from app.application_settings import ApplicationSettingsStore

    return ApplicationSettingsStore(
        tmp_path / "application-settings.json"
    )


def test_rebind_model_target_updates_status_without_restart(tmp_path):
    store = _rebind_store(tmp_path)
    info_a = chooser.BootstrapModelInfo(
        host="models.test:4321",
        endpoint="/v1",
        requested_model="model-a",
    )
    factory_calls = []

    def factory():
        factory_calls.append(1)
        return (
            chooser.BootstrapModelInfo(
                host="models.test:4321",
                endpoint="/v1",
                requested_model="model-b",
            ),
            FakeCreatorSynthesisBackend(),
            None,
        )

    server = chooser.create_companion_chooser_server(
        [],
        synthesis_backend=FakeCreatorSynthesisBackend(),
        model_info=info_a,
        model_target_factory=factory,
        application_settings=store,
        host="127.0.0.1",
        port=0,
    )
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        status = read_json(server, "/api/model/status")["model"]
        assert status["requested_model"] == "model-a"

        post_json(
            server,
            "/api/settings",
            {
                "model_provider": {
                    "provider_id": "lmstudio",
                    "endpoint_url": "http://models.test:4321",
                },
            },
        )

        assert factory_calls == [1]
        status = read_json(server, "/api/model/status")["model"]
        assert status["requested_model"] == "model-b"
        # A changed target invalidates any prior readiness verdict.
        assert status["state"] == "unchecked"
        assert status["ready"] is False
    finally:
        server.shutdown()
        server.server_close()


def test_rebind_keeps_readiness_when_target_unchanged(tmp_path):
    store = _rebind_store(tmp_path)
    info = chooser.BootstrapModelInfo(
        host="models.test:4321",
        endpoint="/v1",
        requested_model="model-a",
    )
    backend = FakeCreatorSynthesisBackend()

    def factory():
        return (
            chooser.BootstrapModelInfo(
                host="models.test:4321",
                endpoint="/v1",
                requested_model="model-a",
            ),
            backend,
            None,
        )

    server = chooser.create_companion_chooser_server(
        [],
        synthesis_backend=backend,
        model_info=info,
        model_target_factory=factory,
        application_settings=store,
        host="127.0.0.1",
        port=0,
    )
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        checked = post_json(server, "/api/model/check", {})
        assert checked["model"]["ready"] is True

        post_json(
            server,
            "/api/settings",
            {"speech_provider": None},
        )

        status = read_json(server, "/api/model/status")["model"]
        # Same target: the earlier readiness verdict must survive.
        assert status["state"] == "ready"
        assert status["ready"] is True
    finally:
        server.shutdown()
        server.server_close()


def test_rebind_surfaces_factory_failure_in_status(tmp_path):
    store = _rebind_store(tmp_path)
    info = chooser.BootstrapModelInfo(
        host="models.test:4321",
        endpoint="/v1",
        requested_model="model-a",
    )

    def factory():
        raise ValueError("creator model selection is invalid")

    server = chooser.create_companion_chooser_server(
        [],
        synthesis_backend=FakeCreatorSynthesisBackend(),
        model_info=info,
        model_target_factory=factory,
        application_settings=store,
        host="127.0.0.1",
        port=0,
    )
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        post_json(
            server,
            "/api/settings",
            {
                "model_provider": {
                    "provider_id": "lmstudio",
                    "endpoint_url": "http://models.test:4321",
                },
            },
        )
        status = read_json(server, "/api/model/status")["model"]
        assert status["state"] == "unavailable"
        assert status["ready"] is False
        assert "creator model selection is invalid" in status["message"]
    finally:
        server.shutdown()
        server.server_close()


def test_rebind_absent_factory_is_noop(tmp_path):
    store = _rebind_store(tmp_path)
    info = chooser.BootstrapModelInfo(
        host="models.test:4321",
        endpoint="/v1",
        requested_model="model-a",
    )
    server = chooser.create_companion_chooser_server(
        [],
        synthesis_backend=FakeCreatorSynthesisBackend(),
        model_info=info,
        application_settings=store,
        host="127.0.0.1",
        port=0,
    )
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        post_json(
            server,
            "/api/settings",
            {
                "model_provider": {
                    "provider_id": "lmstudio",
                    "endpoint_url": "http://models.test:4321",
                },
            },
        )
        status = read_json(server, "/api/model/status")["model"]
        # No factory wired: the startup binding is untouched.
        assert status["requested_model"] == "model-a"
    finally:
        server.shutdown()
        server.server_close()


# ---- settings POST error paths answer 400 (increment 4) ----


def _post_expect_error(server, path, raw_body):
    request = Request(
        server_url(server, path),
        data=raw_body.encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=2) as response:
            raise AssertionError(
                f"expected an error response, got {response.status}"
            )
    except HTTPError as error:
        return error.code, json.loads(error.read())


def _settings_error_server(tmp_path):
    from app.application_settings import ApplicationSettingsStore

    server = chooser.create_companion_chooser_server(
        [],
        application_settings=ApplicationSettingsStore(
            tmp_path / "application-settings.json"
        ),
        host="127.0.0.1",
        port=0,
    )
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server


def test_settings_post_empty_object_answers_400(tmp_path):
    server = _settings_error_server(tmp_path)
    try:
        status, body = _post_expect_error(
            server, "/api/settings", "{}"
        )
        assert status == 400
        assert "No application setting" in body["error"]
    finally:
        server.shutdown()
        server.server_close()


def test_settings_post_non_object_answers_400(tmp_path):
    server = _settings_error_server(tmp_path)
    try:
        status, body = _post_expect_error(
            server, "/api/settings", '"not-an-object"'
        )
        assert status == 400
        assert body["error"] == "JSON body must be an object"
    finally:
        server.shutdown()
        server.server_close()


def test_settings_post_malformed_json_answers_400(tmp_path):
    server = _settings_error_server(tmp_path)
    try:
        status, body = _post_expect_error(
            server, "/api/settings", "{not json"
        )
        assert status == 400
        assert "error" in body
    finally:
        server.shutdown()
        server.server_close()
