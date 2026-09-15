import os
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent.parent


def companion_definitions_dir() -> Path:
    configured = os.environ.get(
        "COMPANION_DEFINITIONS_DIR"
    )

    if configured:
        return Path(configured).expanduser().resolve()

    return PROJECT_ROOT / "companions"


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


def runtime_data_dir() -> Path:
    return companion_data_home() / "runtime"


def companion_settings_path() -> Path:
    return (
        PROJECT_ROOT
        / "config"
        / "companion.toml"
    )


def application_settings_path() -> Path:
    return companion_data_home() / "settings.json"
