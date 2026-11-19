import ast
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

import run_web
from app.companion import CompanionProfile


def profile(
    companion_id="rowan",
):
    return CompanionProfile(
        id=companion_id,
        display_name=companion_id.title(),
        definition_dir=Path(
            f"/definitions/{companion_id}"
        ),
        data_dir=Path(
            f"/data/{companion_id}"
        ),
    )


def test_run_web_has_no_top_level_active_runtime_imports():
    source = Path(
        run_web.__file__
    ).read_text(
        encoding="utf-8"
    )

    tree = ast.parse(
        source
    )

    top_level_modules = set()

    for node in tree.body:
        if isinstance(
            node,
            ast.Import,
        ):
            top_level_modules.update(
                alias.name
                for alias in node.names
            )

        elif isinstance(
            node,
            ast.ImportFrom,
        ):
            if node.module:
                top_level_modules.add(
                    node.module
                )

    assert "app.config" not in top_level_modules
    assert "app.memory" not in top_level_modules
    assert "app.web_server" not in top_level_modules


def test_runtime_activation_happens_before_runtime_imports(
    monkeypatch,
):
    companion = profile("ember")

    events = []

    fake_memory = SimpleNamespace(
        init_memory=lambda: events.append(
            (
                "init_memory",
                os.environ.get(
                    "COMPANION_ACTIVE_ID"
                ),
            )
        )
    )

    expected_server = object()
    fake_web_server = SimpleNamespace(
        create_server=lambda **kwargs: (
            events.append(
                (
                    "create_server",
                    os.environ.get(
                        "COMPANION_ACTIVE_ID"
                    ),
                    kwargs,
                )
            )
            or expected_server
        )
    )

    def fake_import_module(name):
        events.append(
            (
                "import",
                name,
                os.environ.get(
                    "COMPANION_ACTIVE_ID"
                ),
            )
        )

        if name == "app.memory":
            return fake_memory

        if name == "app.web_server":
            return fake_web_server

        raise AssertionError(
            f"Unexpected import: {name}"
        )

    # Use monkeypatch.setenv rather than delenv here so pytest
    # records the previous environment state and restores it after
    # _create_runtime_server() overwrites the value.
    monkeypatch.setenv(
        "COMPANION_ACTIVE_ID",
        "before-test",
    )

    monkeypatch.setattr(
        run_web.importlib,
        "import_module",
        fake_import_module,
    )

    server = (
        run_web._create_runtime_server(
            companion,
            host="127.0.0.1",
            port=8765,
        )
    )

    assert server is expected_server

    assert events == [
        (
            "import",
            "app.memory",
            "ember",
        ),
        (
            "import",
            "app.web_server",
            "ember",
        ),
        (
            "init_memory",
            "ember",
        ),
        (
            "create_server",
            "ember",
            {
                "host": "127.0.0.1",
                "port": 8765,
            },
        ),
    ]


def test_runtime_activation_overwrites_legacy_environment(
    monkeypatch,
):
    companion = profile("rowan")

    monkeypatch.setenv(
        "COMPANION_ACTIVE_ID",
        "old-companion",
    )

    fake_memory = SimpleNamespace(
        init_memory=lambda: None,
    )

    fake_web_server = SimpleNamespace(
        create_server=lambda **kwargs: object(),
    )

    def fake_import_module(name):
        if name == "app.memory":
            return fake_memory

        if name == "app.web_server":
            return fake_web_server

        raise AssertionError(
            f"Unexpected import: {name}"
        )

    monkeypatch.setattr(
        run_web.importlib,
        "import_module",
        fake_import_module,
    )

    run_web._create_runtime_server(
        companion,
        host="127.0.0.1",
        port=8765,
    )

    assert (
        os.environ[
            "COMPANION_ACTIVE_ID"
        ]
        == "rowan"
    )


def test_creator_synthesis_backend_uses_bootstrap_defaults(
    monkeypatch,
):
    monkeypatch.setattr(
        run_web,
        "APPLICATION_SETTINGS",
        SimpleNamespace(
            state=lambda: SimpleNamespace(
                creator_model=None,
            ),
        ),
    )

    monkeypatch.delenv(
        "COMPANION_CREATOR_SYNTHESIS_URL",
        raising=False,
    )

    monkeypatch.delenv(
        "COMPANION_CREATOR_SYNTHESIS_MODEL",
        raising=False,
    )

    backend = (
        run_web
        ._create_creator_synthesis_backend()
    )

    assert backend.endpoint_url == (
        "http://127.0.0.1:1234/v1/chat/completions"
    )

    assert backend.model == (
        "hermes-3-llama-3.1-8b"
    )

    assert backend.extra_request_fields == {
        "chat_template_kwargs": {
            "enable_thinking": False,
        },
        "reasoning_effort": "none",
    }


def test_creator_synthesis_backend_accepts_environment_overrides(
    monkeypatch,
):
    monkeypatch.setattr(
        run_web,
        "APPLICATION_SETTINGS",
        SimpleNamespace(
            state=lambda: SimpleNamespace(
                creator_model=None,
            ),
        ),
    )

    monkeypatch.setenv(
        "COMPANION_CREATOR_SYNTHESIS_URL",
        "http://creator.test/v1/chat/completions",
    )

    monkeypatch.setenv(
        "COMPANION_CREATOR_SYNTHESIS_MODEL",
        "creator-model",
    )

    backend = (
        run_web
        ._create_creator_synthesis_backend()
    )

    assert backend.endpoint_url == (
        "http://creator.test/v1/chat/completions"
    )

    assert backend.model == "creator-model"


