from io import BytesIO
import json
import os
from pathlib import Path
from uuid import UUID
import wave

import pytest

from app.companion_chooser import (
    CompanionCreatorWebState,
)
from app.creator.creator_draft_storage import (
    CreatorDraftStore,
)
from app.creator.voice_candidate_storage import (
    CreatorVoiceCandidateStorageError,
    CreatorVoiceCandidateStore,
    VOICE_CANDIDATE_AUDIO_FILENAME,
    VOICE_CANDIDATE_CULL_THRESHOLD,
    VOICE_CANDIDATE_DIRECTORY,
    VOICE_CANDIDATE_METADATA_FILENAME,
    normalize_creator_voice_candidate_id,
)
from app.creator.voice_identity import (
    CreatorVoiceCandidateKind,
)


def wav_bytes():
    output = BytesIO()

    with wave.open(
        output,
        "wb",
    ) as wav:
        wav.setnchannels(
            1
        )

        wav.setsampwidth(
            2
        )

        wav.setframerate(
            24000
        )

        wav.writeframes(
            b"\x00\x00"
            * 240
        )

    return output.getvalue()


def draft_environment(
    tmp_path,
):
    draft_store = (
        CreatorDraftStore(
            tmp_path
            / "creator-drafts"
        )
    )

    creator = (
        CompanionCreatorWebState(
            None,
            draft_store=draft_store,
        )
    )

    creator.start()

    draft_id = (
        creator.draft_id()
    )

    assert draft_id is not None

    return (
        CreatorVoiceCandidateStore(
            draft_store
        ),
        draft_store,
        draft_id,
        (
            draft_store.root
            / draft_id
        ),
    )


def save_candidate(
    store,
    draft_id,
    *,
    label="Warm designed preview",
    kind="designed",
):
    return store.save_wav(
        draft_id,
        provider_id="qwen",
        kind=kind,
        label=label,
        content=wav_bytes(),
        reference_text=(
            "Hello. This is a short voice preview."
        ),
        language="English",
    )


def test_candidate_store_assigns_opaque_uuid_identity(
    tmp_path,
):
    (
        store,
        _draft_store,
        draft_id,
        _draft_dir,
    ) = draft_environment(
        tmp_path
    )

    stored = save_candidate(
        store,
        draft_id,
    )

    candidate = (
        stored
        .listing
        .candidate
    )

    assert str(
        UUID(
            candidate.candidate_id
        )
    ) == candidate.candidate_id

    assert (
        candidate.provider_id
        == "qwen"
    )

    assert (
        candidate.kind
        is CreatorVoiceCandidateKind.DESIGNED
    )

    assert (
        stored.listing.label
        == "Warm designed preview"
    )


def test_candidate_artifact_is_owned_by_creator_draft(
    tmp_path,
):
    (
        store,
        _draft_store,
        draft_id,
        draft_dir,
    ) = draft_environment(
        tmp_path
    )

    stored = save_candidate(
        store,
        draft_id,
    )

    candidate_id = (
        stored
        .listing
        .candidate
        .candidate_id
    )

    assert stored.audio_path == (
        draft_dir
        / VOICE_CANDIDATE_DIRECTORY
        / candidate_id
        / VOICE_CANDIDATE_AUDIO_FILENAME
    )

    assert (
        stored.audio_path
        .is_file()
    )


def test_candidate_round_trips_exact_source_material(
    tmp_path,
):
    (
        store,
        _draft_store,
        draft_id,
        _draft_dir,
    ) = draft_environment(
        tmp_path
    )

    created = save_candidate(
        store,
        draft_id,
    )

    restored = store.load(
        draft_id,
        (
            created
            .listing
            .candidate
            .candidate_id
        ),
    )

    assert (
        restored.listing
        == created.listing
    )

    assert (
        restored.reference_text
        == (
            "Hello. This is a short "
            "voice preview."
        )
    )

    assert (
        restored.language
        == "English"
    )

    assert (
        restored.media_type
        == "audio/wav"
    )

    assert (
        restored.audio_path
        .read_bytes()
        == wav_bytes()
    )


