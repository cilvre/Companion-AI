import ast
import json
from pathlib import Path
from threading import Thread
from urllib.error import HTTPError
from urllib.request import (
    Request,
    urlopen,
)

import pytest

import app.companion_chooser as chooser
from app.companion import CompanionProfile


def make_profile(
    tmp_path,
    companion_id,
    display_name,
    *,
    avatar=False,
):
    definition_dir = (
        tmp_path
        / "definitions"
        / companion_id
    )

    data_dir = (
        tmp_path
        / "data"
        / companion_id
    )

    definition_dir.mkdir(
        parents=True
    )

    avatar_path = None

    if avatar:
        avatar_path = (
            definition_dir
            / "avatar.png"
        )

        avatar_path.write_bytes(
            b"test-avatar"
        )

    return CompanionProfile(
        id=companion_id,
        display_name=display_name,
        definition_dir=definition_dir,
        data_dir=data_dir,
        default_avatar=avatar_path,
    )


@pytest.fixture
def chooser_server(tmp_path):
    profiles = [
        make_profile(
            tmp_path,
            "rowan",
            "Rowan",
        ),
        make_profile(
            tmp_path,
            "ember",
            "Ember",
            avatar=True,
        ),
    ]

    server = (
        chooser.create_companion_chooser_server(
            profiles,
            host="127.0.0.1",
            port=0,
        )
    )

    thread = Thread(
        target=server.serve_forever,
        daemon=True,
    )

    thread.start()

    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def server_url(
    server,
    path,
):
    return (
        f"http://127.0.0.1:"
        f"{server.server_port}"
        f"{path}"
    )


def read_json(
    server,
    path,
):
    with urlopen(
        server_url(
            server,
            path,
        ),
        timeout=2,
    ) as response:
        return json.loads(
            response.read()
        )


def post_json(
    server,
    path,
    payload,
):
    request = Request(
        server_url(
            server,
            path,
        ),
        data=json.dumps(
            payload
        ).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
        },
        method="POST",
    )

    with urlopen(
        request,
        timeout=2,
    ) as response:
        return json.loads(
            response.read()
        )


def test_chooser_module_has_no_active_runtime_imports():
    source = Path(
        chooser.__file__
    ).read_text(
        encoding="utf-8"
    )

    tree = ast.parse(
        source
    )

    imported_modules = set()

    for node in ast.walk(tree):
        if isinstance(
            node,
            ast.Import,
        ):
            imported_modules.update(
                alias.name
                for alias in node.names
            )

        elif isinstance(
            node,
            ast.ImportFrom,
        ):
            if node.module:
                imported_modules.add(
                    node.module
                )

    assert "app.config" not in imported_modules
    assert "app.memory" not in imported_modules
    assert "app.web_server" not in imported_modules


def test_companion_api_exposes_profiles(
    chooser_server,
):
    payload = read_json(
        chooser_server,
        "/api/companions",
    )

    assert payload == {
        "companions": [
            {
                "id": "ember",
                "display_name": "Ember",
                "has_avatar": True,
            },
            {
                "id": "rowan",
                "display_name": "Rowan",
                "has_avatar": False,
            },
        ]
    }


def test_chooser_page_contains_new_companion_card(
    chooser_server,
):
    with urlopen(
        server_url(
            chooser_server,
            "/",
        ),
        timeout=2,
    ) as response:
        html = (
            response
            .read()
            .decode("utf-8")
        )

    assert "Meet someone new" in html


def test_avatar_is_served_from_profile(
    chooser_server,
):
    with urlopen(
        server_url(
            chooser_server,
            "/api/avatar?companion_id=ember",
        ),
        timeout=2,
    ) as response:
        assert (
            response.read()
            == b"test-avatar"
        )


def test_select_companion_records_exact_profile(
    chooser_server,
):
    payload = post_json(
        chooser_server,
        "/api/select",
        {
            "companion_id": "rowan",
        },
    )

    assert payload == {
        "selected": {
            "id": "rowan",
            "display_name": "Rowan",
        }
    }

    selected = (
        chooser_server
        .chooser_state
        .selected_companion()
    )

    assert selected is not None
    assert selected.id == "rowan"


def test_unknown_selection_fails_closed(
    chooser_server,
):
    with pytest.raises(
        HTTPError,
    ) as exc_info:
        post_json(
            chooser_server,
            "/api/select",
            {
                "companion_id": "missing",
            },
        )

    assert exc_info.value.code == 404

    assert (
        chooser_server
        .chooser_state
        .selected_companion()
        is None
    )


def test_second_different_selection_is_rejected(
    chooser_server,
):
    post_json(
        chooser_server,
        "/api/select",
        {
            "companion_id": "rowan",
        },
    )

    with pytest.raises(
        HTTPError,
    ) as exc_info:
        post_json(
            chooser_server,
            "/api/select",
            {
                "companion_id": "ember",
            },
        )

    assert exc_info.value.code == 409

    assert (
        chooser_server
        .chooser_state
        .selected_companion()
        .id
        == "rowan"
    )


def test_empty_chooser_is_supported():
    server = (
        chooser.create_companion_chooser_server(
            [],
            host="127.0.0.1",
            port=0,
        )
    )

    thread = Thread(
        target=server.serve_forever,
        daemon=True,
    )

    thread.start()

    try:
        payload = read_json(
            server,
            "/api/companions",
        )

        assert payload == {
            "companions": []
        }
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