def test_creator_ready_greeting_generator_uses_bootstrap_defaults(
    monkeypatch,
):
    monkeypatch.setattr(
        run_web,
        "APPLICATION_SETTINGS",
        SimpleNamespace(
            state=lambda: SimpleNamespace(
                creator_model=None,
            ),
        ),
    )

    monkeypatch.delenv(
        "COMPANION_CREATOR_SYNTHESIS_URL",
        raising=False,
    )

    monkeypatch.delenv(
        "COMPANION_CREATOR_SYNTHESIS_MODEL",
        raising=False,
    )

    generator = (
        run_web
        ._create_creator_ready_greeting_generator()
    )

    assert isinstance(
        generator,
        run_web
        .OpenAICompatibleReadyGreetingGenerator,
    )

    assert generator.endpoint_url == (
        "http://127.0.0.1:1234/"
        "v1/chat/completions"
    )

    assert generator.model == (
        "hermes-3-llama-3.1-8b"
    )

    assert generator.extra_request_fields == {
        "chat_template_kwargs": {
            "enable_thinking": False,
        },
        "reasoning_effort": "none",
    }


def test_creator_ready_greeting_generator_accepts_environment_overrides(
    monkeypatch,
):
    monkeypatch.setattr(
        run_web,
        "APPLICATION_SETTINGS",
        SimpleNamespace(
            state=lambda: SimpleNamespace(
                creator_model=None,
            ),
        ),
    )

    monkeypatch.setenv(
        "COMPANION_CREATOR_SYNTHESIS_URL",
        (
            "http://creator.test/"
            "v1/chat/completions"
        ),
    )

    monkeypatch.setenv(
        "COMPANION_CREATOR_SYNTHESIS_MODEL",
        "creator-model",
    )

    generator = (
        run_web
        ._create_creator_ready_greeting_generator()
    )

    assert generator.endpoint_url == (
        "http://creator.test/"
        "v1/chat/completions"
    )

    assert (
        generator.model
        == "creator-model"
    )


def test_web_chooser_receives_creator_synthesis_backend(
    monkeypatch,
):
    # This test pins the stdlib chooser factory to capture its kwargs.
    # The kwargs block is shared with the FastAPI branch in
    # _choose_companion, so the wiring proof holds for both impls; pin
    # the stdlib path explicitly now that fastapi is the default.
    monkeypatch.setenv("COMPANION_WEB_IMPL", "stdlib")

    companion = profile(
        "ember"
    )

    synthesis_backend = SimpleNamespace(
        endpoint_url=(
            "http://127.0.0.1:1234/"
            "v1/chat/completions"
        ),
        model="creator-model",
    )

    monkeypatch.setattr(
        run_web,
        "_create_creator_synthesis_backend",
        lambda: synthesis_backend,
    )

    ready_greeting_generator = object()

    monkeypatch.setattr(
        run_web,
        "_create_creator_ready_greeting_generator",
        lambda: ready_greeting_generator,
    )

    resource_lifecycle = object()

    monkeypatch.setattr(
        run_web,
        "_create_creator_resource_lifecycle",
        lambda: resource_lifecycle,
    )

    voice_design_generator = object()

    monkeypatch.setattr(
        run_web,
        "_create_creator_voice_design_generator",
        lambda **_kwargs: (
            voice_design_generator
        ),
    )

    voice_delivery_provisioner = object()

    monkeypatch.setattr(
        run_web,
        "_create_creator_voice_delivery_provisioner",
        lambda: (
            voice_delivery_provisioner
        ),
    )

    captured = {}

    class FakeChooserState:
        def wait_for_selection(
            self,
            timeout=None,
        ):
            return companion

    class FakeServer:
        server_port = 43210
        chooser_state = FakeChooserState()

        def serve_forever(
            self,
        ):
            return

        def shutdown(
            self,
        ):
            return

        def server_close(
            self,
        ):
            return

    def fake_create_server(
        companions,
        **kwargs,
    ):
        captured[
            "companions"
        ] = companions

        captured.update(
            kwargs
        )

        return FakeServer()

    monkeypatch.setattr(
        run_web,
        "create_companion_chooser_server",
        fake_create_server,
    )

    selected, port = (
        run_web._choose_companion(
            [companion],
            host="127.0.0.1",
            port=0,
        )
    )

    assert selected is companion
    assert port == 43210

    assert captured[
        "synthesis_backend"
    ] is synthesis_backend

    assert captured[
        "creator_ready_greeting_generator"
    ] is ready_greeting_generator

    assert captured[
        "creator_resource_lifecycle"
    ] is resource_lifecycle

    assert isinstance(
        captured[
            "draft_store"
        ],
        run_web.CreatorDraftStore,
    )

    candidate_source = captured[
        "creator_voice_candidate_source"
    ]

    assert isinstance(
        candidate_source,
        run_web.StoredCreatorVoiceCandidateAccess,
    )

    assert (
        captured[
            "creator_voice_auditioner"
        ]
        is candidate_source
    )

    assert (
        candidate_source
        .candidate_store
        .draft_store
        is captured[
            "draft_store"
        ]
    )

    assert (
        captured[
            "creator_voice_design_generator"
        ]
        is voice_design_generator
    )

    canonical_stager = captured[
        "creator_voice_canonical_asset_stager"
    ]

    assert isinstance(
        canonical_stager,
        run_web.StoredCreatorVoiceCanonicalAssetStager,
    )

    assert (
        captured[
            "creator_voice_canonical_asset_source"
        ]
        is canonical_stager
    )

    assert (
        captured[
            "creator_voice_delivery_provisioner"
        ]
        is voice_delivery_provisioner
    )

    model_info = captured[
        "model_info"
    ]

    assert model_info.host == (
        "127.0.0.1:1234"
    )

    assert model_info.endpoint == (
        "/v1/chat/completions"
    )

    assert model_info.requested_model == (
        "creator-model"
    )

    assert captured[
        "host"
    ] == "127.0.0.1"

    assert captured[
        "port"
    ] == 0