def test_candidate_metadata_contains_no_filesystem_path(
    tmp_path,
):
    (
        store,
        _draft_store,
        draft_id,
        draft_dir,
    ) = draft_environment(
        tmp_path
    )

    stored = save_candidate(
        store,
        draft_id,
    )

    candidate_id = (
        stored
        .listing
        .candidate
        .candidate_id
    )

    metadata_path = (
        draft_dir
        / VOICE_CANDIDATE_DIRECTORY
        / candidate_id
        / VOICE_CANDIDATE_METADATA_FILENAME
    )

    metadata = json.loads(
        metadata_path.read_text(
            encoding="utf-8"
        )
    )

    assert set(
        metadata
    ) == {
        "schema_version",
        "provider_id",
        "candidate_id",
        "kind",
        "label",
        "reference_text",
        "language",
        "media_type",
        "saved_at",
        "keep",
        "description",
    }

    encoded = json.dumps(
        metadata
    )

    assert str(
        draft_dir
    ) not in encoded

    assert "audio_path" not in encoded

    assert "path" not in metadata


def test_candidate_store_lists_only_draft_owned_inventory(
    tmp_path,
):
    (
        store,
        _draft_store,
        draft_id,
        _draft_dir,
    ) = draft_environment(
        tmp_path
    )

    assert (
        store.list(
            draft_id
        )
        == ()
    )

    second = save_candidate(
        store,
        draft_id,
        label="Zulu voice",
    )

    first = save_candidate(
        store,
        draft_id,
        label="Alpha voice",
    )

    inventory = store.list(
        draft_id
    )

    assert [
        item.listing.label
        for item in inventory
    ] == [
        "Alpha voice",
        "Zulu voice",
    ]

    assert {
        (
            item
            .listing
            .candidate
            .candidate_id
        )
        for item in inventory
    } == {
        (
            first
            .listing
            .candidate
            .candidate_id
        ),
        (
            second
            .listing
            .candidate
            .candidate_id
        ),
    }


def test_candidate_store_can_represent_clone_candidate_artifact(
    tmp_path,
):
    (
        store,
        _draft_store,
        draft_id,
        _draft_dir,
    ) = draft_environment(
        tmp_path
    )

    stored = save_candidate(
        store,
        draft_id,
        kind="cloned",
        label="Clone preview",
    )

    assert (
        stored
        .listing
        .candidate
        .kind
        is CreatorVoiceCandidateKind.CLONED
    )


def test_candidate_cannot_be_loaded_from_another_draft(
    tmp_path,
):
    (
        store,
        draft_store,
        first_id,
        _draft_dir,
    ) = draft_environment(
        tmp_path
    )

    stored = save_candidate(
        store,
        first_id,
    )

    second_creator = (
        CompanionCreatorWebState(
            None,
            draft_store=draft_store,
        )
    )

    second_creator.start()

    second_id = (
        second_creator.draft_id()
    )

    assert second_id is not None

    with pytest.raises(
        FileNotFoundError
    ):
        store.load(
            second_id,
            (
                stored
                .listing
                .candidate
                .candidate_id
            ),
        )


def test_candidate_id_rejects_path_traversal():
    with pytest.raises(
        ValueError,
        match="UUID",
    ):
        normalize_creator_voice_candidate_id(
            "../../preview.wav"
        )


def test_candidate_store_requires_existing_draft(
    tmp_path,
):
    store = (
        CreatorVoiceCandidateStore(
            CreatorDraftStore(
                tmp_path
                / "creator-drafts"
            )
        )
    )

    with pytest.raises(
        FileNotFoundError
    ):
        store.save_wav(
            (
                "00000000-0000-0000-"
                "0000-000000000000"
            ),
            provider_id="qwen",
            kind="designed",
            label="Preview",
            content=wav_bytes(),
            reference_text="Preview text.",
            language="English",
        )


def test_candidate_store_rejects_invalid_wav(
    tmp_path,
):
    (
        store,
        _draft_store,
        draft_id,
        _draft_dir,
    ) = draft_environment(
        tmp_path
    )

    with pytest.raises(
        ValueError,
        match="readable WAV",
    ):
        store.save_wav(
            draft_id,
            provider_id="qwen",
            kind="designed",
            label="Preview",
            content=b"not a wav",
            reference_text="Preview text.",
            language="English",
        )

    assert (
        store.list(
            draft_id
        )
        == ()
    )


