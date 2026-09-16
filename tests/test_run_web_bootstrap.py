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
