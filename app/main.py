from app.config import COMPANION_DISPLAY_NAME
from app.memory import (
    init_memory,
    extract_memories,
    process_memory_command,
)

from app.voice import (
    vad,
    transcribe,
    speak_companion,
    record_microphone,
)

from app.conversation import (
    ask_companion,
    process_conversation_command,
)


def main():

    init_memory()

    print(
        "\n======================================"
    )
    print(
        f"        {COMPANION_DISPLAY_NAME} Companion"
    )
    print(
        "======================================"
    )

    while True:

        try:

            if not record_microphone(vad):
                continue

            user_text = transcribe()

            print(
                f"\nYou: {user_text}"
            )

            if not user_text:

                print(
                    "I didn't hear anything."
                )

                continue

            # ------------------------------------------------
            # Explicit memory deletion.
            # ------------------------------------------------

            if process_memory_command(user_text):
                print(
                    f"{COMPANION_DISPLAY_NAME}: "
                    "Okay. I'll forget that."
                )
                print()
                continue

            conversation_command = process_conversation_command(
                user_text
            )

            if conversation_command == "one_sentence_mode_enabled":
                print(
                    f"{COMPANION_DISPLAY_NAME}: "
                    "One sentence mode enabled."
                )
                print()
                continue

            if conversation_command == "one_sentence_mode_disabled":
                print(
                    f"{COMPANION_DISPLAY_NAME}: "
                    "Normal mode enabled."
                )
                print()
                continue

            # ------------------------------------------------
            # Ask companion.
            # ------------------------------------------------

            answer = ask_companion(
                user_text
            )

            if not answer:

                print(
                    f"{COMPANION_DISPLAY_NAME} did not return "
                    "a response. Continuing to listen..."
                )

                continue

            # ------------------------------------------------
            # Extract persistent memories.
            #
            # User memories are saved directly.
            # Companion/shared candidates are saved as PENDING.
            # This occurs after the companion responds so memory
            # extraction does not interfere with the response.
            # ------------------------------------------------

            from app.memory import (
                extract_user_memories,
                extract_memories,
            )

            extract_user_memories(user_text)
            extract_memories(user_text, answer)

            print(
                f"\n{COMPANION_DISPLAY_NAME}: {answer}"
            )

            # ------------------------------------------------
            # Speak response through AllTalk.
            # ------------------------------------------------

            speak_companion(
                answer
            )

        except KeyboardInterrupt:

            print(
                "\nGoodbye!"
            )

            break

        except Exception as exc:

            print(
                f"\nERROR: {exc}\n"
            )


if __name__ == "__main__":
    main()
