import argparse
import importlib
import os

from app.application_settings import (
    APPLICATION_SETTINGS,
)
from app.companion import discover_companions
from app.startup_selection import (
    resolve_startup_companion,
)


def _memory_module():
    """
    Import active-companion memory code only after bootstrap has
    established COMPANION_ACTIVE_ID.
    """
    return importlib.import_module(
        "app.memory"
    )


def get_pending_memory_records():
    return (
        _memory_module()
        .get_pending_memory_records()
    )


def approve_memory(
    category,
    key,
    value,
    *,
    source,
    memory_id,
):
    return (
        _memory_module()
        .approve_memory(
            category,
            key,
            value,
            source=source,
            memory_id=memory_id,
        )
    )


def reject_memory(
    category,
    key,
    value,
    *,
    source,
    memory_id,
):
    return (
        _memory_module()
        .reject_memory(
            category,
            key,
            value,
            source=source,
            memory_id=memory_id,
        )
    )


def _management_companion(
    requested_id=None,
):
    companions = discover_companions()

    if requested_id is not None:
        companion = next(
            (
                candidate
                for candidate in companions
                if candidate.id == requested_id
            ),
            None,
        )

        if companion is None:
            raise ValueError(
                "Requested companion is not available: "
                f"{requested_id!r}"
            )

        return companion

    selection = resolve_startup_companion(
        APPLICATION_SETTINGS.state(),
        companions,
    )

    if selection.companion is not None:
        return selection.companion

    if len(companions) == 1:
        return companions[0]

    if not companions:
        raise ValueError(
            "No companions are available."
        )

    raise ValueError(
        "Multiple companions are available. "
        "Use --companion ID."
    )


def _activate_companion(
    companion,
):
    os.environ[
        "COMPANION_ACTIVE_ID"
    ] = companion.id


def main():
    parser = argparse.ArgumentParser(
        description=(
            "Companion Memory Management Tool"
        )
    )

    parser.add_argument(
        "--list",
        action="store_true",
        help=(
            "List pending memory proposals "
            "and exit"
        ),
    )

    parser.add_argument(
        "--companion",
        metavar="ID",
        help=(
            "Manage memory for this companion. "
            "Required when no companion can be "
            "selected unambiguously."
        ),
    )

    args = parser.parse_args()

    try:
        companion = _management_companion(
            args.companion
        )
    except ValueError as exc:
        parser.error(
            str(exc)
        )

    _activate_companion(
        companion
    )

    if args.list:
        pending = get_pending_memory_records()

        if not pending:
            print(
                "No pending memory proposals found."
            )
            return

        print("Pending Proposals:")

        for (
            source,
            memory_id,
            category,
            key,
            value,
        ) in pending:
            print(
                f"ID: {memory_id} "
                f"| Source: {source} "
                f"| Category: {category} "
                f"| Key: {key} "
                f"| Value: {value}"
            )

        return

    print(
        "\n======================================"
    )
    print(
        "    Companion Memory Management Tool"
    )
    print(
        "======================================\n"
    )

    print(
        f"Companion: "
        f"{companion.display_name}\n"
    )

    while True:
        pending = get_pending_memory_records()

        if not pending:
            print(
                "No pending memory proposals found."
            )
            break

        print("Pending Proposals:")

        for index, (
            source,
            memory_id,
            category,
            key,
            value,
        ) in enumerate(pending):
            print(
                f"[{index}] {source}: "
                f"{category} / {key}: {value}"
            )

        print("\nOptions:")
        print(
            "  (number) - Approve proposal"
        )
        print(
            "  r (number) - Reject proposal"
        )
        print("  q - Quit")

        choice = input(
            "\nChoice: "
        ).strip().lower()

        if choice == "q":
            break

        try:
            if choice.startswith("r "):
                index = int(
                    choice[2:]
                )

                (
                    source,
                    memory_id,
                    category,
                    key,
                    value,
                ) = pending[index]

                if reject_memory(
                    category,
                    key,
                    value,
                    source=source,
                    memory_id=memory_id,
                ):
                    print(
                        f"Rejected: {key}"
                    )
                else:
                    print(
                        "Failed to reject."
                    )

            elif choice.isdigit():
                index = int(
                    choice
                )

                (
                    source,
                    memory_id,
                    category,
                    key,
                    value,
                ) = pending[index]

                if approve_memory(
                    category,
                    key,
                    value,
                    source=source,
                    memory_id=memory_id,
                ):
                    print(
                        f"Approved: {key}"
                    )
                else:
                    print(
                        "Failed to approve."
                    )

            else:
                print(
                    "Invalid input."
                )

        except (
            ValueError,
            IndexError,
        ):
            print(
                "Invalid index."
            )


if __name__ == "__main__":
    main()
