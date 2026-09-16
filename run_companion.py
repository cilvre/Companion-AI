import importlib
import os

from app.application_settings import (
    APPLICATION_SETTINGS,
)
from app.companion import discover_companions
from app.startup_selection import (
    resolve_startup_companion,
)


def _choose_terminal_companion(
    companions,
    *,
    input_fn=input,
    output_fn=print,
):
    if not companions:
        raise RuntimeError(
            "No companions are available. "
            "Create one before starting Companion AI."
        )

    output_fn()
    output_fn("Choose a companion:")
    output_fn()

    for index, companion in enumerate(
        companions,
        start=1,
    ):
        output_fn(
            f"  {index}. "
            f"{companion.display_name}"
        )

    output_fn()
    output_fn("  q. Quit")
    output_fn()

    while True:
        choice = input_fn(
            "Companion: "
        ).strip()

        if choice.lower() == "q":
            return None

        try:
            index = int(choice)
        except ValueError:
            output_fn(
                "Enter a companion number or q."
            )
            continue

        if not 1 <= index <= len(companions):
            output_fn(
                "That companion number is not available."
            )
            continue

        return companions[index - 1]


def _activate_companion(
    companion,
):
    os.environ[
        "COMPANION_ACTIVE_ID"
    ] = companion.id


def main():
    companions = discover_companions()

    selection = resolve_startup_companion(
        APPLICATION_SETTINGS.state(),
        companions,
    )

    companion = selection.companion

    if companion is None:
        companion = _choose_terminal_companion(
            companions
        )

    if companion is None:
        return

    _activate_companion(
        companion
    )

    # app.main imports app.config, memory, session, voice, and output.
    # Import it only after the active companion has been established.
    runtime = importlib.import_module(
        "app.main"
    )

    runtime.main()


if __name__ == "__main__":
    main()
