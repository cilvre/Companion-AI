from dataclasses import replace
from datetime import (
    datetime,
    timedelta,
    timezone,
)
import json
from pathlib import Path
import stat
from uuid import uuid4

import pytest

import app.creator.creator_draft_storage as storage_module

from app.creator.creator_draft import (
    CreatorDraft,
    CreatorDraftSessionState,
)
from app.creator.creator_draft_storage import (
    CREATOR_DRAFT_FILENAME,
    CreatorDraftStorageError,
    CreatorDraftStore,
)
from app.creator.section_synthesis import (
    SectionSynthesisState,
)
from app.paths import (
    creator_drafts_dir,
)


def make_draft(
    *,
    draft_id=None,
    display_name=None,
    minute=0,
):
    answers = ()

    if display_name is not None:
        answers = (
            (
                "display_name",
                display_name,
            ),
        )

    created_at = datetime(
        2026,
        9,
        18,
        16,
        0,
        tzinfo=timezone.utc,
    )

    return CreatorDraft(
        draft_id=(
            draft_id
            or str(
                uuid4()
            )
        ),
        created_at=created_at,
        updated_at=(
            created_at
            + timedelta(
                minutes=minute
            )
        ),
        display_name=display_name,
        session=(
            CreatorDraftSessionState(
                current_stage_id="basics",
                current_question_id=None,
                answers=answers,
            )
        ),
        revisions=(),
        synthesis_state=(
            SectionSynthesisState
            .empty()
        ),
    )


def test_creator_drafts_dir_uses_application_data_home(
    monkeypatch,
    tmp_path,
):
    data_home = (
        tmp_path
        / "application-data"
    )

    monkeypatch.setenv(
        "COMPANION_DATA_HOME",
        str(
            data_home
        ),
    )

    assert (
        creator_drafts_dir()
        == (
            data_home
            / "creator-drafts"
        )
    )


def test_creator_draft_store_saves_and_loads_round_trip(
    tmp_path,
):
    store = CreatorDraftStore(
        tmp_path
        / "creator-drafts"
    )

    draft = make_draft(
        display_name="Rowan Vale",
    )

    returned = store.save(
        draft
    )

    assert returned == draft

    path = (
        store.root
        / draft.draft_id
        / CREATOR_DRAFT_FILENAME
    )

    assert path.is_file()

    assert (
        store.load(
            draft.draft_id
        )
        == draft
    )

    payload = json.loads(
        path.read_text(
            encoding="utf-8"
        )
    )

    assert (
        payload[
            "draft_id"
        ]
        == draft.draft_id
    )

    assert (
        payload[
            "display_name"
        ]
        == "Rowan Vale"
    )


import os
import pytest
@pytest.mark.skipif(os.name == "nt", reason="POSIX chmod semantics are not enforced on NTFS")
def test_creator_draft_store_uses_private_permissions(
    tmp_path,
):
    store = CreatorDraftStore(
        tmp_path
        / "creator-drafts"
    )

    draft = make_draft()

    store.save(
        draft
    )

    draft_dir = (
        store.root
        / draft.draft_id
    )

    path = (
        draft_dir
        / CREATOR_DRAFT_FILENAME
    )

    assert (
        stat.S_IMODE(
            store.root.stat().st_mode
        )
        == 0o700
    )

    assert (
        stat.S_IMODE(
            draft_dir.stat().st_mode
        )
        == 0o700
    )

    assert (
        stat.S_IMODE(
            path.stat().st_mode
        )
        == 0o600
    )


def test_failed_atomic_replace_preserves_previous_draft(
    monkeypatch,
    tmp_path,
):
    store = CreatorDraftStore(
        tmp_path
        / "creator-drafts"
    )

    original = make_draft(
        display_name="Rowan Vale",
    )

    store.save(
        original
    )

    path = (
        store.root
        / original.draft_id
        / CREATOR_DRAFT_FILENAME
    )

    before = path.read_text(
        encoding="utf-8"
    )

    changed = replace(
        original,
        updated_at=(
            original.updated_at
            + timedelta(
                minutes=5
            )
        ),
        consecutive_synthesis_failures=1,
    )

    def fail_replace(
        _source,
        _target,
    ):
        raise OSError(
            "simulated replace failure"
        )

    monkeypatch.setattr(
        storage_module.os,
        "replace",
        fail_replace,
    )

    with pytest.raises(
        OSError,
        match="simulated replace failure",
    ):
        store.save(
            changed
        )

    assert (
        path.read_text(
            encoding="utf-8"
        )
        == before
    )

    temporary_files = list(
        path.parent.glob(
            ".creation.json.*.tmp"
        )
    )

    assert temporary_files == []


