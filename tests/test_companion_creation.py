import os
from pathlib import Path

import pytest

from app.companion_creation import (
    CompanionCreationConflict,
    normalize_companion_id,
    normalize_display_name,
    validate_new_companion_identity,
)


def write_companion(
    definitions_dir,
    companion_id,
    display_name,
):
    directory = (
        definitions_dir
        / companion_id
    )

    directory.mkdir(
        parents=True
    )

    (
        directory
        / "companion.toml"
    ).write_text(
        (
            f'id = "{companion_id}"\n'
            f'display_name = "{display_name}"\n'
        ),
        encoding="utf-8",
    )


def test_companion_id_is_case_normalized():
    assert (
        normalize_companion_id("Rowan")
        == "rowan"
    )


def test_display_name_normalizes_case_and_spacing():
    assert (
        normalize_display_name(
            "  Rowan   Vale  "
        )
        == "rowan vale"
    )


def test_new_identity_returns_normalized_paths(
    tmp_path,
):
    definitions = (
        tmp_path
        / "definitions"
    )

    data_home = (
        tmp_path
        / "data"
    )

    identity = validate_new_companion_identity(
        "Rowan",
        "  Rowan Vale  ",
        definitions_dir=definitions,
        data_home=data_home,
    )

    assert identity.id == "rowan"
    assert identity.display_name == "Rowan Vale"

    assert identity.definition_dir == (
        definitions
        / "rowan"
    )

    assert identity.data_dir == (
        data_home
        / "companions"
        / "rowan"
    )

    # Preflight must not create anything.
    assert not definitions.exists()
    assert not data_home.exists()


def test_existing_definition_id_halts(
    tmp_path,
):
    definitions = (
        tmp_path
        / "definitions"
    )

    write_companion(
        definitions,
        "rowan",
        "Rowan",
    )

    with pytest.raises(
        CompanionCreationConflict,
        match="definition already exists",
    ):
        validate_new_companion_identity(
            "rowan",
            "Different Name",
            definitions_dir=definitions,
            data_home=tmp_path / "data",
        )


def test_case_normalized_id_collision_halts(
    tmp_path,
):
    definitions = (
        tmp_path
        / "definitions"
    )

    write_companion(
        definitions,
        "rowan",
        "Rowan",
    )

    with pytest.raises(
        CompanionCreationConflict,
        match="definition already exists",
    ):
        validate_new_companion_identity(
            "ROWAN",
            "Different Name",
            definitions_dir=definitions,
            data_home=tmp_path / "data",
        )


def test_existing_data_directory_halts(
    tmp_path,
):
    definitions = (
        tmp_path
        / "definitions"
    )

    data_home = (
        tmp_path
        / "data"
    )

    data_dir = (
        data_home
        / "companions"
        / "rowan"
    )

    data_dir.mkdir(
        parents=True
    )

    with pytest.raises(
        CompanionCreationConflict,
        match="data directory already exists",
    ):
        validate_new_companion_identity(
            "rowan",
            "Rowan",
            definitions_dir=definitions,
            data_home=data_home,
        )


def test_normalized_display_name_collision_halts(
    tmp_path,
):
    definitions = (
        tmp_path
        / "definitions"
    )

    write_companion(
        definitions,
        "rowan",
        "Rowan Vale",
    )

    with pytest.raises(
        CompanionCreationConflict,
        match="display name already exists",
    ):
        validate_new_companion_identity(
            "juniper",
            "  ROWAN   VALE ",
            definitions_dir=definitions,
            data_home=tmp_path / "data",
        )


def test_preflight_conflict_creates_no_new_paths(
    tmp_path,
):
    definitions = (
        tmp_path
        / "definitions"
    )

    data_home = (
        tmp_path
        / "data"
    )

    write_companion(
        definitions,
        "rowan",
        "Rowan",
    )

    expected_definition = (
        definitions
        / "juniper"
    )

    expected_data = (
        data_home
        / "companions"
        / "juniper"
    )

    with pytest.raises(
        CompanionCreationConflict,
    ):
        validate_new_companion_identity(
            "juniper",
            "ROWAN",
            definitions_dir=definitions,
            data_home=data_home,
        )

    assert not expected_definition.exists()
    assert not expected_data.exists()


def test_seed_memory_normalizes_whitespace():
    from app.companion_creation import SeedMemory

    memory = SeedMemory(
        "  preference ",
        " coffee ",
        " black ",
    )

    assert memory.category == "preference"
    assert memory.key == "coffee"
    assert memory.value == "black"


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("category", ""),
        ("key", "   "),
        ("value", "\n"),
    ],
)
def test_seed_memory_rejects_blank_fields(
    field,
    value,
):
    from app.companion_creation import SeedMemory

    values = {
        "category": "fact",
        "key": "example",
        "value": "Example value",
    }

    values[field] = value

    with pytest.raises(
        ValueError,
        match="required",
    ):
        SeedMemory(**values)


