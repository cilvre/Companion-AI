import tomllib

import pytest

from app.companion import (
    load_companion,
)
from app.companion_creation import (
    CompanionSeed,
    _build_companion_manifest,
)
from app.creator.voice_identity import (
    CanonicalVoiceIdentity,
)


def canonical_voice():
    return CanonicalVoiceIdentity(
        canonical_voice_id=(
            "canonical-voice-001"
        ),
        source_provider_id="qwen",
        source_candidate_id=(
            "design-run-42-option-2"
        ),
        source_kind="designed",
    )


def seed(
    *,
    canonical=None,
    voice_provider=None,
    voice_name=None,
):
    return CompanionSeed(
        id="rowan",
        display_name="Rowan",
        prompt_template="Prompt body",
        canonical_voice=canonical,
        voice_provider=voice_provider,
        voice_name=voice_name,
    )


def test_seed_accepts_canonical_voice_identity():
    voice = canonical_voice()

    value = seed(
        canonical=voice
    )

    assert (
        value.canonical_voice
        == voice
    )


def test_seed_rejects_unstructured_canonical_voice():
    with pytest.raises(
        TypeError,
        match="CanonicalVoiceIdentity",
    ):
        seed(
            canonical={
                "id": "voice-1",
            }
        )


def test_manifest_persists_canonical_identity_separately_from_delivery():
    voice = canonical_voice()

    payload = tomllib.loads(
        _build_companion_manifest(
            seed(
                canonical=voice,
                voice_provider=(
                    "runtime-provider"
                ),
                voice_name=(
                    "runtime-asset-7"
                ),
            )
        )
    )

    assert payload[
        "voice"
    ][
        "canonical"
    ] == {
        "id": (
            "canonical-voice-001"
        ),
        "source_provider": "qwen",
        "source_candidate": (
            "design-run-42-option-2"
        ),
        "source_kind": "designed",
    }

    assert (
        payload[
            "voice"
        ][
            "provider"
        ]
        == "runtime-provider"
    )

    assert (
        payload[
            "voice"
        ][
            "name"
        ]
        == "runtime-asset-7"
    )


def test_manifest_can_persist_canonical_voice_without_delivery():
    payload = tomllib.loads(
        _build_companion_manifest(
            seed(
                canonical=(
                    canonical_voice()
                )
            )
        )
    )

    voice = payload[
        "voice"
    ]

    assert "provider" not in voice
    assert "name" not in voice

    assert (
        voice[
            "canonical"
        ][
            "id"
        ]
        == "canonical-voice-001"
    )


def write_companion(
    tmp_path,
    manifest_text,
):
    definitions = (
        tmp_path
        / "definitions"
    )

    definition_dir = (
        definitions
        / "rowan"
    )

    definition_dir.mkdir(
        parents=True
    )

    (
        definition_dir
        / "companion.toml"
    ).write_text(
        manifest_text,
        encoding="utf-8",
    )

    (
        definition_dir
        / "prompt.md"
    ).write_text(
        "Prompt body\n",
        encoding="utf-8",
    )

    data_home = (
        tmp_path
        / "data"
    )

    (
        data_home
        / "companions"
        / "rowan"
    ).mkdir(
        parents=True
    )

    return (
        definitions,
        data_home,
    )


def test_load_companion_restores_canonical_and_delivery_identity(
    tmp_path,
):
    voice = canonical_voice()

    definitions, data_home = (
        write_companion(
            tmp_path,
            _build_companion_manifest(
                seed(
                    canonical=voice,
                    voice_provider=(
                        "runtime-provider"
                    ),
                    voice_name=(
                        "runtime-asset-7"
                    ),
                )
            ),
        )
    )

    profile = load_companion(
        "rowan",
        definitions_dir=definitions,
        data_home=data_home,
    )

    assert (
        profile.canonical_voice
        == voice
    )

    assert (
        profile.voice_provider
        == "runtime-provider"
    )

    assert (
        profile.voice_name
        == "runtime-asset-7"
    )


def test_load_legacy_voice_manifest_has_no_canonical_identity(
    tmp_path,
):
    definitions, data_home = (
        write_companion(
            tmp_path,
            _build_companion_manifest(
                seed(
                    voice_provider=(
                        "legacy-provider"
                    ),
                    voice_name=(
                        "legacy-voice"
                    ),
                )
            ),
        )
    )

    profile = load_companion(
        "rowan",
        definitions_dir=definitions,
        data_home=data_home,
    )

    assert (
        profile.canonical_voice
        is None
    )

    assert (
        profile.voice_provider
        == "legacy-provider"
    )

    assert (
        profile.voice_name
        == "legacy-voice"
    )


def test_load_companion_rejects_incomplete_canonical_voice(
    tmp_path,
):
    manifest = """id = "rowan"
display_name = "Rowan"

[prompt]
file = "prompt.md"

[voice.canonical]
id = "canonical-voice-001"
source_provider = "qwen"
source_candidate = "candidate-001"
"""

    definitions, data_home = (
        write_companion(
            tmp_path,
            manifest,
        )
    )

    with pytest.raises(
        ValueError,
        match="missing field: source_kind",
    ):
        load_companion(
            "rowan",
            definitions_dir=definitions,
            data_home=data_home,
        )
