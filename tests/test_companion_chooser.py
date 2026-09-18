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
from app.creator.catalog import (
    DEFAULT_CREATOR_QUESTIONNAIRE,
)
from app.creator.section_synthesis import (
    SectionSynthesisState,
)
from app.creator.session import (
    CreationSession,
)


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


def test_creator_start_initializes_separate_creator_state(
    chooser_server,
):
    payload = post_json(
        chooser_server,
        "/api/creator/start",
        {},
    )

    assert payload == {
        "creator": {
            "started": True,
        }
    }

    creator_state = (
        chooser_server
        .chooser_state
        .creator_state()
    )

    session = creator_state.session()

    assert isinstance(
        session,
        CreationSession,
    )

    assert (
        session.questionnaire
        is DEFAULT_CREATOR_QUESTIONNAIRE
    )

    assert creator_state.revisions() == {}

    assert isinstance(
        creator_state.synthesis_state(),
        SectionSynthesisState,
    )

    # Entering creation is not companion selection.
    assert (
        chooser_server
        .chooser_state
        .selected_companion()
        is None
    )

    assert (
        chooser_server
        .chooser_state
        .wait_for_selection(
            timeout=0
        )
        is None
    )


def test_starting_creator_again_resets_creation_attempt(
    chooser_server,
):
    post_json(
        chooser_server,
        "/api/creator/start",
        {},
    )

    creator_state = (
        chooser_server
        .chooser_state
        .creator_state()
    )

    first_session = (
        creator_state.session()
    )

    first_synthesis_state = (
        creator_state.synthesis_state()
    )

    post_json(
        chooser_server,
        "/api/creator/start",
        {},
    )

    assert (
        creator_state.session()
        is not first_session
    )

    assert (
        creator_state.synthesis_state()
        is not first_synthesis_state
    )

    assert creator_state.revisions() == {}


def test_creator_page_requires_started_creator(
    chooser_server,
):
    with pytest.raises(
        HTTPError,
    ) as exc_info:
        urlopen(
            server_url(
                chooser_server,
                "/creator",
            ),
            timeout=2,
        )

    assert exc_info.value.code == 409


def test_creator_page_is_served_after_start(
    chooser_server,
):
    post_json(
        chooser_server,
        "/api/creator/start",
        {},
    )

    with urlopen(
        server_url(
            chooser_server,
            "/creator",
        ),
        timeout=2,
    ) as response:
        html = (
            response
            .read()
            .decode("utf-8")
        )

    assert "Create a companion" in html
    assert "creator-stage-title" in html
    assert "/creator.js" in html


def test_chooser_javascript_enters_creator_via_api(
    chooser_server,
):
    with urlopen(
        server_url(
            chooser_server,
            "/chooser.js",
        ),
        timeout=2,
    ) as response:
        javascript = (
            response
            .read()
            .decode("utf-8")
        )

    assert "/api/creator/start" in javascript
    assert 'window.location.assign(' in javascript
    assert '"/creator"' in javascript


def test_creator_state_requires_started_creator(
    chooser_server,
):
    with pytest.raises(
        HTTPError,
    ) as exc_info:
        urlopen(
            server_url(
                chooser_server,
                "/api/creator/state",
            ),
            timeout=2,
        )

    assert exc_info.value.code == 409


def test_creator_state_exposes_current_questionnaire_section(
    chooser_server,
):
    post_json(
        chooser_server,
        "/api/creator/start",
        {},
    )

    payload = read_json(
        chooser_server,
        "/api/creator/state",
    )

    creator = payload[
        "creator"
    ]

    assert creator[
        "started"
    ] is True

    assert creator[
        "stage"
    ][
        "id"
    ] == "basics"

    assert creator[
        "current_question_id"
    ] == "display_name"

    assert creator[
        "section_progress"
    ][
        "resolved_questions"
    ] == 0

    assert creator[
        "section_progress"
    ][
        "visible_questions"
    ] == len(
        creator[
            "questions"
        ]
    )

    assert creator[
        "questions"
    ]

    first = creator[
        "questions"
    ][0]

    assert first[
        "id"
    ] == "display_name"

    assert first[
        "kind"
    ] == "short_text"

    assert first[
        "required"
    ] is True

    assert first[
        "answered"
    ] is False

    assert first[
        "skipped"
    ] is False

    # Internal mapping and visibility mechanics are not API surface.
    assert "binding" not in first
    assert "condition" not in first


def test_creator_javascript_loads_read_only_state(
    chooser_server,
):
    with urlopen(
        server_url(
            chooser_server,
            "/creator.js",
        ),
        timeout=2,
    ) as response:
        javascript = (
            response
            .read()
            .decode("utf-8")
        )

    assert "/api/creator/state" in javascript
    assert "renderCreatorState" in javascript

    # Mutation arrives in a later commit.
    assert "/api/creator/answer" not in javascript
    assert "/api/creator/continue" not in javascript