def test_companion_seed_normalizes_identity():
    from app.companion_creation import CompanionSeed

    seed = CompanionSeed(
        id="Rowan",
        display_name="  Rowan   Vale  ",
        prompt_template="  You are Rowan.  ",
    )

    assert seed.id == "rowan"
    assert seed.display_name == "Rowan Vale"
    assert seed.prompt_template == "You are Rowan."


def test_companion_seed_preserves_memory_domains():
    from app.companion_creation import (
        CompanionSeed,
        SeedMemory,
    )

    user_memory = SeedMemory(
        "preference",
        "coffee",
        "black",
    )

    companion_memory = SeedMemory(
        "trait",
        "curiosity",
        "Very curious",
    )

    shared_memory = SeedMemory(
        "event",
        "first_meeting",
        "We first met during setup.",
    )

    seed = CompanionSeed(
        id="rowan",
        display_name="Rowan",
        prompt_template="You are Rowan.",
        user_memories=[user_memory],
        companion_memories=[
            companion_memory
        ],
        shared_memories=[shared_memory],
    )

    assert seed.user_memories == (
        user_memory,
    )

    assert seed.companion_memories == (
        companion_memory,
    )

    assert seed.shared_memories == (
        shared_memory,
    )


def test_companion_seed_accepts_voice_selection():
    from app.companion_creation import CompanionSeed

    seed = CompanionSeed(
        id="rowan",
        display_name="Rowan",
        prompt_template="You are Rowan.",
        voice_provider=" alltalk ",
        voice_name=" Rowan.wav ",
    )

    assert seed.voice_provider == "alltalk"
    assert seed.voice_name == "Rowan.wav"


def test_companion_seed_rejects_blank_prompt():
    from app.companion_creation import CompanionSeed

    with pytest.raises(
        ValueError,
        match="prompt_template is required",
    ):
        CompanionSeed(
            id="rowan",
            display_name="Rowan",
            prompt_template="   ",
        )


def test_companion_seed_rejects_wrong_memory_type():
    from app.companion_creation import CompanionSeed

    with pytest.raises(
        TypeError,
        match="user_memories",
    ):
        CompanionSeed(
            id="rowan",
            display_name="Rowan",
            prompt_template="You are Rowan.",
            user_memories=[
                ("fact", "key", "value")
            ],
        )


def complete_prompt_template():
    return """
You are Rowan.

{{COMPANION_MEMORY}}
{{COMPANION_HISTORICAL}}
{{SHARED_HISTORY}}
{{SHARED_CONTEXT}}
{{USER_MEMORY}}
""".strip()


def test_create_companion_builds_profile_and_database(
    tmp_path,
):
    import sqlite3

    from app.companion_creation import (
        CompanionSeed,
        SeedMemory,
        create_companion,
    )

    definitions = (
        tmp_path
        / "definitions"
    )

    data_home = (
        tmp_path
        / "data"
    )

    seed = CompanionSeed(
        id="Rowan",
        display_name="Rowan",
        prompt_template=(
            complete_prompt_template()
        ),
        voice_provider="alltalk",
        voice_name="Rowan.wav",
        user_memories=[
            SeedMemory(
                "preference",
                "coffee",
                "black",
            ),
        ],
        companion_memories=[
            SeedMemory(
                "trait",
                "curiosity",
                "Very curious",
            ),
        ],
        shared_memories=[
            SeedMemory(
                "event",
                "first_setup",
                "We completed initial setup.",
            ),
        ],
    )

    profile = create_companion(
        seed,
        definitions_dir=definitions,
        data_home=data_home,
    )

    assert profile.id == "rowan"
    assert profile.display_name == "Rowan"
    assert profile.voice_provider == "alltalk"
    assert profile.voice_name == "Rowan.wav"

    assert profile.prompt_file == (
        definitions
        / "rowan"
        / "prompt.md"
    )

    assert (
        profile.prompt_file.read_text(
            encoding="utf-8"
        ).strip()
        == complete_prompt_template()
    )

    assert profile.memory_db_path == (
        data_home
        / "companions"
        / "rowan"
        / "memory.db"
    )

    conn = sqlite3.connect(
        profile.memory_db_path
    )

    try:
        tables = {
            row[0]
            for row in conn.execute(
                """
                SELECT name
                FROM sqlite_master
                WHERE type = 'table'
                  AND name NOT LIKE 'sqlite_%'
                """
            )
        }

        assert tables == {
            "user_memories",
            "companion_memories",
            "shared_memories",
        }

        assert conn.execute(
            """
            SELECT category, key, value
            FROM user_memories
            """
        ).fetchall() == [
            (
                "preference",
                "coffee",
                "black",
            ),
        ]

        assert conn.execute(
            """
            SELECT category, key, value, status
            FROM companion_memories
            """
        ).fetchall() == [
            (
                "trait",
                "curiosity",
                "Very curious",
                "APPROVED",
            ),
        ]

        assert conn.execute(
            """
            SELECT category, key, value, status
            FROM shared_memories
            """
        ).fetchall() == [
            (
                "event",
                "first_setup",
                "We completed initial setup.",
                "APPROVED",
            ),
        ]
    finally:
        conn.close()


