from io import BytesIO
import wave

import pytest

from app.companion_chooser import (
    CompanionCreatorWebState,
)
from app.creator.canonical_voice_asset import (
    CanonicalVoiceAssetStore,
)
from app.creator.creator_draft_storage import (
    CreatorDraftStore,
)
from app.creator.stored_voice_candidates import (
    StoredCreatorVoiceCandidateAccess,
    StoredCreatorVoiceCanonicalAssetStager,
)
from app.creator.voice_audition import (
    CreatorVoiceAuditionRequest,
    CreatorVoiceAuditioner,
    CreatorVoiceAuditionUnavailable,
    DEFAULT_CREATOR_VOICE_AUDITION_TEXT,
)
from app.creator.voice_candidate_storage import (
    CreatorVoiceCandidateStore,
)
from app.creator.voice_candidates import (
    CreatorVoiceCandidateSource,
    CreatorVoiceCandidateSourceUnavailable,
)
from app.creator.voice_canonicalization import (
    CreatorVoiceCanonicalAssetSource,
    CreatorVoiceCanonicalAssetSourceUnavailable,
    CreatorVoiceCanonicalizationUnavailable,
)
from app.creator.voice_identity import (
    CanonicalVoiceIdentity,
    CreatorVoiceCandidate,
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


def environment(
    tmp_path,
):
    draft_store = CreatorDraftStore(
        tmp_path
        / "creator-drafts"
    )

    creator = CompanionCreatorWebState(
        None,
        draft_store=draft_store,
    )

    creator.start()

    candidate_store = (
        CreatorVoiceCandidateStore(
            draft_store
        )
    )

    access = (
        StoredCreatorVoiceCandidateAccess(
            candidate_store=(
                candidate_store
            ),
            draft_id_provider=(
                creator.draft_id
            ),
        )
    )

    return (
        creator,
        candidate_store,
        access,
    )


def save_candidate(
    creator,
    store,
    *,
    provider_id="qwen",
    label="Designed voice preview",
    reference_text=(
        DEFAULT_CREATOR_VOICE_AUDITION_TEXT
    ),
):
    draft_id = creator.draft_id()

    assert draft_id is not None

    return store.save_wav(
        draft_id,
        provider_id=provider_id,
        kind="designed",
        label=label,
        content=wav_bytes(),
        reference_text=(
            reference_text
        ),
        language="English",
    )


def test_stored_candidate_access_implements_both_read_only_protocols(
    tmp_path,
):
    _creator, _store, access = (
        environment(
            tmp_path
        )
    )

    assert isinstance(
        access,
        CreatorVoiceCandidateSource,
    )

    assert isinstance(
        access,
        CreatorVoiceAuditioner,
    )


def test_stored_candidate_listing_reads_active_draft_inventory(
    tmp_path,
):
    creator, store, access = (
        environment(
            tmp_path
        )
    )

    first = save_candidate(
        creator,
        store,
        label="Warm option",
    )

    second = save_candidate(
        creator,
        store,
        label="Bright option",
    )

    assert (
        access.list_candidates()
        == (
            second.listing,
            first.listing,
        )
    )


def test_stored_candidate_listing_is_empty_before_generation(
    tmp_path,
):
    _creator, _store, access = (
        environment(
            tmp_path
        )
    )

    assert (
        access.list_candidates()
        == ()
    )


def test_stored_candidate_access_resolves_current_draft_each_call(
    tmp_path,
):
    draft_store = CreatorDraftStore(
        tmp_path
        / "creator-drafts"
    )

    first = CompanionCreatorWebState(
        None,
        draft_store=draft_store,
    )
    first.start()

    second = CompanionCreatorWebState(
        None,
        draft_store=draft_store,
    )
    second.start()

    first_id = first.draft_id()
    second_id = second.draft_id()

    assert first_id is not None
    assert second_id is not None

    store = CreatorVoiceCandidateStore(
        draft_store
    )

    first_stored = store.save_wav(
        first_id,
        provider_id="qwen",
        kind="designed",
        label="First draft",
        content=wav_bytes(),
        reference_text=(
            DEFAULT_CREATOR_VOICE_AUDITION_TEXT
        ),
        language="English",
    )

    second_stored = store.save_wav(
        second_id,
        provider_id="qwen",
        kind="designed",
        label="Second draft",
        content=wav_bytes(),
        reference_text=(
            DEFAULT_CREATOR_VOICE_AUDITION_TEXT
        ),
        language="English",
    )

    active = {
        "draft_id": first_id,
    }

    access = (
        StoredCreatorVoiceCandidateAccess(
            candidate_store=store,
            draft_id_provider=(
                lambda: active[
                    "draft_id"
                ]
            ),
        )
    )

    assert (
        access.list_candidates()
        == (
            first_stored.listing,
        )
    )

    active[
        "draft_id"
    ] = second_id

    assert (
        access.list_candidates()
        == (
            second_stored.listing,
        )
    )


def test_stored_candidate_delete_removes_candidate(
    tmp_path,
):
    creator, candidate_store, access = environment(
        tmp_path
    )

    stored = save_candidate(
        creator,
        candidate_store,
    )

    candidate_id = (
        stored.listing.candidate.candidate_id
    )

    access.delete(
        candidate_id
    )

    assert access.list_candidates() == ()


def test_stored_candidate_delete_unknown_candidate_raises(
    tmp_path,
):
    creator, _candidate_store, access = environment(
        tmp_path
    )

    with pytest.raises(
        KeyError
    ):
        access.delete(
            "missing-candidate"
        )


def test_stored_candidate_delete_requires_active_draft(
    tmp_path,
):
    store = CreatorVoiceCandidateStore(
        CreatorDraftStore(
            tmp_path
            / "creator-drafts"
        )
    )

    access = (
        StoredCreatorVoiceCandidateAccess(
            candidate_store=store,
            draft_id_provider=(
                lambda: None
            ),
        )
    )

    with pytest.raises(
        CreatorVoiceCandidateSourceUnavailable,
        match="active creator draft",
    ):
        access.delete(
            "00000000-0000-0000-0000-000000000000"
        )


def test_stored_candidate_audition_returns_exact_saved_preview(
    tmp_path,
):
    creator, store, access = (
        environment(
            tmp_path
        )
    )

    stored = save_candidate(
        creator,
        store,
    )

    result = access.audition(
        CreatorVoiceAuditionRequest(
            target=(
                stored
                .listing
                .candidate
            ),
            text=(
                DEFAULT_CREATOR_VOICE_AUDITION_TEXT
            ),
        )
    )

    assert result.audio == wav_bytes()
    assert result.media_type == "audio/wav"


def test_stored_candidate_audition_requires_exact_candidate_identity(
    tmp_path,
):
    creator, store, access = (
        environment(
            tmp_path
        )
    )

    stored = save_candidate(
        creator,
        store,
    )

    candidate = (
        stored
        .listing
        .candidate
    )

    mismatched = CreatorVoiceCandidate(
        provider_id="other-provider",
        candidate_id=(
            candidate.candidate_id
        ),
        kind=candidate.kind,
    )

    with pytest.raises(
        CreatorVoiceAuditionUnavailable,
        match="identity",
    ):
        access.audition(
            CreatorVoiceAuditionRequest(
                target=mismatched,
                text=(
                    DEFAULT_CREATOR_VOICE_AUDITION_TEXT
                ),
            )
        )


def test_stored_candidate_audition_rejects_text_not_present_in_artifact(
    tmp_path,
):
    creator, store, access = (
        environment(
            tmp_path
        )
    )

    stored = save_candidate(
        creator,
        store,
    )

    with pytest.raises(
        CreatorVoiceAuditionUnavailable,
        match="audition text",
    ):
        access.audition(
            CreatorVoiceAuditionRequest(
                target=(
                    stored
                    .listing
                    .candidate
                ),
                text=(
                    "Speak something else."
                ),
            )
        )


def test_stored_candidate_audition_fails_closed_for_missing_candidate(
    tmp_path,
):
    _creator, _store, access = (
        environment(
            tmp_path
        )
    )

    missing = CreatorVoiceCandidate(
        provider_id="qwen",
        candidate_id=(
            "00000000-0000-0000-"
            "0000-000000000000"
        ),
        kind="designed",
    )

    with pytest.raises(
        CreatorVoiceAuditionUnavailable,
        match="could not be loaded",
    ):
        access.audition(
            CreatorVoiceAuditionRequest(
                target=missing,
                text=(
                    DEFAULT_CREATOR_VOICE_AUDITION_TEXT
                ),
            )
        )


def test_stored_candidate_listing_requires_active_draft(
    tmp_path,
):
    store = CreatorVoiceCandidateStore(
        CreatorDraftStore(
            tmp_path
            / "creator-drafts"
        )
    )

    access = (
        StoredCreatorVoiceCandidateAccess(
            candidate_store=store,
            draft_id_provider=(
                lambda: None
            ),
        )
    )

    with pytest.raises(
        CreatorVoiceCandidateSourceUnavailable,
        match="active creator draft",
    ):
        access.list_candidates()


def test_stored_candidate_audition_requires_active_draft(
    tmp_path,
):
    store = CreatorVoiceCandidateStore(
        CreatorDraftStore(
            tmp_path
            / "creator-drafts"
        )
    )

    access = (
        StoredCreatorVoiceCandidateAccess(
            candidate_store=store,
            draft_id_provider=(
                lambda: None
            ),
        )
    )

    target = CreatorVoiceCandidate(
        provider_id="qwen",
        candidate_id=(
            "00000000-0000-0000-"
            "0000-000000000000"
        ),
        kind="designed",
    )

    with pytest.raises(
        CreatorVoiceAuditionUnavailable,
        match="active creator draft",
    ):
        access.audition(
            CreatorVoiceAuditionRequest(
                target=target,
                text=(
                    DEFAULT_CREATOR_VOICE_AUDITION_TEXT
                ),
            )
        )


def test_stored_candidate_access_requires_store(
    tmp_path,
):
    with pytest.raises(
        TypeError,
        match="candidate_store",
    ):
        StoredCreatorVoiceCandidateAccess(
            candidate_store=(
                CreatorDraftStore(
                    tmp_path
                    / "creator-drafts"
                )
            ),
            draft_id_provider=(
                lambda: None
            ),
        )


def test_stored_candidate_access_requires_draft_provider(
    tmp_path,
):
    store = CreatorVoiceCandidateStore(
        CreatorDraftStore(
            tmp_path
            / "creator-drafts"
        )
    )

    with pytest.raises(
        TypeError,
        match="draft_id_provider",
    ):
        StoredCreatorVoiceCandidateAccess(
            candidate_store=store,
            draft_id_provider=(
                "not-callable"
            ),
        )


def test_stored_candidate_read_access_does_not_touch_draft_timestamp(
    tmp_path,
):
    creator, store, access = (
        environment(
            tmp_path
        )
    )

    stored = save_candidate(
        creator,
        store,
    )

    draft_id = creator.draft_id()

    assert draft_id is not None

    draft_store = store.draft_store

    before = draft_store.load(
        draft_id
    )

    access.list_candidates()

    access.audition(
        CreatorVoiceAuditionRequest(
            target=(
                stored
                .listing
                .candidate
            ),
            text=(
                DEFAULT_CREATOR_VOICE_AUDITION_TEXT
            ),
        )
    )

    after = draft_store.load(
        draft_id
    )

    assert (
        after.updated_at
        == before.updated_at
    )



def test_stored_candidate_access_returns_empty_inventory_before_first_generation(
    tmp_path,
    monkeypatch,
):
    from app.creator.creator_draft_storage import (
        CreatorDraftStore,
    )
    from app.creator.stored_voice_candidates import (
        StoredCreatorVoiceCandidateAccess,
    )
    from app.creator.voice_candidate_storage import (
        CreatorVoiceCandidateStore,
    )

    candidate_store = (
        CreatorVoiceCandidateStore(
            CreatorDraftStore(
                tmp_path
                / "creator-drafts"
            )
        )
    )

    def no_candidates(
        _draft_id,
    ):
        raise FileNotFoundError(
            "no voice candidates"
        )

    monkeypatch.setattr(
        candidate_store,
        "list",
        no_candidates,
    )

    access = (
        StoredCreatorVoiceCandidateAccess(
            candidate_store=(
                candidate_store
            ),
            draft_id_provider=(
                lambda: "draft-example"
            ),
        )
    )

    assert (
        access.list_candidates()
        == ()
    )


def test_canonical_stager_reuses_exact_existing_stage_after_restart(
    tmp_path,
):
    creator, candidate_store, _access = (
        environment(
            tmp_path
        )
    )

    stored = save_candidate(
        creator,
        candidate_store,
    )

    draft_id = creator.draft_id()

    assert draft_id is not None

    identity = (
        CanonicalVoiceIdentity
        .accepted_candidate(
            stored.listing.candidate,
            canonical_voice_id=(
                "Rowan Vale"
            ),
        )
    )

    staged_store = (
        CanonicalVoiceAssetStore
        .for_creator_draft(
            candidate_store.draft_store,
            draft_id,
        )
    )

    first = staged_store.promote(
        identity,
        stored,
    )

    before_audio = (
        first.audio_path.read_bytes()
    )

    stager = (
        StoredCreatorVoiceCanonicalAssetStager(
            candidate_store=(
                candidate_store
            ),
            draft_store=(
                candidate_store
                .draft_store
            ),
            draft_id_provider=(
                creator.draft_id
            ),
        )
    )

    recovered = stager.stage(
        identity
    )

    assert recovered.identity == identity

    assert (
        recovered.reference_text
        == stored.reference_text
    )

    assert (
        recovered.language
        == stored.language
    )

    assert (
        recovered.media_type
        == stored.media_type
    )

    assert (
        recovered.audio_path
        .read_bytes()
        == before_audio
        == stored.audio_path.read_bytes()
    )

    assert (
        recovered.audio_path
        == first.audio_path
    )


def test_canonical_stager_rejects_existing_stage_with_modified_audio(
    tmp_path,
):
    creator, candidate_store, _access = (
        environment(
            tmp_path
        )
    )

    stored = save_candidate(
        creator,
        candidate_store,
    )

    draft_id = creator.draft_id()

    assert draft_id is not None

    identity = (
        CanonicalVoiceIdentity
        .accepted_candidate(
            stored.listing.candidate,
            canonical_voice_id=(
                "Rowan Vale"
            ),
        )
    )

    staged_store = (
        CanonicalVoiceAssetStore
        .for_creator_draft(
            candidate_store.draft_store,
            draft_id,
        )
    )

    staged = staged_store.promote(
        identity,
        stored,
    )

    staged.audio_path.write_bytes(
        b"not-the-original-candidate-audio"
    )

    stager = (
        StoredCreatorVoiceCanonicalAssetStager(
            candidate_store=(
                candidate_store
            ),
            draft_store=(
                candidate_store
                .draft_store
            ),
            draft_id_provider=(
                creator.draft_id
            ),
        )
    )

    with pytest.raises(
        CreatorVoiceCanonicalizationUnavailable,
        match="does not match",
    ):
        stager.stage(
            identity
        )

    assert (
        staged_store
        .load()
        .identity
        == identity
    )

    assert (
        stored.audio_path
        .read_bytes()
        == wav_bytes()
    )



def test_canonical_stager_implements_read_only_source_protocol(
    tmp_path,
):
    creator, candidate_store, _access = (
        environment(
            tmp_path
        )
    )

    stager = (
        StoredCreatorVoiceCanonicalAssetStager(
            candidate_store=(
                candidate_store
            ),
            draft_store=(
                candidate_store
                .draft_store
            ),
            draft_id_provider=(
                creator.draft_id
            ),
        )
    )

    assert isinstance(
        stager,
        CreatorVoiceCanonicalAssetSource,
    )


def test_canonical_source_loads_staged_asset_without_candidate_access(
    tmp_path,
    monkeypatch,
):
    creator, candidate_store, _access = (
        environment(
            tmp_path
        )
    )

    stored = save_candidate(
        creator,
        candidate_store,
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

    stager = (
        StoredCreatorVoiceCanonicalAssetStager(
            candidate_store=(
                candidate_store
            ),
            draft_store=(
                candidate_store
                .draft_store
            ),
            draft_id_provider=(
                creator.draft_id
            ),
        )
    )

    staged = stager.stage(
        identity
    )

    def candidate_load_forbidden(
        *args,
        **kwargs,
    ):
        raise AssertionError(
            "canonical source recovery "
            "must not read temporary candidates"
        )

    monkeypatch.setattr(
        candidate_store,
        "load",
        candidate_load_forbidden,
    )

    recovered = stager.load(
        identity
    )

    assert recovered.identity == identity

    assert (
        recovered.audio_path
        == staged.audio_path
    )

    assert (
        recovered.audio_path
        .read_bytes()
        == stored.audio_path.read_bytes()
    )

    assert (
        recovered.reference_text
        == stored.reference_text
    )

    assert (
        recovered.language
        == stored.language
    )

    assert (
        recovered.media_type
        == stored.media_type
    )


def test_canonical_source_reports_missing_staged_asset(
    tmp_path,
):
    creator, candidate_store, _access = (
        environment(
            tmp_path
        )
    )

    stored = save_candidate(
        creator,
        candidate_store,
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

    stager = (
        StoredCreatorVoiceCanonicalAssetStager(
            candidate_store=(
                candidate_store
            ),
            draft_store=(
                candidate_store
                .draft_store
            ),
            draft_id_provider=(
                creator.draft_id
            ),
        )
    )

    with pytest.raises(
        CreatorVoiceCanonicalAssetSourceUnavailable,
        match="could not be recovered",
    ):
        stager.load(
            identity
        )


def test_canonical_source_rejects_mismatched_accepted_identity(
    tmp_path,
):
    creator, candidate_store, _access = (
        environment(
            tmp_path
        )
    )

    stored = save_candidate(
        creator,
        candidate_store,
    )

    accepted = (
        CanonicalVoiceIdentity
        .accepted_candidate(
            stored.listing.candidate,
            canonical_voice_id=(
                "Rowan Vale"
            ),
        )
    )

    different = (
        CanonicalVoiceIdentity
        .accepted_candidate(
            stored.listing.candidate,
            canonical_voice_id=(
                "Different Companion"
            ),
        )
    )

    stager = (
        StoredCreatorVoiceCanonicalAssetStager(
            candidate_store=(
                candidate_store
            ),
            draft_store=(
                candidate_store
                .draft_store
            ),
            draft_id_provider=(
                creator.draft_id
            ),
        )
    )

    stager.stage(
        accepted
    )

    with pytest.raises(
        CreatorVoiceCanonicalAssetSourceUnavailable,
        match="does not match",
    ):
        stager.load(
            different
        )
