from dataclasses import (
    FrozenInstanceError,
)
import json

import pytest

from app.creator.voice_workspace import (
    CreatorVoiceCloneWorkspace,
    CreatorVoiceSetupFlow,
    CreatorVoiceSetupWorkspace,
)


UPLOAD_ID = (
    "b340661b-46a2-4ae8-"
    "81cc-e9a92d2b879a"
)


def clone_workspace(
    *,
    reference_text=(
        "Reference transcript."
    ),
):
    return CreatorVoiceCloneWorkspace(
        upload_id=UPLOAD_ID,
        reference_text=reference_text,
    )


def test_workspace_defaults_to_voice_setup_hub():
    workspace = (
        CreatorVoiceSetupWorkspace()
    )

    assert (
        workspace.active_flow
        is None
    )

    assert workspace.clone is None


@pytest.mark.parametrize(
    "flow",
    (
        CreatorVoiceSetupFlow.DESIGN,
        CreatorVoiceSetupFlow.CLONE,
        "design",
        "clone",
    ),
)
def test_workspace_accepts_known_subflows(
    flow,
):
    workspace = (
        CreatorVoiceSetupWorkspace(
            active_flow=flow
        )
    )

    assert isinstance(
        workspace.active_flow,
        CreatorVoiceSetupFlow,
    )


def test_clone_screen_can_be_active_before_upload():
    workspace = (
        CreatorVoiceSetupWorkspace(
            active_flow="clone",
            clone=None,
        )
    )

    assert (
        workspace.active_flow
        is CreatorVoiceSetupFlow.CLONE
    )

    assert workspace.clone is None


def test_clone_work_survives_return_to_hub():
    clone = clone_workspace()

    workspace = (
        CreatorVoiceSetupWorkspace(
            active_flow=None,
            clone=clone,
        )
    )

    assert workspace.clone == clone

    assert (
        workspace.active_flow
        is None
    )


def test_clone_work_survives_switch_to_design():
    clone = clone_workspace()

    workspace = (
        CreatorVoiceSetupWorkspace(
            active_flow="design",
            clone=clone,
        )
    )

    assert (
        workspace.active_flow
        is CreatorVoiceSetupFlow.DESIGN
    )

    assert workspace.clone == clone


def test_clone_workspace_allows_upload_before_transcript():
    workspace = (
        CreatorVoiceCloneWorkspace(
            upload_id=UPLOAD_ID,
            reference_text=None,
        )
    )

    assert (
        workspace.reference_text
        is None
    )

    assert (
        workspace.language
        == "English"
    )


def test_clone_workspace_normalizes_transcript():
    workspace = (
        CreatorVoiceCloneWorkspace(
            upload_id=UPLOAD_ID,
            reference_text=(
                "  Reference transcript.  "
            ),
        )
    )

    assert (
        workspace.reference_text
        == "Reference transcript."
    )


def test_clone_workspace_rejects_blank_transcript():
    with pytest.raises(
        ValueError,
        match="reference_text",
    ):
        CreatorVoiceCloneWorkspace(
            upload_id=UPLOAD_ID,
            reference_text="   ",
        )


def test_clone_workspace_requires_canonical_upload_uuid():
    with pytest.raises(
        ValueError,
        match="canonical UUID",
    ):
        CreatorVoiceCloneWorkspace(
            upload_id=(
                UPLOAD_ID.upper()
            ),
        )


def test_clone_workspace_rejects_invalid_upload_id():
    with pytest.raises(
        ValueError,
        match="UUID",
    ):
        CreatorVoiceCloneWorkspace(
            upload_id="../../voice.wav",
        )


def test_clone_workspace_is_english_only():
    with pytest.raises(
        ValueError,
        match="English only",
    ):
        CreatorVoiceCloneWorkspace(
            upload_id=UPLOAD_ID,
            language="French",
        )


def test_clone_workspace_normalizes_english_label():
    workspace = (
        CreatorVoiceCloneWorkspace(
            upload_id=UPLOAD_ID,
            language=" english ",
        )
    )

    assert (
        workspace.language
        == "English"
    )


def test_workspace_rejects_unknown_flow():
    with pytest.raises(
        ValueError,
        match="active_flow",
    ):
        CreatorVoiceSetupWorkspace(
            active_flow="existing",
        )


def test_workspace_requires_clone_workspace_contract():
    with pytest.raises(
        TypeError,
        match="CreatorVoiceCloneWorkspace",
    ):
        CreatorVoiceSetupWorkspace(
            clone={
                "upload_id": UPLOAD_ID,
            }
        )


def test_workspace_round_trips_through_json():
    original = (
        CreatorVoiceSetupWorkspace(
            active_flow="clone",
            clone=clone_workspace(),
        )
    )

    payload = original.to_mapping()

    restored = (
        CreatorVoiceSetupWorkspace
        .from_mapping(
            json.loads(
                json.dumps(
                    payload
                )
            )
        )
    )

    assert restored == original

    assert payload == {
        "active_flow": "clone",
        "clone": {
            "upload_id": UPLOAD_ID,
            "reference_text": (
                "Reference transcript."
            ),
            "language": "English",
        },
    }


def test_empty_workspace_round_trips():
    original = (
        CreatorVoiceSetupWorkspace()
    )

    restored = (
        CreatorVoiceSetupWorkspace
        .from_mapping(
            json.loads(
                json.dumps(
                    original.to_mapping()
                )
            )
        )
    )

    assert restored == original


def test_workspace_rejects_unknown_mapping_field():
    with pytest.raises(
        ValueError,
        match="unknown field",
    ):
        CreatorVoiceSetupWorkspace.from_mapping(
            {
                "active_flow": None,
                "clone": None,
                "unexpected": True,
            }
        )


def test_clone_workspace_rejects_unknown_mapping_field():
    with pytest.raises(
        ValueError,
        match="unknown field",
    ):
        CreatorVoiceCloneWorkspace.from_mapping(
            {
                "upload_id": UPLOAD_ID,
                "reference_text": None,
                "language": "English",
                "permission_confirmed": True,
            }
        )


def test_workspace_contains_no_resolution_or_provider_identity():
    workspace = (
        CreatorVoiceSetupWorkspace(
            active_flow="clone",
            clone=clone_workspace(),
        )
    )

    for field_name in (
        "permission_confirmed",
        "canonical_voice",
        "canonical_voice_id",
        "voice_setup_disposition",
        "candidate",
        "candidate_id",
        "provider_id",
        "voice_id",
        "audio_path",
        "storage_path",
    ):
        assert not hasattr(
            workspace,
            field_name,
        )


def test_clone_workspace_contains_no_permission_or_voice_identity():
    workspace = (
        clone_workspace()
    )

    for field_name in (
        "permission_confirmed",
        "canonical_voice",
        "canonical_voice_id",
        "candidate_id",
        "provider_id",
        "voice_id",
        "audio_path",
        "storage_path",
    ):
        assert not hasattr(
            workspace,
            field_name,
        )


def test_workspace_contracts_are_immutable():
    workspace = (
        CreatorVoiceSetupWorkspace()
    )

    with pytest.raises(
        FrozenInstanceError
    ):
        workspace.active_flow = (
            CreatorVoiceSetupFlow.CLONE
        )

    clone = clone_workspace()

    with pytest.raises(
        FrozenInstanceError
    ):
        clone.reference_text = (
            "Changed transcript."
        )