def test_creator_model_info_excludes_url_secrets():
    backend = SimpleNamespace(
        endpoint_url=(
            "http://user:secret@127.0.0.1:1234"
            "/v1/chat/completions"
            "?api_key=hidden#fragment"
        ),
        model="creator-model",
    )

    info = (
        run_web
        ._create_creator_model_info(
            backend
        )
    )

    assert info.host == "127.0.0.1:1234"

    assert info.endpoint == (
        "/v1/chat/completions"
    )

    assert info.requested_model == (
        "creator-model"
    )

    serialized = repr(
        info
    )

    assert "secret" not in serialized
    assert "api_key" not in serialized
    assert "hidden" not in serialized

def test_main_ctrl_c_during_chooser_exits_cleanly(
    monkeypatch,
):
    companion = profile(
        "rowan"
    )

    monkeypatch.setattr(
        run_web,
        "APPLICATION_SETTINGS",
        SimpleNamespace(
            state=lambda: object(),
        ),
    )

    monkeypatch.setattr(
        run_web,
        "discover_companions",
        lambda: [
            companion
        ],
    )

    monkeypatch.setattr(
        run_web,
        "resolve_startup_companion",
        lambda settings, companions, **kwargs: (
            SimpleNamespace(
                companion=None,
            )
        ),
    )

    chooser_calls = []

    def interrupt_chooser(
        companions,
        *,
        host,
        port,
    ):
        chooser_calls.append(
            (
                tuple(companions),
                host,
                port,
            )
        )

        raise KeyboardInterrupt

    monkeypatch.setattr(
        run_web,
        "_choose_companion",
        interrupt_chooser,
    )

    runtime_calls = []

    monkeypatch.setattr(
        run_web,
        "_create_runtime_server",
        lambda *args, **kwargs: (
            runtime_calls.append(
                (
                    args,
                    kwargs,
                )
            )
        ),
    )

    result = run_web.main()

    assert result is None

    assert chooser_calls == [
        (
            (
                companion,
            ),
            "127.0.0.1",
            8765,
        ),
    ]

    assert runtime_calls == []




def test_runtime_model_catalog_uses_default_endpoint(
    monkeypatch,
):
    monkeypatch.setattr(
        run_web,
        "APPLICATION_SETTINGS",
        SimpleNamespace(
            state=lambda: SimpleNamespace(
                model_provider=None,
            ),
        ),
    )

    monkeypatch.delenv(
        "COMPANION_LMSTUDIO_URL",
        raising=False,
    )

    catalog = (
        run_web
        ._create_runtime_model_catalog()
    )

    assert catalog.endpoint_url == (
        "http://127.0.0.1:1234"
    )


def test_runtime_model_catalog_accepts_environment_override(
    monkeypatch,
):
    monkeypatch.setattr(
        run_web,
        "APPLICATION_SETTINGS",
        SimpleNamespace(
            state=lambda: SimpleNamespace(
                model_provider=None,
            ),
        ),
    )

    monkeypatch.setenv(
        "COMPANION_LMSTUDIO_URL",
        (
            "http://models.test:5678/"
            "v1/chat/completions"
        ),
    )

    catalog = (
        run_web
        ._create_runtime_model_catalog()
    )

    assert catalog.endpoint_url == (
        "http://models.test:5678"
    )



def test_qwen_creator_voice_design_uses_explicit_saved_design_endpoint(
    monkeypatch,
    tmp_path,
):
    from app.creator.voice_candidate_storage import (
        CreatorVoiceCandidateStore,
    )
    from app.creator.creator_draft_storage import (
        CreatorDraftStore,
    )
    from app.qwen_voice_design import (
        QwenCreatorVoiceDesignGenerator,
    )
    from app.speech_provider_selection import (
        SpeechProviderSelection,
    )

    selection = SpeechProviderSelection(
        provider_id="qwen",
        endpoint_url=(
            "http://runtime.test:9000/"
            "api/synthesize"
        ),
        config={
            "runtime": {
                "model": "runtime-model",
                "attention": "sdpa",
            },
            "voice_design": {
                "endpoint_url": (
                    "http://design.test:9001/"
                    "api/voice-design"
                ),
                "model": (
                    "voice-design-model"
                ),
                "attention": "sdpa",
                "generation": {
                    "temperature": 0.8,
                },
            },
        },
    )

    monkeypatch.setattr(
        run_web,
        "APPLICATION_SETTINGS",
        SimpleNamespace(
            state=lambda: SimpleNamespace(
                speech_provider=(
                    selection
                ),
            ),
        ),
    )

    store = CreatorVoiceCandidateStore(
        CreatorDraftStore(
            tmp_path
            / "creator-drafts"
        )
    )

    generator = (
        run_web
        ._create_creator_voice_design_generator(
            candidate_store=store,
            draft_id_provider=(
                lambda: "unused-draft-id"
            ),
        )
    )

    assert isinstance(
        generator,
        QwenCreatorVoiceDesignGenerator,
    )

    assert (
        generator.candidate_store
        is store
    )

    assert (
        generator
        .voice_design_config[
            "endpoint_url"
        ]
        == (
            "http://design.test:9001/"
            "api/voice-design"
        )
    )

    assert (
        generator
        .voice_design_config[
            "endpoint_url"
        ]
        != selection.endpoint_url
    )

    assert (
        generator
        .voice_design_config[
            "model"
        ]
        == "voice-design-model"
    )