def test_create_companion_seeds_ready_greeting_into_runtime_store(
    tmp_path,
):
    from app.companion_creation import (
        CompanionSeed,
        create_companion,
    )
    from app.runtime_conversation import (
        RuntimeConversationStore,
    )

    definitions = (
        tmp_path
        / "definitions"
    )

    data_home = (
        tmp_path
        / "data"
    )

    greeting = (
        "Hey — I’m Rowan. "
        "I’m glad you’re here."
    )

    profile = create_companion(
        CompanionSeed(
            id="rowan",
            display_name="Rowan",
            prompt_template=(
                complete_prompt_template()
            ),
        ),
        definitions_dir=definitions,
        data_home=data_home,
        ready_greeting=greeting,
    )

    assert (
        profile.runtime_db_path
        .is_file()
    )

    exchanges = (
        RuntimeConversationStore(
            profile.runtime_db_path
        )
        .load_exchanges()
    )

    assert len(exchanges) == 1

    exchange = exchanges[0]

    assert exchange.source == "creator"
    assert exchange.kind == "ready_greeting"
    assert exchange.state == "complete"

    assert [
        (
            message.role,
            message.ordinal,
            message.text,
        )
        for message in exchange.messages
    ] == [
        (
            "companion",
            0,
            greeting,
        ),
    ]


def test_create_companion_rolls_back_if_ready_greeting_persistence_fails(
    tmp_path,
    monkeypatch,
):
    import app.companion_creation as creation

    definitions = (
        tmp_path
        / "definitions"
    )

    data_home = (
        tmp_path
        / "data"
    )

    class FailingRuntimeConversationStore:
        def __init__(
            self,
            runtime_db,
        ):
            self.runtime_db = runtime_db

        def save_bootstrap_greeting(
            self,
            greeting,
        ):
            raise RuntimeError(
                "simulated runtime greeting failure"
            )

    monkeypatch.setattr(
        creation,
        "RuntimeConversationStore",
        FailingRuntimeConversationStore,
    )

    with pytest.raises(
        RuntimeError,
        match="simulated runtime greeting failure",
    ):
        creation.create_companion(
            creation.CompanionSeed(
                id="rowan",
                display_name="Rowan",
                prompt_template=(
                    complete_prompt_template()
                ),
            ),
            definitions_dir=definitions,
            data_home=data_home,
            ready_greeting="Hello from Rowan.",
        )

    assert not (
        definitions
        / "rowan"
    ).exists()

    assert not (
        data_home
        / "companions"
        / "rowan"
    ).exists()


def test_create_companion_writes_loadable_manifest(
    tmp_path,
):
    import tomllib

    from app.companion_creation import (
        CompanionSeed,
        create_companion,
    )

    definitions = (
        tmp_path
        / "definitions"
    )

    data_home = (
        tmp_path
        / "data"
    )

    profile = create_companion(
        CompanionSeed(
            id="rowan",
            display_name='Rowan "Vale"',
            prompt_template=(
                complete_prompt_template()
            ),
            voice_provider="alltalk",
            voice_name='Rowan "Warm".wav',
        ),
        definitions_dir=definitions,
        data_home=data_home,
    )

    manifest_path = (
        profile.definition_dir
        / "companion.toml"
    )

    with manifest_path.open("rb") as handle:
        manifest = tomllib.load(handle)

    assert manifest["id"] == "rowan"
    assert (
        manifest["display_name"]
        == 'Rowan "Vale"'
    )

    assert (
        manifest["prompt"]["file"]
        == "prompt.md"
    )

    assert (
        manifest["voice"]["provider"]
        == "alltalk"
    )

    assert (
        manifest["voice"]["name"]
        == 'Rowan "Warm".wav'
    )


def test_create_companion_rejects_incomplete_prompt_before_writes(
    tmp_path,
):
    from app.companion_creation import (
        CompanionSeed,
        create_companion,
    )

    definitions = (
        tmp_path
        / "definitions"
    )

    data_home = (
        tmp_path
        / "data"
    )

    seed = CompanionSeed(
        id="rowan",
        display_name="Rowan",
        prompt_template="You are Rowan.",
    )

    with pytest.raises(
        ValueError,
        match="missing required runtime markers",
    ):
        create_companion(
            seed,
            definitions_dir=definitions,
            data_home=data_home,
        )

    assert not (
        definitions
        / "rowan"
    ).exists()

    assert not (
        data_home
        / "companions"
        / "rowan"
    ).exists()


