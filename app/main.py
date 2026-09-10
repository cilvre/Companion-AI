from app.memory import (
    init_memory,
    extract_memories,
    process_memory_command,
)

from app.voice import (
    vad,
    transcribe,
    speak_ava,
    record_microphone,
)

from app.conversation import (
    ask_ava,
    process_conversation_command,
)

def main():

    init_memory()

    print(
        "\n======================================"
    )
    print(
        "        Ava Companion"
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
                print("Ava: Okay. I'll forget that.")
                print()
                continue

            conversation_command = process_conversation_command(user_text)

            if conversation_command == "one_sentence_mode_enabled":
                print("Ava: One sentence mode enabled.")
                print()
                continue

            if conversation_command == "one_sentence_mode_disabled":
                print("Ava: Normal mode enabled.")
                print()
                continue

            # ------------------------------------------------
            # Ask Ava.
            # ------------------------------------------------

            answer = ask_ava(
                user_text
            )

            if not answer:

                print(
                    "Ava did not return a response. "
                    "Continuing to listen..."
                )

                continue

            # ------------------------------------------------
            # Extract persistent memories.
            #
            # User memories are saved directly.
            # Ava/Shared candidates are saved as PENDING.
            # This occurs after Ava responds so the extraction
            # process does not interfere with her normal response.
            # ------------------------------------------------

            from app.memory import extract_user_memories, extract_memories
            extract_user_memories(user_text)
            extract_memories(user_text, answer)


            print(
                f"\nAva: {answer}"
            )

            # ------------------------------------------------
            # Speak response through AllTalk.
            # ------------------------------------------------

            speak_ava(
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