def test_qwen_runtime_only_settings_leave_creator_voice_design_unconfigured(
    monkeypatch,
    tmp_path,
):
    from app.creator.voice_candidate_storage import (
        CreatorVoiceCandidateStore,
    )
    from app.creator.creator_draft_storage import (
        CreatorDraftStore,
    )
    from app.speech_provider_selection import (
        SpeechProviderSelection,
    )

    selection = SpeechProviderSelection(
        provider_id="qwen",
        endpoint_url=(
            "http://runtime.test:9000/"
            "api/synthesize"
        ),
        config={
            "runtime": {
                "model": "runtime-model",
                "attention": "sdpa",
            },
        },
    )

    monkeypatch.setattr(
        run_web,
        "APPLICATION_SETTINGS",
        SimpleNamespace(
            state=lambda: SimpleNamespace(
                speech_provider=(
                    selection
                ),
            ),
        ),
    )

    store = CreatorVoiceCandidateStore(
        CreatorDraftStore(
            tmp_path
            / "creator-drafts"
        )
    )

    assert (
        run_web
        ._create_creator_voice_design_generator(
            candidate_store=store,
            draft_id_provider=(
                lambda: "unused-draft-id"
            ),
        )
        is None
    )


def test_non_qwen_speech_provider_does_not_configure_voice_design(
    monkeypatch,
    tmp_path,
):
    from app.creator.voice_candidate_storage import (
        CreatorVoiceCandidateStore,
    )
    from app.creator.creator_draft_storage import (
        CreatorDraftStore,
    )
    from app.speech_provider_selection import (
        SpeechProviderSelection,
    )

    selection = SpeechProviderSelection(
        provider_id="alltalk",
        endpoint_url=(
            "http://speech.test/"
            "api/tts-generate"
        ),
        config={
            "host_output_dir": "/tmp",
        },
    )

    monkeypatch.setattr(
        run_web,
        "APPLICATION_SETTINGS",
        SimpleNamespace(
            state=lambda: SimpleNamespace(
                speech_provider=(
                    selection
                ),
            ),
        ),
    )

    store = CreatorVoiceCandidateStore(
        CreatorDraftStore(
            tmp_path
            / "creator-drafts"
        )
    )

    assert (
        run_web
        ._create_creator_voice_design_generator(
            candidate_store=store,
            draft_id_provider=(
                lambda: "unused-draft-id"
            ),
        )
        is None
    )


def test_qwen_creator_voice_delivery_uses_explicit_saved_provisioning_endpoint(
    monkeypatch,
):
    from app.qwen_voice_provisioning import (
        QwenCreatorVoiceDeliveryProvisioner,
    )
    from app.speech_provider_selection import (
        SpeechProviderSelection,
    )

    selection = SpeechProviderSelection(
        provider_id="qwen",
        endpoint_url=(
            "http://runtime.test:9000/"
            "api/synthesize"
        ),
        config={
            "runtime": {
                "model": "runtime-model",
            },
            "provisioning": {
                "endpoint_url": (
                    "http://delivery.test:9002/"
                    "api/voices/provision"
                ),
                "timeout_seconds": 17,
            },
        },
    )

    monkeypatch.setattr(
        run_web,
        "APPLICATION_SETTINGS",
        SimpleNamespace(
            state=lambda: SimpleNamespace(
                speech_provider=selection,
            ),
        ),
    )

    provisioner = (
        run_web
        ._create_creator_voice_delivery_provisioner()
    )

    assert isinstance(
        provisioner,
        QwenCreatorVoiceDeliveryProvisioner,
    )

    assert (
        provisioner
        .provisioning_config[
            "endpoint_url"
        ]
        == (
            "http://delivery.test:9002/"
            "api/voices/provision"
        )
    )

    assert (
        provisioner
        .provisioning_config[
            "endpoint_url"
        ]
        != selection.endpoint_url
    )

    assert (
        provisioner
        .provisioning_config[
            "timeout_seconds"
        ]
        == 17
    )


def test_qwen_runtime_only_settings_leave_voice_delivery_unconfigured(
    monkeypatch,
):
    from app.speech_provider_selection import (
        SpeechProviderSelection,
    )

    selection = SpeechProviderSelection(
        provider_id="qwen",
        endpoint_url=(
            "http://runtime.test:9000/"
            "api/synthesize"
        ),
        config={
            "runtime": {
                "model": "runtime-model",
            },
        },
    )

    monkeypatch.setattr(
        run_web,
        "APPLICATION_SETTINGS",
        SimpleNamespace(
            state=lambda: SimpleNamespace(
                speech_provider=selection,
            ),
        ),
    )

    assert (
        run_web
        ._create_creator_voice_delivery_provisioner()
        is None
    )


def test_non_qwen_speech_provider_does_not_configure_voice_delivery(
    monkeypatch,
):
    from app.speech_provider_selection import (
        SpeechProviderSelection,
    )

    selection = SpeechProviderSelection(
        provider_id="alltalk",
        endpoint_url=(
            "http://speech.test/"
            "api/tts-generate"
        ),
        config={
            "provisioning": {
                "endpoint_url": (
                    "http://ignored.test/"
                    "api/voices/provision"
                ),
            },
        },
    )

    monkeypatch.setattr(
        run_web,
        "APPLICATION_SETTINGS",
        SimpleNamespace(
            state=lambda: SimpleNamespace(
                speech_provider=selection,
            ),
        ),
    )

    assert (
        run_web
        ._create_creator_voice_delivery_provisioner()
        is None
    )


def test_runtime_speech_provider_catalog_exposes_builtin_providers():
    catalog = (
        run_web
        ._create_runtime_speech_provider_catalog()
    )

    providers = (
        catalog.list_providers()
    )

    assert [
        provider.provider_id
        for provider in providers
    ] == [
        "alltalk",
        "qwen",
    ]

    provider = providers[0]

    assert (
        provider
        .default_selection
        .endpoint_url
        == (
            "http://127.0.0.1:7851/"
            "api/tts-generate"
        )
    )

    assert (
        provider
        .default_selection
        .config[
            "host_output_dir"
        ]
        == "~/alltalk/outputs"
    )


