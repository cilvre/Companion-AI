from pathlib import Path

import pytest

from app.application_settings import ApplicationSettings
from app.companion import CompanionProfile
from app.startup_selection import (
    resolve_startup_companion,
)


def profile(
    companion_id,
    display_name=None,
):
    return CompanionProfile(
        id=companion_id,
        display_name=(
            display_name
            if display_name is not None
            else companion_id.title()
        ),
        definition_dir=Path(
            f"/definitions/{companion_id}"
        ),
        data_dir=Path(
            f"/data/{companion_id}"
        ),
    )


def test_choose_mode_requests_chooser():
    result = resolve_startup_companion(
        ApplicationSettings(
            startup_companion_mode="choose",
            default_companion_id=None,
        ),
        [
            profile("rowan"),
            profile("ember"),
        ],
        environment={},
    )

    assert result.companion is None
    assert result.reason == "choose"


def test_default_mode_selects_available_default():
    rowan = profile("rowan")
    ember = profile("ember")

    result = resolve_startup_companion(
        ApplicationSettings(
            startup_companion_mode="default",
            default_companion_id="ember",
        ),
        [
            rowan,
            ember,
        ],
        environment={},
    )

    assert result.companion is ember
    assert result.reason == "default"


def test_missing_default_falls_back_to_chooser():
    result = resolve_startup_companion(
        ApplicationSettings(
            startup_companion_mode="default",
            default_companion_id="missing",
        ),
        [
            profile("rowan"),
        ],
        environment={},
    )

    assert result.companion is None
    assert result.reason == "default_unavailable"


def test_zero_companions_requests_chooser():
    result = resolve_startup_companion(
        ApplicationSettings(),
        [],
        environment={},
    )

    assert result.companion is None
    assert result.reason == "choose"


def test_environment_override_beats_choose_mode():
    ember = profile("ember")

    result = resolve_startup_companion(
        ApplicationSettings(
            startup_companion_mode="choose",
            default_companion_id=None,
        ),
        [
            profile("rowan"),
            ember,
        ],
        environment={
            "COMPANION_ACTIVE_ID": "ember",
        },
    )

    assert result.companion is ember
    assert result.reason == "environment"


def test_environment_override_beats_default():
    rowan = profile("rowan")
    ember = profile("ember")

    result = resolve_startup_companion(
        ApplicationSettings(
            startup_companion_mode="default",
            default_companion_id="rowan",
        ),
        [
            rowan,
            ember,
        ],
        environment={
            "COMPANION_ACTIVE_ID": "ember",
        },
    )

    assert result.companion is ember
    assert result.reason == "environment"


def test_invalid_environment_override_fails_loudly():
    with pytest.raises(
        ValueError,
        match="COMPANION_ACTIVE_ID",
    ):
        resolve_startup_companion(
            ApplicationSettings(),
            [
                profile("rowan"),
            ],
            environment={
                "COMPANION_ACTIVE_ID": "missing",
            },
        )


def test_duplicate_companion_ids_fail_closed():
    with pytest.raises(
        ValueError,
        match="Duplicate companion id",
    ):
        resolve_startup_companion(
            ApplicationSettings(),
            [
                profile("rowan", "Rowan One"),
                profile("rowan", "Rowan Two"),
            ],
            environment={},
        )


def test_force_choose_marker_overrides_default_mode():
    # The one-shot launcher marker set after /api/exit re-exec forces
    # the chooser without touching saved settings.
    result = resolve_startup_companion(
        ApplicationSettings(
            startup_companion_mode="default",
            default_companion_id="ember",
        ),
        [
            profile("rowan"),
            profile("ember"),
        ],
        environment={"COMPANION_FORCE_CHOOSE": "1"},
    )

    assert result.companion is None
    assert result.reason == "choose"


def test_default_mode_resumes_without_force_choose_marker():
    # Without the marker (the re-exec'd child pops it before serving),
    # normal default startup resumes.
    ember = profile("ember")

    result = resolve_startup_companion(
        ApplicationSettings(
            startup_companion_mode="default",
            default_companion_id="ember",
        ),
        [
            profile("rowan"),
            ember,
        ],
        environment={},
    )

    assert result.companion is ember


def test_remember_last_opens_last_companion():
    result = resolve_startup_companion(
        ApplicationSettings(
            startup_companion_mode="choose",
            default_companion_id=None,
            remember_last_companion=True,
            last_companion_id="ember",
        ),
        [profile("rowan"), profile("ember")],
        environment={},
    )

    assert result.companion is not None
    assert result.companion.id == "ember"
    assert result.reason == "remembered"


def test_remember_last_falls_back_when_companion_deleted():
    result = resolve_startup_companion(
        ApplicationSettings(
            startup_companion_mode="choose",
            default_companion_id=None,
            remember_last_companion=True,
            last_companion_id="ghost",
        ),
        [profile("rowan")],
        environment={},
    )

    assert result.companion is None
    assert result.reason == "choose"


def test_remember_last_respects_default_mode_fallback():
    result = resolve_startup_companion(
        ApplicationSettings(
            startup_companion_mode="default",
            default_companion_id="rowan",
            remember_last_companion=True,
            last_companion_id="ghost",
        ),
        [profile("rowan")],
        environment={},
    )

    assert result.companion is not None
    assert result.companion.id == "rowan"


def test_remember_last_without_history_shows_chooser():
    result = resolve_startup_companion(
        ApplicationSettings(
            startup_companion_mode="choose",
            remember_last_companion=True,
            last_companion_id=None,
        ),
        [profile("rowan")],
        environment={},
    )

    assert result.companion is None
    assert result.reason == "choose"


def test_environment_override_beats_remember_last():
    result = resolve_startup_companion(
        ApplicationSettings(
            remember_last_companion=True,
            last_companion_id="ember",
        ),
        [profile("rowan"), profile("ember")],
        environment={"COMPANION_ACTIVE_ID": "rowan"},
    )

    assert result.companion.id == "rowan"
    assert result.reason == "environment"


def test_force_choose_beats_remember_last():
    result = resolve_startup_companion(
        ApplicationSettings(
            remember_last_companion=True,
            last_companion_id="ember",
        ),
        [profile("rowan"), profile("ember")],
        environment={"COMPANION_FORCE_CHOOSE": "1"},
    )

    assert result.companion is None
    assert result.reason == "choose"
