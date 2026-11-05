from app.config import COMPANION_DISPLAY_NAME
from app.memory import init_memory
from app.session import ACTIVE_SESSION
from app.output import AUDIO_OUTPUT
from app.voice import (
    vad,
    transcribe,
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

            turn = ACTIVE_SESSION.submit(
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

            if turn.response_text:
                AUDIO_OUTPUT.speak(
                    turn.response_text,
                    emotion=turn.emotion,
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