def _saved_model(
    *,
    provider_id="lmstudio",
    endpoint_url="http://models.test:5678",
    model_key="saved-creator-model",
):
    return SimpleNamespace(
        provider_id=provider_id,
        endpoint_url=endpoint_url,
        model_key=model_key,
        instance_identifier=None,
        load_config=None,
    )


def test_saved_creator_model_configures_ready_greeting_generator(
    monkeypatch,
):
    selection = _saved_model()

    monkeypatch.setattr(
        run_web,
        "APPLICATION_SETTINGS",
        SimpleNamespace(
            state=lambda: SimpleNamespace(
                creator_model=selection,
            ),
        ),
    )

    monkeypatch.setenv(
        "COMPANION_CREATOR_SYNTHESIS_URL",
        (
            "http://legacy.test:9999/"
            "v1/chat/completions"
        ),
    )

    monkeypatch.setenv(
        "COMPANION_CREATOR_SYNTHESIS_MODEL",
        "legacy-model",
    )

    generator = (
        run_web
        ._create_creator_ready_greeting_generator()
    )

    assert generator.endpoint_url == (
        "http://models.test:5678/"
        "v1/chat/completions"
    )

    assert (
        generator.model
        == "saved-creator-model"
    )


def test_saved_creator_model_overrides_legacy_environment(
    monkeypatch,
):
    selection = _saved_model()

    monkeypatch.setattr(
        run_web,
        "APPLICATION_SETTINGS",
        SimpleNamespace(
            state=lambda: SimpleNamespace(
                creator_model=selection,
            ),
        ),
    )

    monkeypatch.setenv(
        "COMPANION_CREATOR_SYNTHESIS_URL",
        (
            "http://legacy.test:9999/"
            "v1/chat/completions"
        ),
    )

    monkeypatch.setenv(
        "COMPANION_CREATOR_SYNTHESIS_MODEL",
        "legacy-model",
    )

    backend = (
        run_web
        ._create_creator_synthesis_backend()
    )

    assert backend.endpoint_url == (
        "http://models.test:5678/"
        "v1/chat/completions"
    )

    assert (
        backend.model
        == "saved-creator-model"
    )


def test_chat_model_does_not_activate_creator_backend(
    monkeypatch,
):
    monkeypatch.setattr(
        run_web,
        "APPLICATION_SETTINGS",
        SimpleNamespace(
            state=lambda: SimpleNamespace(
                creator_model=None,
                chat_model=_saved_model(
                    model_key=(
                        "saved-chat-model"
                    ),
                ),
            ),
        ),
    )

    monkeypatch.setenv(
        "COMPANION_CREATOR_SYNTHESIS_MODEL",
        "legacy-creator-model",
    )

    backend = (
        run_web
        ._create_creator_synthesis_backend()
    )

    assert (
        backend.model
        == "legacy-creator-model"
    )


def test_saved_creator_model_rejects_unsupported_provider(
    monkeypatch,
):
    selection = _saved_model(
        provider_id="other-provider",
    )

    monkeypatch.setattr(
        run_web,
        "APPLICATION_SETTINGS",
        SimpleNamespace(
            state=lambda: SimpleNamespace(
                creator_model=selection,
            ),
        ),
    )

    with pytest.raises(
        ValueError,
        match=(
            "Unsupported Creator Model provider"
        ),
    ):
        (
            run_web
            ._create_creator_synthesis_backend()
        )


def test_saved_creator_model_requires_endpoint(
    monkeypatch,
):
    selection = _saved_model(
        endpoint_url=None,
    )

    monkeypatch.setattr(
        run_web,
        "APPLICATION_SETTINGS",
        SimpleNamespace(
            state=lambda: SimpleNamespace(
                creator_model=selection,
            ),
        ),
    )

    with pytest.raises(
        ValueError,
        match="requires an endpoint_url",
    ):
        (
            run_web
            ._create_creator_synthesis_backend()
        )


def test_saved_creator_endpoint_is_reduced_to_chat_completions_route(
    monkeypatch,
):
    selection = _saved_model(
        endpoint_url=(
            "http://user:secret@models.test:5678/"
            "old/path?token=hidden#fragment"
        ),
    )

    monkeypatch.setattr(
        run_web,
        "APPLICATION_SETTINGS",
        SimpleNamespace(
            state=lambda: SimpleNamespace(
                creator_model=selection,
            ),
        ),
    )

    backend = (
        run_web
        ._create_creator_synthesis_backend()
    )

    assert backend.endpoint_url == (
        "http://models.test:5678/"
        "v1/chat/completions"
    )

    assert "secret" not in (
        backend.endpoint_url
    )

    assert "hidden" not in (
        backend.endpoint_url
    )


def test_saved_unloaded_creator_model_fails_readiness_without_posting(
    monkeypatch,
):
    from app.model_catalog import (
        AvailableModel,
    )

    selection = _saved_model()

    monkeypatch.setattr(
        run_web,
        "APPLICATION_SETTINGS",
        SimpleNamespace(
            state=lambda: SimpleNamespace(
                creator_model=selection,
            ),
        ),
    )

    post_calls = []

    monkeypatch.setattr(
        run_web.requests,
        "post",
        lambda *args, **kwargs: (
            post_calls.append(
                (
                    args,
                    kwargs,
                )
            )
        ),
    )

    class FakeCatalog:
        def __init__(
            self,
            endpoint_url,
        ):
            assert endpoint_url == (
                "http://models.test:5678"
            )

        def list_models(
            self,
        ):
            return (
                AvailableModel(
                    provider_id="lmstudio",
                    endpoint_url=(
                        "http://models.test:5678"
                    ),
                    model_key=(
                        "saved-creator-model"
                    ),
                    display_name=(
                        "Saved Creator Model"
                    ),
                    loaded=False,
                    loaded_instance_count=0,
                ),
            )

    monkeypatch.setattr(
        run_web,
        "LMStudioModelCatalog",
        FakeCatalog,
    )

    backend = (
        run_web
        ._create_creator_synthesis_backend()
    )

    readiness = (
        backend.check_readiness()
    )

    assert readiness.ready is False

    assert (
        "not loaded"
        in readiness.message
    )

    assert (
        "Automatic loading is disabled"
        in readiness.message
    )

    assert post_calls == []


