import ast
import os
from pathlib import Path
from types import SimpleNamespace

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
    model_catalog = object()

    monkeypatch.setattr(
        run_web,
        "_create_runtime_model_catalog",
        lambda: model_catalog,
    )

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
                "model_catalog": model_catalog,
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
    }


def test_creator_synthesis_backend_accepts_environment_overrides(
    monkeypatch,
):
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


def test_web_chooser_receives_creator_synthesis_backend(
    monkeypatch,
):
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
        lambda settings, companions: (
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
