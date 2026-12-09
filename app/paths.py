import os
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent.parent


def companion_definitions_dir() -> Path:
    """Directory holding per-companion definition folders.

    Resolution order:
    1. COMPANION_DEFINITIONS_DIR override (tests, unusual layouts).
    2. <data_home>/definitions - the canonical home for companion
       data; survives repo clones and clean checkouts.
    3. <repo>/companions - legacy fallback so older site layouts
       keep working until their definitions are moved.
    """
    configured = os.environ.get(
        "COMPANION_DEFINITIONS_DIR"
    )

    if configured:
        return Path(configured).expanduser().resolve()

    site = companion_data_home() / "definitions"
    if site.is_dir():
        return site

    return PROJECT_ROOT / "companions"


def companion_site_definitions_dir() -> Path:
    """Canonical per-site definitions dir: <data_home>/definitions."""
    return companion_data_home() / "definitions"


def companion_data_home() -> Path:
    configured = os.environ.get(
        "COMPANION_DATA_HOME"
    )

    if configured:
        return Path(configured).expanduser().resolve()

    xdg_data_home = os.environ.get(
        "XDG_DATA_HOME"
    )

    if xdg_data_home:
        return (
            Path(xdg_data_home)
            .expanduser()
            .resolve()
            / "companion-ai"
        )

    return (
        Path.home()
        / ".local"
        / "share"
        / "companion-ai"
    )


def companion_data_dir(
    companion_id: str,
) -> Path:
    return (
        companion_data_home()
        / "companions"
        / companion_id
    )


def creator_drafts_dir() -> Path:
    return (
        companion_data_home()
        / "creator-drafts"
    )


def runtime_data_dir() -> Path:
    return companion_data_home() / "runtime"


def application_settings_path() -> Path:
    return companion_data_home() / "settings.json"