def test_loaded_saved_creator_model_allows_readiness_post(
    monkeypatch,
):
    from app.model_catalog import (
        AvailableModel,
    )

    selection = _saved_model()

    class FakeCatalog:
        def __init__(
            self,
            endpoint_url,
        ):
            assert endpoint_url == (
                "http://models.test:5678"
            )

        def list_models(
            self,
        ):
            return (
                AvailableModel(
                    provider_id="lmstudio",
                    endpoint_url=(
                        "http://models.test:5678"
                    ),
                    model_key=(
                        "saved-creator-model"
                    ),
                    display_name=(
                        "Saved Creator Model"
                    ),
                    loaded=True,
                    loaded_instance_count=1,
                    loaded_instance_identifier=(
                        "runtime-instance"
                    ),
                    loaded_load_config={
                        "contextLength": 8192,
                    },
                ),
            )

    posted = []

    class FakeResponse:
        def raise_for_status(
            self,
        ):
            return None

        def json(
            self,
        ):
            return {
                "model": (
                    "saved-creator-model"
                ),
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {
                            "content": (
                                '{"status":"ready"}'
                            ),
                        },
                    },
                ],
            }

    def fake_post(
        url,
        *,
        json,
        timeout,
    ):
        posted.append(
            (
                url,
                json["model"],
                timeout,
            )
        )

        return FakeResponse()

    guarded_post = (
        run_web
        ._create_lmstudio_loaded_model_post(
            selection,
            catalog_factory=FakeCatalog,
            post=fake_post,
        )
    )

    response = guarded_post(
        (
            "http://models.test:5678/"
            "v1/chat/completions"
        ),
        json={
            "model": "saved-creator-model",
        },
        timeout=30,
    )

    assert isinstance(
        response,
        FakeResponse,
    )

    assert posted == [
        (
            (
                "http://models.test:5678/"
                "v1/chat/completions"
            ),
            "saved-creator-model",
            30,
        ),
    ]


def test_multiple_loaded_creator_instances_fail_without_posting():
    from app.model_catalog import (
        AvailableModel,
    )

    selection = _saved_model()

    class FakeCatalog:
        def __init__(
            self,
            _endpoint_url,
        ):
            pass

        def list_models(
            self,
        ):
            return (
                AvailableModel(
                    provider_id="lmstudio",
                    endpoint_url=(
                        "http://models.test:5678"
                    ),
                    model_key=(
                        "saved-creator-model"
                    ),
                    display_name=(
                        "Saved Creator Model"
                    ),
                    loaded=True,
                    loaded_instance_count=2,
                ),
            )

    post_calls = []

    guarded_post = (
        run_web
        ._create_lmstudio_loaded_model_post(
            selection,
            catalog_factory=FakeCatalog,
            post=lambda *args, **kwargs: (
                post_calls.append(
                    (
                        args,
                        kwargs,
                    )
                )
            ),
        )
    )

    with pytest.raises(
        run_web.requests.ConnectionError,
        match="multiple loaded instances",
    ):
        guarded_post(
            (
                "http://models.test:5678/"
                "v1/chat/completions"
            ),
            json={
                "model": (
                    "saved-creator-model"
                ),
            },
            timeout=30,
        )

    assert post_calls == []



def test_creator_resource_lifecycle_is_external_without_saved_selection(
    monkeypatch,
):
    monkeypatch.setattr(
        run_web,
        "APPLICATION_SETTINGS",
        SimpleNamespace(
            state=lambda: SimpleNamespace(
                creator_model=None,
            ),
        ),
    )

    lifecycle = (
        run_web
        ._create_creator_resource_lifecycle()
    )

    assert lifecycle is None


def test_creator_resource_lifecycle_stays_external_with_saved_lmstudio_selection(
    monkeypatch,
):
    from app.model_selection import (
        ModelSelection,
    )

    selection = ModelSelection(
        provider_id="lmstudio",
        endpoint_url=(
            "http://models.test:5678"
        ),
        model_key="saved-creator-model",
    )

    monkeypatch.setattr(
        run_web,
        "APPLICATION_SETTINGS",
        SimpleNamespace(
            state=lambda: SimpleNamespace(
                creator_model=selection,
            ),
            update=lambda **kwargs: None,
        ),
    )

    lifecycle = (
        run_web
        ._create_creator_resource_lifecycle()
    )

    assert lifecycle is None


def test_saved_model_provider_overrides_legacy_environment(
    monkeypatch,
):
    from app.model_provider_selection import (
        ModelProviderSelection,
    )

    selection = ModelProviderSelection(
        provider_id="lmstudio",
        endpoint_url=(
            "http://saved-models.test:4321"
        ),
    )

    monkeypatch.setattr(
        run_web,
        "APPLICATION_SETTINGS",
        SimpleNamespace(
            state=lambda: SimpleNamespace(
                model_provider=selection,
            ),
        ),
    )

    monkeypatch.setenv(
        "COMPANION_LMSTUDIO_URL",
        "http://legacy-models.test:9999",
    )

    catalog = (
        run_web
        ._create_runtime_model_catalog()
    )

    assert catalog.endpoint_url == (
        "http://saved-models.test:4321"
    )


