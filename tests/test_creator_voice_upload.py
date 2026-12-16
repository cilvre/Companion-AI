from datetime import (
    datetime,
    timezone,
)
import io
import json
import os
from pathlib import Path
from uuid import (
    UUID,
    uuid4,
)

import numpy as np
import pytest
import soundfile as sf

from app.creator.creator_draft import (
    CreatorDraft,
    CreatorDraftSessionState,
)
from app.creator.creator_draft_storage import (
    CreatorDraftStore,
)
from app.creator.section_synthesis import (
    SectionSynthesisState,
)
from app.creator.voice_upload import (
    CreatorVoiceUploadStorageError,
    CreatorVoiceUploadStore,
    VOICE_UPLOAD_AUDIO_FILENAME,
    VOICE_UPLOAD_DIRECTORY,
    VOICE_UPLOAD_METADATA_FILENAME,
    normalize_creator_voice_upload_id,
)


def wav_bytes(
    *,
    duration_seconds=6.5,
    sample_rate=16000,
):
    frame_count = int(
        duration_seconds
        * sample_rate
    )

    samples = np.full(
        frame_count,
        0.05,
        dtype=np.float32,
    )

    buffer = io.BytesIO()

    sf.write(
        buffer,
        samples,
        sample_rate,
        format="WAV",
        subtype="PCM_16",
    )

    return buffer.getvalue()


def make_draft(
    *,
    draft_id,
):
    created_at = datetime(
        2026,
        10,
        4,
        12,
        0,
        tzinfo=timezone.utc,
    )

    return CreatorDraft(
        draft_id=draft_id,
        created_at=created_at,
        updated_at=created_at,
        display_name=None,
        session=(
            CreatorDraftSessionState(
                current_stage_id="basics",
                current_question_id=None,
                answers=(),
            )
        ),
        revisions=(),
        synthesis_state=(
            SectionSynthesisState
            .empty()
        ),
    )


def draft_environment(
    tmp_path,
):
    root = (
        tmp_path
        / "creator-drafts"
    )

    draft_id = str(
        uuid4()
    )

    draft_store = (
        CreatorDraftStore(
            root=root
        )
    )

    draft_store.save(
        make_draft(
            draft_id=draft_id
        )
    )

    draft_dir = (
        root
        / draft_id
    )

    store = (
        CreatorVoiceUploadStore(
            draft_store
        )
    )

    return (
        store,
        draft_id,
        draft_dir,
    )


def test_upload_store_measures_real_wav_duration(
    tmp_path,
):
    store, draft_id, _ = (
        draft_environment(
            tmp_path
        )
    )

    stored = store.save_wav(
        draft_id,
        content=wav_bytes(
            duration_seconds=7.25
        ),
        original_filename=(
            "my voice.wav"
        ),
    )

    assert (
        stored.sample.duration_seconds
        == pytest.approx(
            7.25,
            abs=0.001,
        )
    )

    assert (
        stored.sample.original_filename
        == "my voice.wav"
    )

    assert (
        stored.sample.media_type
        == "audio/wav"
    )


def test_upload_id_is_opaque_uuid(
    tmp_path,
):
    store, draft_id, _ = (
        draft_environment(
            tmp_path
        )
    )

    stored = store.save_wav(
        draft_id,
        content=wav_bytes(),
        original_filename=(
            "reference.wav"
        ),
    )

    assert str(
        UUID(
            stored.sample.upload_id
        )
    ) == stored.sample.upload_id


def test_upload_round_trips_from_durable_storage(
    tmp_path,
):
    store, draft_id, _ = (
        draft_environment(
            tmp_path
        )
    )

    created = store.save_wav(
        draft_id,
        content=wav_bytes(),
        original_filename=(
            "reference.wav"
        ),
        media_type=(
            "audio/x-wav"
        ),
    )

    restored = store.load(
        draft_id,
        created.sample.upload_id,
    )

    assert (
        restored.sample
        == created.sample
    )

    assert (
        restored.audio_path
        .read_bytes()
        == wav_bytes()
    )


