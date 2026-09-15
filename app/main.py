from app.config import COMPANION_DISPLAY_NAME
from app.memory import init_memory
from app.interaction import process_companion_turn
from app.voice import (
    vad,
    transcribe,
    speak_companion,
    record_microphone,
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

            turn = process_companion_turn(
                user_text,
                source="voice",
            )

            if turn.kind == "empty":
                print(
                    "I didn't hear anything."
                )
                continue

            if turn.kind == "no_response":
                print(
                    f"{COMPANION_DISPLAY_NAME} did not return "
                    "a response. Continuing to listen..."
                )
                continue

            if turn.response_text:
                print(
                    f"\n{COMPANION_DISPLAY_NAME}: "
                    f"{turn.response_text}"
                )

            if turn.should_speak:
                speak_companion(
                    turn.response_text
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
