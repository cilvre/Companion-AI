#!/usr/bin/env python3

from app.companion_creation import (
    CompanionCreationConflict,
    SeedMemory,
    create_companion,
)
from app.companion_questionnaire import (
    CompanionQuestionnaireAnswers,
    questionnaire_to_seed,
)


def ask_required(prompt):
    while True:
        value = input(prompt).strip()

        if value:
            return value

        print("A value is required.")


def ask_optional(prompt):
    value = input(prompt).strip()
    return value or None


def ask_yes_no(prompt, *, default=False):
    suffix = " [Y/n]: " if default else " [y/N]: "

    while True:
        value = input(prompt + suffix).strip().lower()

        if not value:
            return default

        if value in ("y", "yes"):
            return True

        if value in ("n", "no"):
            return False

        print("Please enter y or n.")


def ask_text_list(title):
    print()
    print(title)
    print(
        "Enter one item per line. "
        "Press Enter on a blank line when finished."
    )

    values = []

    while True:
        value = input("> ").strip()

        if not value:
            break

        values.append(value)

    return values


def ask_seed_memories(title):
    print()
    print(title)

    if not ask_yes_no(
        "Add any?",
        default=False,
    ):
        return []

    memories = []

    while True:
        print()

        category = ask_required(
            "Category: "
        )

        key = ask_required(
            "Key: "
        )

        value = ask_required(
            "Value: "
        )

        memories.append(
            SeedMemory(
                category,
                key,
                value,
            )
        )

        if not ask_yes_no(
            "Add another?",
            default=False,
        ):
            break

    return memories


def collect_answers():
    print()
    print("Companion AI Creator")
    print("====================")
    print()

    companion_id = ask_required(
        "Companion ID "
        "(example: rowan): "
    )

    display_name = ask_required(
        "Display name: "
    )

    print()
    print(
        "Describe who this companion is in a few "
        "sentences."
    )

    identity_summary = ask_required(
        "Identity summary: "
    )

    personality_traits = ask_text_list(
        "Personality traits"
    )

    conversation_style = ask_text_list(
        "Conversation style preferences"
    )

    relationship_guidance = ask_text_list(
        "Relationship guidance"
    )

    print()
    print("Voice")
    print("Leave blank if not configured yet.")

    voice_provider = ask_optional(
        "Voice provider: "
    )

    voice_name = ask_optional(
        "Voice name/file: "
    )

    user_memories = ask_seed_memories(
        "Initial user memories"
    )

    companion_memories = ask_seed_memories(
        "Initial companion canon"
    )

    shared_memories = ask_seed_memories(
        "Initial shared history"
    )

    return CompanionQuestionnaireAnswers(
        id=companion_id,
        display_name=display_name,
        identity_summary=identity_summary,
        personality_traits=personality_traits,
        conversation_style=conversation_style,
        relationship_guidance=relationship_guidance,
        voice_provider=voice_provider,
        voice_name=voice_name,
        user_memories=user_memories,
        companion_memories=(
            companion_memories
        ),
        shared_memories=shared_memories,
    )


def show_summary(answers):
    print()
    print("Creation Summary")
    print("================")
    print(
        f"ID: {answers.id}"
    )
    print(
        f"Display name: "
        f"{answers.display_name}"
    )
    print(
        f"Identity: "
        f"{answers.identity_summary}"
    )

    print(
        "Personality traits:",
        len(answers.personality_traits),
    )

    print(
        "Conversation style items:",
        len(answers.conversation_style),
    )

    print(
        "Relationship guidance items:",
        len(answers.relationship_guidance),
    )

    print(
        "User memories:",
        len(answers.user_memories),
    )

    print(
        "Companion memories:",
        len(answers.companion_memories),
    )

    print(
        "Shared memories:",
        len(answers.shared_memories),
    )

    if answers.voice_provider:
        print(
            "Voice provider:",
            answers.voice_provider,
        )

    if answers.voice_name:
        print(
            "Voice:",
            answers.voice_name,
        )


def main():
    try:
        answers = collect_answers()

        show_summary(answers)

        print()

        if not ask_yes_no(
            "Create this companion?",
            default=False,
        ):
            print(
                "Creation cancelled. "
                "Nothing was written."
            )
            return 0

        seed = questionnaire_to_seed(
            answers
        )

        profile = create_companion(
            seed
        )

    except (
        ValueError,
        TypeError,
        CompanionCreationConflict,
    ) as exc:
        print()
        print(
            f"Creation failed: {exc}"
        )
        return 1

    print()
    print("Companion created successfully.")
    print(
        "ID:",
        profile.id,
    )
    print(
        "Definition:",
        profile.definition_dir,
    )
    print(
        "Data:",
        profile.data_dir,
    )
    print()
    print(
        "The active companion was not changed."
    )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
