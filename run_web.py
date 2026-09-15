import os

from app.memory import init_memory
from app.web_server import create_server


def main():
    init_memory()

    host = os.environ.get(
        "COMPANION_WEB_HOST",
        "127.0.0.1",
    )

    port = int(
        os.environ.get(
            "COMPANION_WEB_PORT",
            "8765",
        )
    )

    server = create_server(
        host=host,
        port=port,
    )

    print()
    print("Companion AI web interface")
    print(
        f"http://{host}:{server.server_port}"
    )
    print("Press Ctrl+C to stop.")
    print()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping Companion AI...")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