def test_saved_model_provider_rejects_unsupported_provider(
    monkeypatch,
):
    from app.model_provider_selection import (
        ModelProviderSelection,
    )

    selection = ModelProviderSelection(
        provider_id="other-provider",
        endpoint_url=(
            "http://models.test:4321"
        ),
    )

    monkeypatch.setattr(
        run_web,
        "APPLICATION_SETTINGS",
        SimpleNamespace(
            state=lambda: SimpleNamespace(
                model_provider=selection,
            ),
        ),
    )

    with pytest.raises(
        ValueError,
        match="Unsupported Model Provider",
    ):
        (
            run_web
            ._create_runtime_model_catalog()
        )


def test_saved_model_provider_requires_endpoint(
    monkeypatch,
):
    from app.model_provider_selection import (
        ModelProviderSelection,
    )

    selection = ModelProviderSelection(
        provider_id="lmstudio",
    )

    monkeypatch.setattr(
        run_web,
        "APPLICATION_SETTINGS",
        SimpleNamespace(
            state=lambda: SimpleNamespace(
                model_provider=selection,
            ),
        ),
    )

    with pytest.raises(
        ValueError,
        match="requires an endpoint_url",
    ):
        (
            run_web
            ._create_runtime_model_catalog()
        )


def test_local_hardware_snapshot_is_best_effort(
    monkeypatch,
):
    from app.compute_resources import (
        ComputeResourceSnapshot,
        SystemMemorySnapshot,
    )

    class FakeMemoryMonitor:
        def snapshot(
            self,
        ):
            return SystemMemorySnapshot(
                total_ram_bytes=32000,
                available_ram_bytes=24000,
            )

    class FakeGpuMonitor:
        def snapshots(
            self,
        ):
            return (
                ComputeResourceSnapshot(
                    resource_id="nvidia:test",
                    display_name="Test GPU",
                    total_vram_bytes=8000,
                    used_vram_bytes=3000,
                    free_vram_bytes=5000,
                ),
            )

    monkeypatch.setattr(
        run_web,
        "ProcMeminfoSystemMemoryMonitor",
        FakeMemoryMonitor,
    )

    monkeypatch.setattr(
        run_web,
        "NvidiaSmiResourceMonitor",
        FakeGpuMonitor,
    )

    snapshot = (
        run_web
        ._create_local_hardware_snapshot()
    )

    assert (
        snapshot.system_memory
        .total_ram_bytes
        == 32000
    )

    assert len(
        snapshot.accelerators
    ) == 1

    assert (
        snapshot.accelerators[0]
        .resource_id
        == "nvidia:test"
    )



def test_local_hardware_snapshot_preserves_multiple_accelerators(
    monkeypatch,
):
    from app.compute_resources import (
        ComputeResourceSnapshot,
        SystemMemorySnapshot,
    )

    class FakeMemoryMonitor:
        def snapshot(
            self,
        ):
            return SystemMemorySnapshot(
                total_ram_bytes=32000,
                available_ram_bytes=24000,
            )

    class FakeGpuMonitor:
        def snapshots(
            self,
        ):
            return (
                ComputeResourceSnapshot(
                    resource_id=(
                        "nvidia:GPU-a"
                    ),
                    display_name="First GPU",
                    total_vram_bytes=8000,
                    used_vram_bytes=3000,
                    free_vram_bytes=5000,
                ),
                ComputeResourceSnapshot(
                    resource_id=(
                        "nvidia:GPU-b"
                    ),
                    display_name="Second GPU",
                    total_vram_bytes=16000,
                    used_vram_bytes=2000,
                    free_vram_bytes=14000,
                ),
            )

    monkeypatch.setattr(
        run_web,
        "ProcMeminfoSystemMemoryMonitor",
        FakeMemoryMonitor,
    )

    monkeypatch.setattr(
        run_web,
        "NvidiaSmiResourceMonitor",
        FakeGpuMonitor,
    )

    snapshot = (
        run_web
        ._create_local_hardware_snapshot()
    )

    assert [
        resource.resource_id
        for resource
        in snapshot.accelerators
    ] == [
        "nvidia:GPU-a",
        "nvidia:GPU-b",
    ]


def test_local_hardware_snapshot_tolerates_missing_telemetry(
    monkeypatch,
):
    from app.compute_resources import (
        ComputeResourceUnavailable,
        SystemMemoryUnavailable,
    )

    class MissingMemoryMonitor:
        def snapshot(
            self,
        ):
            raise SystemMemoryUnavailable(
                "missing"
            )

    class MissingGpuMonitor:
        def snapshots(
            self,
        ):
            raise ComputeResourceUnavailable(
                "missing"
            )

    monkeypatch.setattr(
        run_web,
        "ProcMeminfoSystemMemoryMonitor",
        MissingMemoryMonitor,
    )

    monkeypatch.setattr(
        run_web,
        "NvidiaSmiResourceMonitor",
        MissingGpuMonitor,
    )

    snapshot = (
        run_web
        ._create_local_hardware_snapshot()
    )

    assert snapshot.system_memory is None
    assert snapshot.accelerators == ()


def test_model_workload_estimator_resolver_returns_lmstudio_adapter():
    import run_web

    from app.lmstudio_model_workload_estimator import (
        LMStudioModelWorkloadEstimator,
    )

    estimator = (
        run_web
        ._resolve_model_workload_estimator(
            "lmstudio"
        )
    )

    assert isinstance(
        estimator,
        LMStudioModelWorkloadEstimator,
    )


def test_model_workload_estimator_resolver_rejects_unknown_provider():
    import pytest
    import run_web

    with pytest.raises(
        ValueError,
        match="Unsupported Model Provider",
    ):
        (
            run_web
            ._resolve_model_workload_estimator(
                "other-provider"
            )
        )


def test_speech_workload_state_resolver_returns_qwen_adapter():
    import run_web

    from app.qwen_speech_workload_state import (
        QwenSpeechWorkloadStateResolver,
    )

    resolver = (
        run_web
        ._resolve_speech_workload_state_resolver(
            "qwen"
        )
    )

    assert isinstance(
        resolver,
        QwenSpeechWorkloadStateResolver,
    )