import os
import pytest
@pytest.mark.skipif(os.name == "nt", reason="POSIX chmod semantics are not enforced on NTFS")
def test_candidate_storage_uses_private_permissions(
    tmp_path,
):
    (
        store,
        _draft_store,
        draft_id,
        _draft_dir,
    ) = draft_environment(
        tmp_path
    )

    stored = save_candidate(
        store,
        draft_id,
    )

    candidate_dir = (
        stored.audio_path.parent
    )

    candidates_dir = (
        candidate_dir.parent
    )

    metadata_path = (
        candidate_dir
        / VOICE_CANDIDATE_METADATA_FILENAME
    )

    assert (
        os.stat(
            candidates_dir
        ).st_mode
        & 0o777
    ) == 0o700

    assert (
        os.stat(
            candidate_dir
        ).st_mode
        & 0o777
    ) == 0o700

    assert (
        os.stat(
            stored.audio_path
        ).st_mode
        & 0o777
    ) == 0o600

    assert (
        os.stat(
            metadata_path
        ).st_mode
        & 0o777
    ) == 0o600


def test_candidate_root_symlink_is_rejected(
    tmp_path,
):
    (
        store,
        _draft_store,
        draft_id,
        draft_dir,
    ) = draft_environment(
        tmp_path
    )

    elsewhere = (
        tmp_path
        / "elsewhere"
    )

    elsewhere.mkdir()

    (
        draft_dir
        / VOICE_CANDIDATE_DIRECTORY
    ).symlink_to(
        elsewhere,
        target_is_directory=True,
    )

    with pytest.raises(
        CreatorVoiceCandidateStorageError,
        match="safe directory",
    ):
        save_candidate(
            store,
            draft_id,
        )


def test_candidate_delete_removes_only_requested_candidate(
    tmp_path,
):
    (
        store,
        _draft_store,
        draft_id,
        _draft_dir,
    ) = draft_environment(
        tmp_path
    )

    first = save_candidate(
        store,
        draft_id,
        label="First",
    )

    second = save_candidate(
        store,
        draft_id,
        label="Second",
    )

    first_id = (
        first
        .listing
        .candidate
        .candidate_id
    )

    second_id = (
        second
        .listing
        .candidate
        .candidate_id
    )

    assert (
        store.delete(
            draft_id,
            first_id,
        )
        == first_id
    )

    with pytest.raises(
        FileNotFoundError
    ):
        store.load(
            draft_id,
            first_id,
        )

    assert (
        store.load(
            draft_id,
            second_id,
        )
        .listing
        == second.listing
    )


def test_draft_deletion_removes_candidate_artifacts(
    tmp_path,
):
    (
        store,
        draft_store,
        draft_id,
        draft_dir,
    ) = draft_environment(
        tmp_path
    )

    stored = save_candidate(
        store,
        draft_id,
    )

    assert (
        stored.audio_path
        .exists()
    )

    draft_store.delete(
        draft_id
    )

    assert not (
        draft_dir.exists()
    )


def test_stored_candidate_keeps_path_outside_domain_listing(
    tmp_path,
):
    (
        store,
        _draft_store,
        draft_id,
        _draft_dir,
    ) = draft_environment(
        tmp_path
    )

    stored = save_candidate(
        store,
        draft_id,
    )

    assert isinstance(
        stored.audio_path,
        Path,
    )

    assert not hasattr(
        stored.listing,
        "audio_path",
    )

    assert not hasattr(
        stored.listing.candidate,
        "audio_path",
    )

    assert not hasattr(
        stored.listing.candidate,
        "reference_text",
    )


def _timed_saves(monkeypatch):
    """Make saved_at deterministic and strictly increasing per save."""

    ticks = iter(range(1000, 2000))
    monkeypatch.setattr(
        "app.creator.voice_candidate_storage.time.time",
        lambda: float(next(ticks)),
    )


def test_list_returns_newest_first(tmp_path, monkeypatch):
    store, _draft_store, draft_id, _draft_dir = (
        draft_environment(tmp_path)
    )
    _timed_saves(monkeypatch)

    save_candidate(store, draft_id, label="first")
    save_candidate(store, draft_id, label="second")
    save_candidate(store, draft_id, label="third")

    listed = [
        item.listing.label for item in store.list(draft_id)
    ]
    assert listed == ["third", "second", "first"]


def test_saved_at_and_keep_defaults_on_save(tmp_path):
    store, _draft_store, draft_id, _draft_dir = (
        draft_environment(tmp_path)
    )

    stored = save_candidate(store, draft_id)

    assert stored.listing.saved_at > 0
    assert stored.listing.keep is False