def test_create_companion_rolls_back_partial_creation(
    tmp_path,
    monkeypatch,
):
    import app.companion_creation as creation

    definitions = (
        tmp_path
        / "definitions"
    )

    data_home = (
        tmp_path
        / "data"
    )

    seed = creation.CompanionSeed(
        id="rowan",
        display_name="Rowan",
        prompt_template=(
            complete_prompt_template()
        ),
    )

    def fail_initialization(memory_db):
        raise RuntimeError(
            "simulated initialization failure"
        )

    monkeypatch.setattr(
        creation,
        "init_memory",
        fail_initialization,
    )

    with pytest.raises(
        RuntimeError,
        match="simulated initialization failure",
    ):
        creation.create_companion(
            seed,
            definitions_dir=definitions,
            data_home=data_home,
        )

    assert not (
        definitions
        / "rowan"
    ).exists()

    assert not (
        data_home
        / "companions"
        / "rowan"
    ).exists()


def test_canonical_voice_publication_is_required_and_rolls_back(
    tmp_path,
):
    import app.companion_creation as creation
    from app.creator.voice_identity import (
        CanonicalVoiceIdentity,
        CreatorVoiceCandidate,
    )

    definitions = (
        tmp_path
        / "definitions"
    )

    data_home = (
        tmp_path
        / "data"
    )

    candidate = CreatorVoiceCandidate(
        provider_id="qwen",
        candidate_id="candidate-001",
        kind="designed",
    )

    canonical = (
        CanonicalVoiceIdentity
        .accepted_candidate(
            candidate,
            canonical_voice_id="Rowan",
        )
    )

    seed = creation.CompanionSeed(
        id="rowan",
        display_name="Rowan",
        prompt_template=(
            complete_prompt_template()
        ),
        canonical_voice=canonical,
    )

    with pytest.raises(
        ValueError,
        match="asset publisher",
    ):
        creation.create_companion(
            seed,
            definitions_dir=definitions,
            data_home=data_home,
        )

    assert not (
        definitions
        / "rowan"
    ).exists()

    assert not (
        data_home
        / "companions"
        / "rowan"
    ).exists()

    expected_data_dir = (
        data_home
        / "companions"
        / "rowan"
    )

    class FailingPublisher:
        def publish(
            self,
            identity,
            companion_data_dir,
        ):
            assert identity == canonical

            assert (
                companion_data_dir
                == expected_data_dir
            )

            (
                companion_data_dir
                / "canonical-publication-started"
            ).write_text(
                "temporary",
                encoding="utf-8",
            )

            raise RuntimeError(
                "simulated canonical publication failure"
            )

    with pytest.raises(
        RuntimeError,
        match="simulated canonical publication failure",
    ):
        creation.create_companion(
            seed,
            definitions_dir=definitions,
            data_home=data_home,
            canonical_voice_asset_publisher=(
                FailingPublisher()
            ),
        )

    assert not (
        definitions
        / "rowan"
    ).exists()

    assert not expected_data_dir.exists()


def test_create_companion_does_not_change_active_runtime(
    tmp_path,
    monkeypatch,
):
    from app.companion_creation import (
        CompanionSeed,
        create_companion,
    )

    definitions = (
        tmp_path
        / "definitions"
    )

    data_home = (
        tmp_path
        / "data"
    )

    monkeypatch.setenv(
        "COMPANION_ACTIVE_ID",
        "existing-companion",
    )

    create_companion(
        CompanionSeed(
            id="rowan",
            display_name="Rowan",
            prompt_template=(
                complete_prompt_template()
            ),
        ),
        definitions_dir=definitions,
        data_home=data_home,
    )

    assert (
        os.environ[
            "COMPANION_ACTIVE_ID"
        ]
        == "existing-companion"
    )



def test_create_companion_without_voice_omits_voice_manifest(
    tmp_path,
):
    import tomllib

    from app.companion_creation import (
        CompanionSeed,
        create_companion,
    )

    definitions = (
        tmp_path
        / "definitions"
    )

    data_home = (
        tmp_path
        / "data"
    )

    profile = create_companion(
        CompanionSeed(
            id="rowan-no-voice",
            display_name="Rowan",
            prompt_template=(
                complete_prompt_template()
            ),
            voice_provider=None,
            voice_name=None,
        ),
        definitions_dir=definitions,
        data_home=data_home,
    )

    assert profile.voice_provider is None
    assert profile.voice_name is None

    with (
        profile.definition_dir
        / "companion.toml"
    ).open(
        "rb"
    ) as handle:
        manifest = tomllib.load(
            handle
        )

    assert "voice" not in manifest
