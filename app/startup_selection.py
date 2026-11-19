from dataclasses import dataclass
import os
from typing import Iterable

from app.application_settings import ApplicationSettings
from app.companion import CompanionProfile


@dataclass(frozen=True)
class StartupSelection:
    """
    Result of resolving Companion AI startup behavior.

    companion is None when the application should present the
    companion chooser.

    reason is diagnostic/presentation information only.
    """

    companion: CompanionProfile | None
    reason: str


def _profiles_by_id(
    companions: Iterable[CompanionProfile],
) -> dict[str, CompanionProfile]:
    profiles = {}

    for companion in companions:
        if companion.id in profiles:
            raise ValueError(
                "Duplicate companion id discovered: "
                f"{companion.id!r}"
            )

        profiles[companion.id] = companion

    return profiles


def resolve_startup_companion(
    settings: ApplicationSettings,
    companions: Iterable[CompanionProfile],
    *,
    environment=None,
) -> StartupSelection:
    """
    Decide whether startup selects a companion or shows the chooser.

    Resolution order:

    1. COMPANION_ACTIVE_ID is an explicit operator/development
       override. If supplied, it must identify a discovered
       companion or startup fails loudly.

    2. startup_companion_mode == "default" selects the configured
       default only when that companion still exists.

    3. "choose", a missing default companion, or an empty companion
       collection returns companion=None so the caller can present
       the chooser/onboarding flow.

    This function does not mutate settings, environment, or any
    companion state.
    """
    profiles = _profiles_by_id(
        companions
    )

    environment = (
        os.environ
        if environment is None
        else environment
    )

    override_id = environment.get(
        "COMPANION_ACTIVE_ID"
    )

    if override_id:
        companion = profiles.get(
            override_id
        )

        if companion is None:
            raise ValueError(
                "COMPANION_ACTIVE_ID does not identify "
                "an available companion: "
                f"{override_id!r}"
            )

        return StartupSelection(
            companion=companion,
            reason="environment",
        )

    if environment.get("COMPANION_FORCE_CHOOSE") == "1":
        # One-shot launcher marker set after /api/exit re-execs the
        # process: force the chooser for exactly this startup without
        # touching saved settings.
        return StartupSelection(
            companion=None,
            reason="choose",
        )

    if (
        settings.remember_last_companion
        and settings.last_companion_id
    ):
        # The chooser checkbox opted into reopening the most recently
        # selected companion. A deleted companion falls through to the
        # configured startup mode instead of failing.
        companion = profiles.get(
            settings.last_companion_id
        )

        if companion is not None:
            return StartupSelection(
                companion=companion,
                reason="remembered",
            )

    if settings.startup_companion_mode == "choose":
        return StartupSelection(
            companion=None,
            reason="choose",
        )

    if settings.startup_companion_mode != "default":
        raise ValueError(
            "Unsupported startup companion mode: "
            f"{settings.startup_companion_mode!r}"
        )

    default_id = settings.default_companion_id

    if default_id is None:
        # ApplicationSettings normally prevents this state, but
        # preserve fail-closed behavior for direct callers.
        return StartupSelection(
            companion=None,
            reason="default_missing",
        )

    companion = profiles.get(
        default_id
    )

    if companion is None:
        return StartupSelection(
            companion=None,
            reason="default_unavailable",
        )

    return StartupSelection(
        companion=companion,
        reason="default",
    )