def test_creator_draft_store_lists_newest_first(
    tmp_path,
):
    store = CreatorDraftStore(
        tmp_path
        / "creator-drafts"
    )

    older = make_draft(
        display_name="Older Draft",
        minute=2,
    )

    newer = make_draft(
        display_name="Newer Draft",
        minute=9,
    )

    store.save(
        older
    )

    store.save(
        newer
    )

    drafts = store.list()

    assert [
        draft.draft_id
        for draft
        in drafts
    ] == [
        newer.draft_id,
        older.draft_id,
    ]


def test_creator_draft_store_does_not_silently_skip_corrupt_draft(
    tmp_path,
):
    store = CreatorDraftStore(
        tmp_path
        / "creator-drafts"
    )

    draft_id = str(
        uuid4()
    )

    draft_dir = (
        store.root
        / draft_id
    )

    draft_dir.mkdir(
        parents=True
    )

    (
        draft_dir
        / CREATOR_DRAFT_FILENAME
    ).write_text(
        "{ definitely not json",
        encoding="utf-8",
    )

    with pytest.raises(
        CreatorDraftStorageError,
        match="invalid JSON",
    ):
        store.list()


def test_creator_draft_store_rejects_unexpected_root_entry(
    tmp_path,
):
    store = CreatorDraftStore(
        tmp_path
        / "creator-drafts"
    )

    store.root.mkdir(
        parents=True
    )

    (
        store.root
        / "not-a-draft"
    ).mkdir()

    with pytest.raises(
        CreatorDraftStorageError,
        match="Unexpected entry",
    ):
        store.list()


def test_creator_draft_store_rejects_path_traversal_id(
    tmp_path,
):
    store = CreatorDraftStore(
        tmp_path
        / "creator-drafts"
    )

    with pytest.raises(
        ValueError,
        match="UUID",
    ):
        store.load(
            "../../companions"
        )

    with pytest.raises(
        ValueError,
        match="UUID",
    ):
        store.delete(
            "../other"
        )


def test_creator_draft_store_rejects_mismatched_record_id(
    tmp_path,
):
    store = CreatorDraftStore(
        tmp_path
        / "creator-drafts"
    )

    draft = make_draft()

    store.save(
        draft
    )

    other_id = str(
        uuid4()
    )

    other_dir = (
        store.root
        / other_id
    )

    other_dir.mkdir()

    source = (
        store.root
        / draft.draft_id
        / CREATOR_DRAFT_FILENAME
    )

    target = (
        other_dir
        / CREATOR_DRAFT_FILENAME
    )

    target.write_text(
        source.read_text(
            encoding="utf-8"
        ),
        encoding="utf-8",
    )

    with pytest.raises(
        CreatorDraftStorageError,
        match="does not match",
    ):
        store.load(
            other_id
        )


def test_creator_draft_store_delete_removes_only_requested_draft(
    tmp_path,
):
    store = CreatorDraftStore(
        tmp_path
        / "creator-drafts"
    )

    first = make_draft(
        display_name="First Draft",
    )

    second = make_draft(
        display_name="Second Draft",
        minute=1,
    )

    store.save(
        first
    )

    store.save(
        second
    )

    store.delete(
        first.draft_id
    )

    assert not (
        store.root
        / first.draft_id
    ).exists()

    assert (
        store.load(
            second.draft_id
        )
        == second
    )


def test_creator_draft_store_delete_missing_is_deterministic(
    tmp_path,
):
    store = CreatorDraftStore(
        tmp_path
        / "creator-drafts"
    )

    missing = str(
        uuid4()
    )

    with pytest.raises(
        FileNotFoundError,
        match="does not exist",
    ):
        store.delete(
            missing
        )


def test_creator_draft_store_missing_load_is_deterministic(
    tmp_path,
):
    store = CreatorDraftStore(
        tmp_path
        / "creator-drafts"
    )

    missing = str(
        uuid4()
    )

    with pytest.raises(
        FileNotFoundError,
        match="does not exist",
    ):
        store.load(
            missing
        )