def test_upload_lives_inside_owning_draft(
    tmp_path,
):
    store, draft_id, draft_dir = (
        draft_environment(
            tmp_path
        )
    )

    stored = store.save_wav(
        draft_id,
        content=wav_bytes(),
        original_filename=(
            "reference.wav"
        ),
    )

    assert stored.audio_path == (
        draft_dir
        / VOICE_UPLOAD_DIRECTORY
        / stored.sample.upload_id
        / VOICE_UPLOAD_AUDIO_FILENAME
    )

    assert (
        stored.audio_path
        .is_file()
    )


def test_upload_metadata_contains_no_filesystem_path(
    tmp_path,
):
    store, draft_id, draft_dir = (
        draft_environment(
            tmp_path
        )
    )

    stored = store.save_wav(
        draft_id,
        content=wav_bytes(),
        original_filename=(
            "reference.wav"
        ),
    )

    metadata_path = (
        draft_dir
        / VOICE_UPLOAD_DIRECTORY
        / stored.sample.upload_id
        / VOICE_UPLOAD_METADATA_FILENAME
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
        "upload_id",
        "original_filename",
        "duration_seconds",
        "media_type",
    }

    serialized = json.dumps(
        metadata
    )

    assert str(
        tmp_path
    ) not in serialized

    assert "audio_path" not in metadata
    assert "storage_path" not in metadata


def test_upload_store_rejects_short_wav_without_publishing_upload(
    tmp_path,
):
    store, draft_id, draft_dir = (
        draft_environment(
            tmp_path
        )
    )

    with pytest.raises(
        ValueError,
        match="at least",
    ):
        store.save_wav(
            draft_id,
            content=wav_bytes(
                duration_seconds=5.5
            ),
            original_filename=(
                "too-short.wav"
            ),
        )

    uploads_dir = (
        draft_dir
        / VOICE_UPLOAD_DIRECTORY
    )

    if uploads_dir.exists():
        assert list(
            uploads_dir.iterdir()
        ) == []


def test_upload_store_rejects_unreadable_wav_without_publishing_upload(
    tmp_path,
):
    store, draft_id, draft_dir = (
        draft_environment(
            tmp_path
        )
    )

    with pytest.raises(
        ValueError,
        match="readable WAV",
    ):
        store.save_wav(
            draft_id,
            content=(
                b"RIFF"
                b"\x00\x00\x00\x00"
                b"WAVE"
                b"not-real-audio"
            ),
            original_filename=(
                "broken.wav"
            ),
        )

    uploads_dir = (
        draft_dir
        / VOICE_UPLOAD_DIRECTORY
    )

    if uploads_dir.exists():
        assert list(
            uploads_dir.iterdir()
        ) == []


def test_upload_store_rejects_non_wav_media_type(
    tmp_path,
):
    store, draft_id, _ = (
        draft_environment(
            tmp_path
        )
    )

    with pytest.raises(
        ValueError,
        match="requires WAV",
    ):
        store.save_wav(
            draft_id,
            content=wav_bytes(),
            original_filename=(
                "reference.flac"
            ),
            media_type=(
                "audio/flac"
            ),
        )


def test_upload_store_rejects_filename_path(
    tmp_path,
):
    store, draft_id, _ = (
        draft_environment(
            tmp_path
        )
    )

    with pytest.raises(
        ValueError,
        match="filename",
    ):
        store.save_wav(
            draft_id,
            content=wav_bytes(),
            original_filename=(
                "/tmp/reference.wav"
            ),
        )


def test_upload_store_requires_existing_draft_directory(
    tmp_path,
):
    root = (
        tmp_path
        / "creator-drafts"
    )

    store = CreatorVoiceUploadStore(
        CreatorDraftStore(
            root=root
        )
    )

    with pytest.raises(
        FileNotFoundError,
        match="Creator draft",
    ):
        store.save_wav(
            str(
                uuid4()
            ),
            content=wav_bytes(),
            original_filename=(
                "reference.wav"
            ),
        )


def test_upload_store_rejects_uuid_directory_without_draft_record(
    tmp_path,
):
    root = (
        tmp_path
        / "creator-drafts"
    )

    draft_id = str(
        uuid4()
    )

    (
        root
        / draft_id
    ).mkdir(
        parents=True
    )

    store = CreatorVoiceUploadStore(
        CreatorDraftStore(
            root=root
        )
    )

    with pytest.raises(
        CreatorVoiceUploadStorageError,
        match="Owning creator draft",
    ):
        store.save_wav(
            draft_id,
            content=wav_bytes(),
            original_filename=(
                "reference.wav"
            ),
        )


