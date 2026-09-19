import os

from app.companion import discover_companions
from app.creator.creator_draft_storage import (
    CreatorDraftStore,
)
from app.paths import (
    companion_data_home,
    companion_definitions_dir,
    creator_drafts_dir,
)


def test_default_companion_storage_is_test_local(
    tmp_path,
):
    definitions_dir = (
        companion_definitions_dir()
    )

    data_home = companion_data_home()

    drafts_dir = creator_drafts_dir()

    assert definitions_dir.is_relative_to(
        tmp_path
    )

    assert data_home.is_relative_to(
        tmp_path
    )

    assert drafts_dir.is_relative_to(
        tmp_path
    )

    assert drafts_dir == (
        data_home
        / "creator-drafts"
    )

    assert (
        CreatorDraftStore().root
        == drafts_dir
    )

    active_id = os.environ[
        "COMPANION_ACTIVE_ID"
    ]

    companions = discover_companions()

    active = next(
        companion
        for companion
        in companions
        if companion.id == active_id
    )

    assert active.definition_dir.is_relative_to(
        tmp_path
    )

    assert active.data_dir.is_relative_to(
        tmp_path
    )
