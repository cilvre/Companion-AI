from io import BytesIO
import json
from pathlib import Path
import wave

import pytest

from app.companion_chooser import (
    CompanionCreatorWebState,
)
from app.creator.canonical_voice_asset import (
    CANONICAL_VOICE_ASSET_SCHEMA_VERSION,
    CANONICAL_VOICE_AUDIO_FILENAME,
    CANONICAL_VOICE_DIRECTORY,
    CANONICAL_VOICE_METADATA_FILENAME,
    CANONICAL_VOICE_PARENT_DIRECTORY,
    CANONICAL_VOICE_TEXT_FILENAME,
    CREATOR_CANONICAL_VOICE_DIRECTORY,
    CanonicalVoiceAssetStorageError,
    CanonicalVoiceAssetStore,
)
from app.creator.creator_draft_storage import (
    CreatorDraftStore,
)
from app.creator.voice_candidate_storage import (
    CreatorVoiceCandidateStore,
)
from app.creator.voice_identity import (
    CanonicalVoiceIdentity,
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


def candidate_environment(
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

    draft_id = creator.draft_id()

    assert draft_id is not None

    candidate_store = (
        CreatorVoiceCandidateStore(
            draft_store
        )
    )

    stored = (
        candidate_store.save_wav(
            draft_id,
            provider_id="qwen",
            kind="designed",
            label=(
                "Warm designed preview"
            ),
            content=wav_bytes(),
            reference_text=(
                "Hello. This is Rowan's "
                "exact reference."
            ),
            language="English",
        )
    )

    identity = (
        CanonicalVoiceIdentity
        .accepted_candidate(
            stored.listing.candidate,
            canonical_voice_id=(
                "Rowan Vale"
            ),
        )
    )

    return (
        draft_store,
        draft_id,
        stored,
        identity,
    )


def test_canonical_asset_promotes_candidate_into_companion_owned_storage(
    tmp_path,
):
    (
        _draft_store,
        _draft_id,
        stored,
        identity,
    ) = candidate_environment(
        tmp_path
    )

    data_dir = (
        tmp_path
        / "companions"
        / "rowan-vale"
    )

    data_dir.mkdir(
        parents=True
    )

    store = (
        CanonicalVoiceAssetStore(
            data_dir
        )
    )

    asset = store.promote(
        identity,
        stored,
    )

    expected_root = (
        data_dir
        / CANONICAL_VOICE_PARENT_DIRECTORY
        / CANONICAL_VOICE_DIRECTORY
    )

    assert store.root == expected_root

    assert asset.identity == identity

    assert asset.audio_path == (
        expected_root
        / CANONICAL_VOICE_AUDIO_FILENAME
    )

    assert (
        asset.audio_path.read_bytes()
        == wav_bytes()
    )

    assert asset.reference_text == (
        "Hello. This is Rowan's "
        "exact reference."
    )

    assert asset.language == "English"
    assert asset.media_type == "audio/wav"


def test_canonical_asset_survives_temporary_draft_deletion(
    tmp_path,
):
    (
        draft_store,
        draft_id,
        stored,
        identity,
    ) = candidate_environment(
        tmp_path
    )

    data_dir = (
        tmp_path
        / "companions"
        / "rowan-vale"
    )

    data_dir.mkdir(
        parents=True
    )

    store = (
        CanonicalVoiceAssetStore(
            data_dir
        )
    )

    store.promote(
        identity,
        stored,
    )

    draft_store.delete(
        draft_id
    )

    assert not (
        draft_store.root
        / draft_id
    ).exists()

    restored = store.load()

    assert restored.identity == identity

    assert (
        restored.audio_path
        .read_bytes()
        == wav_bytes()
    )


def test_canonical_asset_metadata_contains_identity_but_no_paths(
    tmp_path,
):
    (
        _draft_store,
        _draft_id,
        stored,
        identity,
    ) = candidate_environment(
        tmp_path
    )

    data_dir = (
        tmp_path
        / "companions"
        / "rowan-vale"
    )

    data_dir.mkdir(
        parents=True
    )

    store = (
        CanonicalVoiceAssetStore(
            data_dir
        )
    )

    store.promote(
        identity,
        stored,
    )

    metadata = json.loads(
        (
            store.root
            / CANONICAL_VOICE_METADATA_FILENAME
        ).read_text(
            encoding="utf-8"
        )
    )

    assert metadata == {
        "schema_version": (
            CANONICAL_VOICE_ASSET_SCHEMA_VERSION
        ),
        "canonical_voice_id": (
            "Rowan Vale"
        ),
        "source_provider_id": "qwen",
        "source_candidate_id": (
            stored
            .listing
            .candidate
            .candidate_id
        ),
        "source_kind": "designed",
        "language": "English",
        "media_type": "audio/wav",
    }

    encoded = json.dumps(
        metadata
    )

    assert str(
        data_dir
    ) not in encoded

    assert str(
        stored.audio_path
    ) not in encoded

    assert "audio_path" not in encoded
    assert "storage_path" not in encoded


def test_canonical_asset_path_does_not_use_human_or_provider_identity(
    tmp_path,
):
    (
        _draft_store,
        _draft_id,
        stored,
        _identity,
    ) = candidate_environment(
        tmp_path
    )

    identity = (
        CanonicalVoiceIdentity
        .accepted_candidate(
            stored.listing.candidate,
            canonical_voice_id=(
                "Rowan Vale / Primary Voice"
            ),
        )
    )

    data_dir = (
        tmp_path
        / "companions"
        / "rowan-vale"
    )

    data_dir.mkdir(
        parents=True
    )

    store = (
        CanonicalVoiceAssetStore(
            data_dir
        )
    )

    asset = store.promote(
        identity,
        stored,
    )

    assert asset.identity == identity

    assert store.root == (
        data_dir
        / "voice"
        / "canonical"
    )

    assert (
        identity.canonical_voice_id
        not in str(
            store.root
        )
    )

    assert (
        identity.source_candidate_id
        not in str(
            store.root
        )
    )


@pytest.mark.parametrize(
    (
        "replacement",
        "match",
    ),
    (
        (
            {
                "source_provider_id": (
                    "different-provider"
                ),
            },
            "provenance",
        ),
        (
            {
                "source_candidate_id": (
                    "different-candidate"
                ),
            },
            "provenance",
        ),
        (
            {
                "source_kind": "cloned",
            },
            "provenance",
        ),
    ),
)
def test_canonical_asset_rejects_identity_source_mismatch(
    tmp_path,
    replacement,
    match,
):
    (
        _draft_store,
        _draft_id,
        stored,
        identity,
    ) = candidate_environment(
        tmp_path
    )

    values = {
        "canonical_voice_id": (
            identity.canonical_voice_id
        ),
        "source_provider_id": (
            identity.source_provider_id
        ),
        "source_candidate_id": (
            identity.source_candidate_id
        ),
        "source_kind": (
            identity.source_kind
        ),
    }

    values.update(
        replacement
    )

    mismatched = (
        CanonicalVoiceIdentity(
            **values
        )
    )

    data_dir = (
        tmp_path
        / "companions"
        / "rowan-vale"
    )

    data_dir.mkdir(
        parents=True
    )

    store = (
        CanonicalVoiceAssetStore(
            data_dir
        )
    )

    with pytest.raises(
        ValueError,
        match=match,
    ):
        store.promote(
            mismatched,
            stored,
        )

    assert not store.root.exists()


def test_canonical_asset_does_not_overwrite_existing_asset(
    tmp_path,
):
    (
        _draft_store,
        _draft_id,
        stored,
        identity,
    ) = candidate_environment(
        tmp_path
    )

    data_dir = (
        tmp_path
        / "companions"
        / "rowan-vale"
    )

    data_dir.mkdir(
        parents=True
    )

    store = (
        CanonicalVoiceAssetStore(
            data_dir
        )
    )

    first = store.promote(
        identity,
        stored,
    )

    before = (
        first.audio_path.read_bytes()
    )

    with pytest.raises(
        FileExistsError,
        match="already exists",
    ):
        store.promote(
            identity,
            stored,
        )

    assert (
        first.audio_path.read_bytes()
        == before
    )


def test_canonical_asset_load_rejects_unknown_metadata_field(
    tmp_path,
):
    (
        _draft_store,
        _draft_id,
        stored,
        identity,
    ) = candidate_environment(
        tmp_path
    )

    data_dir = (
        tmp_path
        / "companions"
        / "rowan-vale"
    )

    data_dir.mkdir(
        parents=True
    )

    store = (
        CanonicalVoiceAssetStore(
            data_dir
        )
    )

    store.promote(
        identity,
        stored,
    )

    metadata_path = (
        store.root
        / CANONICAL_VOICE_METADATA_FILENAME
    )

    metadata = json.loads(
        metadata_path.read_text(
            encoding="utf-8"
        )
    )

    metadata[
        "runtime_voice_id"
    ] = "must-not-live-here"

    metadata_path.write_text(
        json.dumps(
            metadata
        ),
        encoding="utf-8",
    )

    with pytest.raises(
        CanonicalVoiceAssetStorageError,
        match="unknown field",
    ):
        store.load()


def test_canonical_asset_load_requires_complete_safe_asset(
    tmp_path,
):
    (
        _draft_store,
        _draft_id,
        stored,
        identity,
    ) = candidate_environment(
        tmp_path
    )

    data_dir = (
        tmp_path
        / "companions"
        / "rowan-vale"
    )

    data_dir.mkdir(
        parents=True
    )

    store = (
        CanonicalVoiceAssetStore(
            data_dir
        )
    )

    asset = store.promote(
        identity,
        stored,
    )

    (
        store.root
        / CANONICAL_VOICE_TEXT_FILENAME
    ).unlink()

    with pytest.raises(
        CanonicalVoiceAssetStorageError,
        match="reference transcript",
    ):
        store.load()

    assert asset.audio_path.is_file()


def test_canonical_asset_is_not_qwen_runtime_delivery_layout(
    tmp_path,
):
    (
        _draft_store,
        _draft_id,
        stored,
        identity,
    ) = candidate_environment(
        tmp_path
    )

    data_dir = (
        tmp_path
        / "companions"
        / "rowan-vale"
    )

    data_dir.mkdir(
        parents=True
    )

    store = (
        CanonicalVoiceAssetStore(
            data_dir
        )
    )

    asset = store.promote(
        identity,
        stored,
    )

    assert (
        asset.identity.canonical_voice_id
        == "Rowan Vale"
    )

    assert (
        store.root.name
        == "canonical"
    )

    assert not (
        data_dir
        / "speech"
        / "qwen"
        / "voices"
    ).exists()

    metadata = json.loads(
        (
            store.root
            / CANONICAL_VOICE_METADATA_FILENAME
        ).read_text(
            encoding="utf-8"
        )
    )

    assert "voice_id" not in metadata
    assert "delivery" not in metadata
    assert "runtime" not in metadata


def test_canonical_asset_can_stage_inside_creator_draft(
    tmp_path,
):
    (
        draft_store,
        draft_id,
        stored,
        identity,
    ) = candidate_environment(
        tmp_path
    )

    store = (
        CanonicalVoiceAssetStore
        .for_creator_draft(
            draft_store,
            draft_id,
        )
    )

    asset = store.promote(
        identity,
        stored,
    )

    assert store.root == (
        draft_store.root
        / draft_id
        / CREATOR_CANONICAL_VOICE_DIRECTORY
    )

    assert asset.identity == identity

    assert (
        asset.audio_path.read_bytes()
        == wav_bytes()
    )

    assert asset.reference_text == (
        "Hello. This is Rowan's "
        "exact reference."
    )

    assert asset.language == "English"
    assert asset.media_type == "audio/wav"


def test_creator_draft_deletion_removes_staged_canonical_asset(
    tmp_path,
):
    (
        draft_store,
        draft_id,
        stored,
        identity,
    ) = candidate_environment(
        tmp_path
    )

    store = (
        CanonicalVoiceAssetStore
        .for_creator_draft(
            draft_store,
            draft_id,
        )
    )

    store.promote(
        identity,
        stored,
    )

    staged_root = store.root

    assert staged_root.is_dir()

    draft_store.delete(
        draft_id
    )

    assert not staged_root.exists()


def test_staged_canonical_asset_publishes_to_finished_companion_storage(
    tmp_path,
):
    (
        draft_store,
        draft_id,
        stored,
        identity,
    ) = candidate_environment(
        tmp_path
    )

    staged_store = (
        CanonicalVoiceAssetStore
        .for_creator_draft(
            draft_store,
            draft_id,
        )
    )

    staged = staged_store.promote(
        identity,
        stored,
    )

    companion_data_dir = (
        tmp_path
        / "companions"
        / "rowan-vale"
    )

    companion_data_dir.mkdir(
        parents=True
    )

    published = (
        staged_store
        .publish_to_companion_data_dir(
            companion_data_dir
        )
    )

    finished_store = (
        CanonicalVoiceAssetStore(
            companion_data_dir
        )
    )

    assert published.identity == identity

    assert finished_store.root == (
        companion_data_dir
        / CANONICAL_VOICE_PARENT_DIRECTORY
        / CANONICAL_VOICE_DIRECTORY
    )

    assert (
        published.audio_path
        == (
            finished_store.root
            / CANONICAL_VOICE_AUDIO_FILENAME
        )
    )

    assert (
        published.audio_path.read_bytes()
        == staged.audio_path.read_bytes()
        == wav_bytes()
    )

    assert (
        published.reference_text
        == staged.reference_text
    )

    assert (
        published.language
        == staged.language
    )

    assert (
        published.media_type
        == staged.media_type
    )

    assert staged_store.root.is_dir()

    draft_store.delete(
        draft_id
    )

    assert not staged_store.root.exists()

    restored = finished_store.load()

    assert restored.identity == identity

    assert (
        restored.audio_path.read_bytes()
        == wav_bytes()
    )


def test_staged_canonical_asset_path_uses_only_draft_storage_identity(
    tmp_path,
):
    (
        draft_store,
        draft_id,
        stored,
        _identity,
    ) = candidate_environment(
        tmp_path
    )

    identity = (
        CanonicalVoiceIdentity
        .accepted_candidate(
            stored.listing.candidate,
            canonical_voice_id=(
                "Rowan Vale / Primary Voice"
            ),
        )
    )

    store = (
        CanonicalVoiceAssetStore
        .for_creator_draft(
            draft_store,
            draft_id,
        )
    )

    store.promote(
        identity,
        stored,
    )

    assert store.root == (
        draft_store.root
        / draft_id
        / CREATOR_CANONICAL_VOICE_DIRECTORY
    )

    assert (
        identity.canonical_voice_id
        not in str(
            store.root
        )
    )

    assert (
        identity.source_candidate_id
        not in str(
            store.root
        )
    )


def test_finished_publication_requires_existing_companion_data_directory(
    tmp_path,
):
    (
        draft_store,
        draft_id,
        stored,
        identity,
    ) = candidate_environment(
        tmp_path
    )

    store = (
        CanonicalVoiceAssetStore
        .for_creator_draft(
            draft_store,
            draft_id,
        )
    )

    store.promote(
        identity,
        stored,
    )

    missing_data_dir = (
        tmp_path
        / "companions"
        / "rowan-vale"
    )

    with pytest.raises(
        CanonicalVoiceAssetStorageError,
        match="data directory",
    ):
        store.publish_to_companion_data_dir(
            missing_data_dir
        )

    assert not missing_data_dir.exists()