def test_set_keep_roundtrips(tmp_path):
    store, _draft_store, draft_id, _draft_dir = (
        draft_environment(tmp_path)
    )

    stored = save_candidate(store, draft_id)
    candidate_id = stored.listing.candidate.candidate_id

    store.set_keep(draft_id, candidate_id, True)
    loaded = store.load(draft_id, candidate_id)
    assert loaded.listing.keep is True

    store.set_keep(draft_id, candidate_id, False)
    loaded = store.load(draft_id, candidate_id)
    assert loaded.listing.keep is False


def test_description_round_trips_through_metadata(tmp_path):
    # The description text is what distinguishes regenerate batches
    # on hover (UX checklist #15).
    store, _draft_store, draft_id, _draft_dir = (
        draft_environment(tmp_path)
    )

    stored = store.save_wav(
        draft_id,
        provider_id="qwen",
        kind="designed",
        label="Voice preview 1 of 4",
        content=wav_bytes(),
        reference_text="Hello. This is a short voice preview.",
        language="English",
        description="warm, calm adult voice",
    )

    assert stored.listing.description == (
        "warm, calm adult voice"
    )

    listed = store.list(draft_id)

    assert listed[0].listing.description == (
        "warm, calm adult voice"
    )


def test_missing_description_defaults_empty(tmp_path):
    # v1/v2 metadata predates the description field.
    store, _draft_store, draft_id, _draft_dir = (
        draft_environment(tmp_path)
    )

    stored = save_candidate(store, draft_id)

    listed = store.list(draft_id)

    assert listed[0].listing.candidate.candidate_id == (
        stored.listing.candidate.candidate_id
    )
    assert listed[0].listing.description == ""


def test_cull_removes_oldest_unpinned_at_threshold(
    tmp_path,
    monkeypatch,
):
    store, _draft_store, draft_id, _draft_dir = (
        draft_environment(tmp_path)
    )
    _timed_saves(monkeypatch)

    threshold = VOICE_CANDIDATE_CULL_THRESHOLD

    for index in range(threshold):
        save_candidate(store, draft_id, label=f"voice-{index}")

    # Exactly at threshold: nothing culled yet.
    assert len(store.list(draft_id)) == threshold

    save_candidate(store, draft_id, label="voice-new")

    listed = [
        item.listing.label for item in store.list(draft_id)
    ]
    assert len(listed) == threshold
    assert "voice-0" not in listed
    assert "voice-new" in listed


def test_cull_spares_kept_candidates(tmp_path, monkeypatch):
    store, _draft_store, draft_id, _draft_dir = (
        draft_environment(tmp_path)
    )
    _timed_saves(monkeypatch)

    oldest = save_candidate(store, draft_id, label="precious")
    store.set_keep(
        draft_id,
        oldest.listing.candidate.candidate_id,
        True,
    )

    threshold = VOICE_CANDIDATE_CULL_THRESHOLD

    for index in range(1, threshold + 1):
        save_candidate(store, draft_id, label=f"voice-{index}")

    # threshold + 1 saved, one kept: excess is 1, so the oldest
    # UNPINNED item (voice-1) is culled while precious survives.
    # Kept items count toward the total; the cap only forces removal
    # of unpinned ones.
    listed = [
        item.listing.label for item in store.list(draft_id)
    ]
    assert "precious" in listed
    assert "voice-1" not in listed
    assert len(listed) == threshold


def test_v1_metadata_without_new_fields_still_loads(tmp_path):
    store, _draft_store, draft_id, draft_dir = (
        draft_environment(tmp_path)
    )

    stored = save_candidate(store, draft_id)
    candidate_id = stored.listing.candidate.candidate_id

    metadata_path = (
        draft_dir
        / VOICE_CANDIDATE_DIRECTORY
        / candidate_id
        / VOICE_CANDIDATE_METADATA_FILENAME
    )

    metadata = json.loads(
        metadata_path.read_text(encoding="utf-8")
    )
    del metadata["saved_at"]
    del metadata["keep"]
    metadata["schema_version"] = 1
    metadata_path.write_text(
        json.dumps(metadata, sort_keys=True),
        encoding="utf-8",
    )

    loaded = store.load(draft_id, candidate_id)
    assert loaded.listing.saved_at == 0.0
    assert loaded.listing.keep is False
