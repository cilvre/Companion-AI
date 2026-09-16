import os
from pathlib import Path
from types import SimpleNamespace

import run_companion
from app.companion import CompanionProfile
from app.startup_selection import (
    StartupSelection,
)


def profile(
    companion_id,
    display_name=None,
):
    return CompanionProfile(
        id=companion_id,
        display_name=(
            display_name
            or companion_id.title()
        ),
        definition_dir=Path(
            f"/definitions/{companion_id}"
        ),
        data_dir=Path(
            f"/data/{companion_id}"
        ),
    )


def test_terminal_chooser_selects_companion():
    companions = [
        profile("rowan"),
        profile("ember"),
    ]

    responses = iter(
        ["2"]
    )

    selected = (
        run_companion
        ._choose_terminal_companion(
            companions,
            input_fn=lambda prompt: next(
                responses
            ),
            output_fn=lambda message="": None,
        )
    )

    assert selected is companions[1]


def test_terminal_chooser_can_quit():
    selected = (
        run_companion
        ._choose_terminal_companion(
            [
                profile("rowan"),
            ],
            input_fn=lambda prompt: "q",
            output_fn=lambda message="": None,
        )
    )

    assert selected is None


def test_runtime_import_happens_after_activation(
    monkeypatch,
):
    companion = profile(
        "ember"
    )

    monkeypatch.setattr(
        run_companion,
        "discover_companions",
        lambda: [companion],
    )

    monkeypatch.setattr(
        run_companion,
        "resolve_startup_companion",
        lambda settings, companions: (
            StartupSelection(
                companion=companion,
                reason="default",
            )
        ),
    )

    events = []

    runtime = SimpleNamespace(
        main=lambda: events.append(
            (
                "runtime",
                os.environ.get(
                    "COMPANION_ACTIVE_ID"
                ),
            )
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

        assert name == "app.main"

        return runtime

    monkeypatch.setattr(
        run_companion.importlib,
        "import_module",
        fake_import_module,
    )

    monkeypatch.setenv(
        "COMPANION_ACTIVE_ID",
        "before-test",
    )

    run_companion.main()

    assert events == [
        (
            "import",
            "app.main",
            "ember",
        ),
        (
            "runtime",
            "ember",
        ),
    ]
