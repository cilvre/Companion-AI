from app.memory import (
    approve_memory,
    get_pending_memory_records,
    reject_memory,
)
import argparse


def main():
    parser = argparse.ArgumentParser(
        description="Companion Memory Management Tool"
    )
    parser.add_argument(
        "--list", action="store_true", help="List pending memory proposals and exit"
    )
    args = parser.parse_args()

    if args.list:
        pending = get_pending_memory_records()
        if not pending:
            print("No pending memory proposals found.")
            return

        print("Pending Proposals:")
        for source, memory_id, category, key, value in pending:
            print(f"ID: {memory_id} | Source: {source} | Category: {category} | Key: {key} | Value: {value}")
        return

    print("\n======================================")
    print("    Companion Memory Management Tool")
    print("======================================\n")

    while True:
        pending = get_pending_memory_records()

        if not pending:
            print("No pending memory proposals found.")
            break

        print("Pending Proposals:")

        for i, (
            source,
            memory_id,
            category,
            key,
            value,
        ) in enumerate(pending):
            print(
                f"[{i}] {source}: "
                f"{category} / {key}: {value}"
            )

        print("\nOptions:")
        print("  (number) - Approve proposal")
        print("  r (number) - Reject proposal")
        print("  q - Quit")

        choice = input("\nChoice: ").strip().lower()

        if choice == "q":
            break

        try:
            if choice.startswith("r "):
                idx = int(choice[2:])

                (
                    source,
                    memory_id,
                    category,
                    key,
                    value,
                ) = pending[idx]

                if reject_memory(
                    category,
                    key,
                    value,
                    source=source,
                    memory_id=memory_id,
                ):
                    print(f"Rejected: {key}")
                else:
                    print("Failed to reject.")

            elif choice.isdigit():
                idx = int(choice)

                (
                    source,
                    memory_id,
                    category,
                    key,
                    value,
                ) = pending[idx]

                if approve_memory(
                    category,
                    key,
                    value,
                    source=source,
                    memory_id=memory_id,
                ):
                    print(f"Approved: {key}")
                else:
                    print("Failed to approve.")

            else:
                print("Invalid input.")

        except (ValueError, IndexError):
            print("Invalid index.")


if __name__ == "__main__":
    main()