def test_upload_cannot_be_loaded_from_another_draft(
    tmp_path,
):
    store, first_id, _ = (
        draft_environment(
            tmp_path
        )
    )

    second_id = str(
        uuid4()
    )

    store.draft_store.save(
        make_draft(
            draft_id=second_id
        )
    )

    stored = store.save_wav(
        first_id,
        content=wav_bytes(),
        original_filename=(
            "reference.wav"
        ),
    )

    with pytest.raises(
        FileNotFoundError
    ):
        store.load(
            second_id,
            stored.sample.upload_id,
        )


def test_upload_id_rejects_path_traversal():
    with pytest.raises(
        ValueError,
        match="UUID",
    ):
        normalize_creator_voice_upload_id(
            "../../reference.wav"
        )


def test_upload_delete_removes_only_requested_upload(
    tmp_path,
):
    store, draft_id, _ = (
        draft_environment(
            tmp_path
        )
    )

    first = store.save_wav(
        draft_id,
        content=wav_bytes(),
        original_filename="one.wav",
    )

    second = store.save_wav(
        draft_id,
        content=wav_bytes(),
        original_filename="two.wav",
    )

    deleted = store.delete(
        draft_id,
        first.sample.upload_id,
    )

    assert deleted == (
        first.sample.upload_id
    )

    with pytest.raises(
        FileNotFoundError
    ):
        store.load(
            draft_id,
            first.sample.upload_id,
        )

    assert (
        store.load(
            draft_id,
            second.sample.upload_id,
        )
        .sample
        == second.sample
    )


def test_draft_deletion_removes_owned_uploads(
    tmp_path,
):
    store, draft_id, draft_dir = (
        draft_environment(
            tmp_path
        )
    )

    stored = store.save_wav(
        draft_id,
        content=wav_bytes(),
        original_filename=(
            "reference.wav"
        ),
    )

    assert (
        stored.audio_path
        .exists()
    )

    store.draft_store.delete(
        draft_id
    )

    assert not draft_dir.exists()


import os
import pytest
@pytest.mark.skipif(os.name == "nt", reason="POSIX chmod semantics are not enforced on NTFS")
def test_upload_storage_uses_private_permissions(
    tmp_path,
):
    store, draft_id, draft_dir = (
        draft_environment(
            tmp_path
        )
    )

    stored = store.save_wav(
        draft_id,
        content=wav_bytes(),
        original_filename=(
            "reference.wav"
        ),
    )

    upload_dir = (
        stored.audio_path
        .parent
    )

    uploads_dir = (
        upload_dir
        .parent
    )

    metadata_path = (
        upload_dir
        / VOICE_UPLOAD_METADATA_FILENAME
    )

    assert (
        os.stat(
            uploads_dir
        ).st_mode
        & 0o777
    ) == 0o700

    assert (
        os.stat(
            upload_dir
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


def test_upload_store_rejects_unsafe_upload_root(
    tmp_path,
):
    store, draft_id, draft_dir = (
        draft_environment(
            tmp_path
        )
    )

    target = (
        tmp_path
        / "elsewhere"
    )

    target.mkdir()

    (
        draft_dir
        / VOICE_UPLOAD_DIRECTORY
    ).symlink_to(
        target,
        target_is_directory=True,
    )

    with pytest.raises(
        CreatorVoiceUploadStorageError,
        match="safe directory",
    ):
        store.save_wav(
            draft_id,
            content=wav_bytes(),
            original_filename=(
                "reference.wav"
            ),
        )


def test_stored_upload_keeps_path_outside_clone_sample(
    tmp_path,
):
    store, draft_id, _ = (
        draft_environment(
            tmp_path
        )
    )

    stored = store.save_wav(
        draft_id,
        content=wav_bytes(),
        original_filename=(
            "reference.wav"
        ),
    )

    assert isinstance(
        stored.audio_path,
        Path,
    )

    assert not hasattr(
        stored.sample,
        "audio_path",
    )

    assert not hasattr(
        stored.sample,
        "path",
    )