def test_speech_workload_state_resolver_rejects_unknown_provider():
    import pytest
    import run_web

    with pytest.raises(
        ValueError,
        match="Unsupported Speech Provider",
    ):
        (
            run_web
            ._resolve_speech_workload_state_resolver(
                "other-provider"
            )
        )


def test_local_hardware_snapshot_preserves_detected_accelerators(
    monkeypatch,
):
    from app.compute_resources import (
        ComputeResourceUnavailable,
        DetectedAccelerator,
        SystemMemoryUnavailable,
    )

    class FakeDiscovery:
        def discover(
            self,
        ):
            return (
                DetectedAccelerator(
                    backend="intel",
                    pci_address=(
                        "0000:00:02.0"
                    ),
                    display_name=(
                        "Intel GPU 0xa788"
                    ),
                    vendor_id="0x8086",
                    device_id="0xa788",
                    driver="i915",
                ),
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
            )

    class MissingMemoryMonitor:
        def snapshot(
            self,
        ):
            raise SystemMemoryUnavailable(
                "missing"
            )

    class MissingGpuMonitor:
        def snapshots(
            self,
        ):
            raise ComputeResourceUnavailable(
                "missing"
            )

    monkeypatch.setattr(
        run_web,
        "LinuxPciAcceleratorDiscovery",
        FakeDiscovery,
    )

    monkeypatch.setattr(
        run_web,
        "ProcMeminfoSystemMemoryMonitor",
        MissingMemoryMonitor,
    )

    monkeypatch.setattr(
        run_web,
        "NvidiaSmiResourceMonitor",
        MissingGpuMonitor,
    )

    snapshot = (
        run_web
        ._create_local_hardware_snapshot()
    )

    assert [
        resource.backend
        for resource
        in snapshot.detected_accelerators
    ] == [
        "intel",
        "nvidia",
    ]

    assert (
        snapshot.accelerators
        == ()
    )



def test_saved_chat_model_configures_runtime_environment(
    monkeypatch,
):
    selection = _saved_model(
        endpoint_url=(
            "http://chat-models.test:5678"
        ),
        model_key="saved-chat-model",
    )

    monkeypatch.setattr(
        run_web,
        "APPLICATION_SETTINGS",
        SimpleNamespace(
            state=lambda: SimpleNamespace(
                chat_model=selection,
            ),
        ),
    )

    monkeypatch.delenv(
        run_web.RUNTIME_CHAT_URL_ENV,
        raising=False,
    )
    monkeypatch.delenv(
        run_web.RUNTIME_CHAT_MODEL_ENV,
        raising=False,
    )

    run_web._configure_runtime_chat_model_environment()

    assert os.environ[
        run_web.RUNTIME_CHAT_URL_ENV
    ] == (
        "http://chat-models.test:5678/"
        "v1/chat/completions"
    )

    assert os.environ[
        run_web.RUNTIME_CHAT_MODEL_ENV
    ] == "saved-chat-model"


def test_runtime_chat_model_environment_rejects_unsupported_provider(
    monkeypatch,
):
    selection = _saved_model(
        provider_id="other-provider",
        model_key="saved-chat-model",
    )

    monkeypatch.setattr(
        run_web,
        "APPLICATION_SETTINGS",
        SimpleNamespace(
            state=lambda: SimpleNamespace(
                chat_model=selection,
            ),
        ),
    )

    with pytest.raises(
        ValueError,
        match="Unsupported Chat Model provider",
    ):
        (
            run_web
            ._configure_runtime_chat_model_environment()
        )


def test_runtime_chat_model_environment_preserves_legacy_fallback_without_selection(
    monkeypatch,
):
    monkeypatch.setattr(
        run_web,
        "APPLICATION_SETTINGS",
        SimpleNamespace(
            state=lambda: SimpleNamespace(
                chat_model=None,
            ),
        ),
    )

    monkeypatch.setenv(
        run_web.RUNTIME_CHAT_URL_ENV,
        "http://legacy-chat.test/v1/chat/completions",
    )
    monkeypatch.setenv(
        run_web.RUNTIME_CHAT_MODEL_ENV,
        "legacy-chat-model",
    )

    run_web._configure_runtime_chat_model_environment()

    assert os.environ[
        run_web.RUNTIME_CHAT_URL_ENV
    ] == (
        "http://legacy-chat.test/v1/chat/completions"
    )

    assert os.environ[
        run_web.RUNTIME_CHAT_MODEL_ENV
    ] == "legacy-chat-model"


def test_saved_llamacpp_model_provider_builds_llamacpp_catalog(
    monkeypatch,
):
    import run_web
    from app.llamacpp_model_catalog import (
        LlamaCppModelCatalog,
    )
    from app.model_provider_selection import (
        ModelProviderSelection,
    )

    selection = ModelProviderSelection(
        provider_id="llamacpp",
        endpoint_url=(
            "http://chat.test:9931"
        ),
    )

    monkeypatch.setattr(
        run_web,
        "APPLICATION_SETTINGS",
        SimpleNamespace(
            state=lambda: SimpleNamespace(
                model_provider=selection,
            ),
        ),
    )

    catalog = (
        run_web
        ._create_runtime_model_catalog()
    )

    assert isinstance(
        catalog,
        LlamaCppModelCatalog,
    )
    assert catalog.endpoint_url == (
        "http://chat.test:9931"
    )


def test_model_workload_estimator_resolver_accepts_llamacpp():
    import run_web
    from app.llamacpp_model_workload_estimator import (
        LlamaCppModelWorkloadEstimator,
    )

    estimator = (
        run_web
        ._resolve_model_workload_estimator(
            "llamacpp"
        )
    )

    assert isinstance(
        estimator,
        LlamaCppModelWorkloadEstimator,
    )
