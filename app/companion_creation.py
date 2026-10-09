from dataclasses import dataclass
import json
from pathlib import Path
import shutil
import unicodedata

from app.creator.voice_identity import (
    CanonicalVoiceIdentity,
)
from app.creator.voice_canonicalization import (
    CreatorVoiceCanonicalAssetPublisher,
)
from app.creator.voice_resolution import (
    CreatorVoiceSetupResolution,
)

from app.companion import (
    COMPANION_ID_PATTERN,
    load_companion,
)
from app.paths import (
    companion_data_dir,
    companion_definitions_dir,
)
from app.memory_companion import save_companion_memory
from app.memory_shared import save_shared_memory
from app.memory_storage import init_memory
from app.memory_user import save_user_memory
from app.prompt_template import (
    missing_prompt_markers,
)
from app.runtime_conversation import (
    RuntimeConversationStore,
)


class CompanionCreationConflict(RuntimeError):
    """Creation would collide with an existing companion."""


@dataclass(frozen=True)
class CompanionCreationIdentity:
    id: str
    display_name: str
    definition_dir: Path
    data_dir: Path


def normalize_companion_id(
    companion_id: str,
) -> str:
    normalized = (
        unicodedata.normalize(
            "NFKC",
            companion_id,
        )
        .strip()
        .casefold()
    )

    if not COMPANION_ID_PATTERN.fullmatch(
        normalized
    ):
        raise ValueError(
            "Invalid companion id: "
            f"{companion_id!r}"
        )

    return normalized


def normalize_display_name(
    display_name: str,
) -> str:
    normalized = unicodedata.normalize(
        "NFKC",
        display_name,
    )

    normalized = " ".join(
        normalized.split()
    )

    return normalized.casefold()


def validate_new_companion_identity(
    companion_id: str,
    display_name: str,
    *,
    definitions_dir: Path | None = None,
    data_home: Path | None = None,
) -> CompanionCreationIdentity:
    normalized_id = normalize_companion_id(
        companion_id
    )

    clean_display_name = " ".join(
        unicodedata.normalize(
            "NFKC",
            display_name,
        ).split()
    )

    if not clean_display_name:
        raise ValueError(
            "Companion display_name is required"
        )

    definitions_dir = (
        Path(definitions_dir)
        if definitions_dir is not None
        else companion_definitions_dir()
    )

    definition_dir = (
        definitions_dir
        / normalized_id
    )

    if data_home is None:
        data_dir = companion_data_dir(
            normalized_id
        )
    else:
        data_dir = (
            Path(data_home)
            / "companions"
            / normalized_id
        )

    # The canonical companion ID owns both its definition and
    # its writable data directory. Either existing path blocks
    # creation before anything is written.
    if definition_dir.exists():
        raise CompanionCreationConflict(
            "Companion definition already exists "
            f"for id {normalized_id!r}: "
            f"{definition_dir}"
        )

    if data_dir.exists():
        raise CompanionCreationConflict(
            "Companion data directory already exists "
            f"for id {normalized_id!r}: "
            f"{data_dir}"
        )

    requested_name = normalize_display_name(
        clean_display_name
    )

    if definitions_dir.is_dir():
        for candidate in sorted(
            definitions_dir.iterdir()
        ):
            if not candidate.is_dir():
                continue

            manifest = (
                candidate
                / "companion.toml"
            )

            if not manifest.is_file():
                continue

            existing = load_companion(
                candidate.name,
                definitions_dir=definitions_dir,
                data_home=data_home,
            )

            if (
                normalize_display_name(
                    existing.display_name
                )
                == requested_name
            ):
                raise CompanionCreationConflict(
                    "Companion display name already "
                    "exists: "
                    f"{clean_display_name!r} conflicts "
                    f"with companion {existing.id!r}"
                )

    return CompanionCreationIdentity(
        id=normalized_id,
        display_name=clean_display_name,
        definition_dir=definition_dir,
        data_dir=data_dir,
    )


@dataclass(frozen=True)
class SeedMemory:
    """
    One approved memory supplied while creating a companion.

    The memory domain is determined by which CompanionSeed
    collection contains this record.
    """

    category: str
    key: str
    value: str

    def __post_init__(self):
        category = self.category.strip()
        key = self.key.strip()
        value = self.value.strip()

        if not category:
            raise ValueError(
                "Seed memory category is required"
            )

        if not key:
            raise ValueError(
                "Seed memory key is required"
            )

        if not value:
            raise ValueError(
                "Seed memory value is required"
            )

        object.__setattr__(
            self,
            "category",
            category,
        )

        object.__setattr__(
            self,
            "key",
            key,
        )

        object.__setattr__(
            self,
            "value",
            value,
        )


@dataclass(frozen=True)
class CompanionSeed:
    """
    Structured bootstrap input for creating one companion.

    This is creation input, not persistent runtime configuration.
    """

    id: str
    display_name: str
    prompt_template: str

    canonical_voice: CanonicalVoiceIdentity | None = None
    voice_disposition: str | None = None

    # Legacy/runtime delivery identity. Canonical voice identity is
    # application-owned and persisted separately.
    voice_provider: str | None = None
    voice_name: str | None = None

    user_memories: tuple[SeedMemory, ...] = ()
    companion_memories: tuple[SeedMemory, ...] = ()
    shared_memories: tuple[SeedMemory, ...] = ()

    def __post_init__(self):
        normalized_id = normalize_companion_id(
            self.id
        )

        display_name = " ".join(
            unicodedata.normalize(
                "NFKC",
                self.display_name,
            ).split()
        )

        if not display_name:
            raise ValueError(
                "Companion display_name is required"
            )

        prompt_template = (
            self.prompt_template.strip()
        )

        if not prompt_template:
            raise ValueError(
                "Companion prompt_template is required"
            )

        canonical_voice = (
            self.canonical_voice
        )

        if (
            canonical_voice is not None
            and not isinstance(
                canonical_voice,
                CanonicalVoiceIdentity,
            )
        ):
            raise TypeError(
                "canonical_voice must be a "
                "CanonicalVoiceIdentity or None"
            )

        voice_provider = self.voice_provider
        voice_name = self.voice_name

        if voice_provider is not None:
            voice_provider = (
                voice_provider.strip()
                or None
            )

        if voice_name is not None:
            voice_name = (
                voice_name.strip()
                or None
            )

        voice_resolution = (
            CreatorVoiceSetupResolution(
                canonical_voice=(
                    canonical_voice
                ),
                disposition=(
                    self.voice_disposition
                ),
            )
        )

        voice_disposition = (
            voice_resolution.disposition
        )

        if (
            voice_disposition is not None
            and (
                voice_provider is not None
                or voice_name is not None
            )
        ):
            raise ValueError(
                "A deferred or no-voice companion "
                "cannot have runtime voice delivery "
                "configuration"
            )

        memory_fields = (
            "user_memories",
            "companion_memories",
            "shared_memories",
        )

        object.__setattr__(
            self,
            "id",
            normalized_id,
        )

        object.__setattr__(
            self,
            "display_name",
            display_name,
        )

        object.__setattr__(
            self,
            "prompt_template",
            prompt_template,
        )

        object.__setattr__(
            self,
            "canonical_voice",
            voice_resolution.canonical_voice,
        )

        object.__setattr__(
            self,
            "voice_disposition",
            (
                voice_disposition.value
                if voice_disposition
                is not None
                else None
            ),
        )

        object.__setattr__(
            self,
            "voice_provider",
            voice_provider,
        )

        object.__setattr__(
            self,
            "voice_name",
            voice_name,
        )

        for field_name in memory_fields:
            memories = tuple(
                getattr(
                    self,
                    field_name,
                )
            )

            if not all(
                isinstance(
                    memory,
                    SeedMemory,
                )
                for memory in memories
            ):
                raise TypeError(
                    f"{field_name} must contain "
                    "SeedMemory records"
                )

            object.__setattr__(
                self,
                field_name,
                memories,
            )


def _toml_string(value: str) -> str:
    """
    Encode one Python string as a TOML-compatible basic string.

    JSON string escaping is compatible with the subset needed by
    companion manifests.
    """

    return json.dumps(
        value,
        ensure_ascii=False,
    )


def _build_companion_manifest(
    seed: CompanionSeed,
) -> str:
    lines = [
        f"id = {_toml_string(seed.id)}",
        (
            "display_name = "
            f"{_toml_string(seed.display_name)}"
        ),
        "",
        "[prompt]",
        'file = "prompt.md"',
    ]

    canonical_voice = (
        seed.canonical_voice
    )

    if (
        canonical_voice is not None
        or seed.voice_disposition is not None
        or seed.voice_provider is not None
        or seed.voice_name is not None
    ):
        lines.extend(
            [
                "",
                "[voice]",
            ]
        )

        if seed.voice_provider is not None:
            lines.append(
                "provider = "
                + _toml_string(
                    seed.voice_provider
                )
            )

        if seed.voice_name is not None:
            lines.append(
                "name = "
                + _toml_string(
                    seed.voice_name
                )
            )

        if seed.voice_disposition is not None:
            lines.append(
                "disposition = "
                + _toml_string(
                    seed.voice_disposition
                )
            )

        if canonical_voice is not None:
            lines.extend(
                [
                    "",
                    "[voice.canonical]",
                    (
                        "id = "
                        + _toml_string(
                            canonical_voice
                            .canonical_voice_id
                        )
                    ),
                    (
                        "source_provider = "
                        + _toml_string(
                            canonical_voice
                            .source_provider_id
                        )
                    ),
                    (
                        "source_candidate = "
                        + _toml_string(
                            canonical_voice
                            .source_candidate_id
                        )
                    ),
                    (
                        "source_kind = "
                        + _toml_string(
                            canonical_voice
                            .source_kind
                            .value
                        )
                    ),
                ]
            )

    return "\n".join(lines) + "\n"


def _validate_creation_seed(
    seed: CompanionSeed,
) -> None:
    missing = missing_prompt_markers(
        seed.prompt_template
    )

    if missing:
        raise ValueError(
            "Companion prompt_template is missing "
            "required runtime markers: "
            + ", ".join(missing)
        )


def create_companion(
    seed: CompanionSeed,
    *,
    definitions_dir: Path | None = None,
    data_home: Path | None = None,
    canonical_voice_asset_publisher=None,
    ready_greeting=None,
):
    """
    Create one new companion from validated bootstrap input.

    Creation is fail-closed:
    - identity collisions are checked before writes;
    - directories are created with exist_ok=False;
    - only paths created by this invocation are removed on failure;
    - the active-companion setting is not modified.
    """

    if not isinstance(seed, CompanionSeed):
        raise TypeError(
            "seed must be a CompanionSeed"
        )

    if (
        canonical_voice_asset_publisher
        is not None
        and not isinstance(
            canonical_voice_asset_publisher,
            CreatorVoiceCanonicalAssetPublisher,
        )
    ):
        raise TypeError(
            "canonical_voice_asset_publisher "
            "must implement "
            "CreatorVoiceCanonicalAssetPublisher "
            "or be None"
        )

    if (
        seed.canonical_voice is not None
        and canonical_voice_asset_publisher
        is None
    ):
        raise ValueError(
            "Canonical voice creation requires "
            "a canonical voice asset publisher"
        )

    if ready_greeting is not None:
        if not isinstance(
            ready_greeting,
            str,
        ):
            raise TypeError(
                "ready_greeting must be a "
                "string or None"
            )

        if not ready_greeting.strip():
            raise ValueError(
                "ready_greeting cannot be blank"
            )

    _validate_creation_seed(seed)

    identity = validate_new_companion_identity(
        seed.id,
        seed.display_name,
        definitions_dir=definitions_dir,
        data_home=data_home,
    )

    created_definition_dir = False
    created_data_dir = False

    try:
        identity.definition_dir.mkdir(
            parents=True,
            exist_ok=False,
        )

        created_definition_dir = True

        identity.data_dir.mkdir(
            parents=True,
            exist_ok=False,
        )

        created_data_dir = True

        if seed.canonical_voice is not None:
            (
                canonical_voice_asset_publisher
                .publish(
                    seed.canonical_voice,
                    identity.data_dir,
                )
            )

        manifest_path = (
            identity.definition_dir
            / "companion.toml"
        )

        prompt_path = (
            identity.definition_dir
            / "prompt.md"
        )

        with manifest_path.open(
            "x",
            encoding="utf-8",
        ) as handle:
            handle.write(
                _build_companion_manifest(
                    seed
                )
            )

        with prompt_path.open(
            "x",
            encoding="utf-8",
        ) as handle:
            handle.write(
                seed.prompt_template
            )

            if not seed.prompt_template.endswith(
                "\n"
            ):
                handle.write("\n")

        memory_db = (
            identity.data_dir
            / "memory.db"
        )

        init_memory(memory_db)

        for memory in seed.user_memories:
            save_user_memory(
                memory_db,
                memory.category,
                memory.key,
                memory.value,
            )

        for memory in seed.companion_memories:
            save_companion_memory(
                memory_db,
                memory.category,
                memory.key,
                memory.value,
                status="APPROVED",
            )

        for memory in seed.shared_memories:
            save_shared_memory(
                memory_db,
                memory.category,
                memory.key,
                memory.value,
                status="APPROVED",
            )

        if ready_greeting is not None:
            runtime_store = (
                RuntimeConversationStore(
                    identity.data_dir
                    / "runtime.db"
                )
            )

            runtime_store.save_bootstrap_greeting(
                ready_greeting
            )

        return load_companion(
            identity.id,
            definitions_dir=(
                identity.definition_dir.parent
            ),
            data_home=data_home,
        )

    except Exception:
        if created_data_dir:
            shutil.rmtree(
                identity.data_dir
            )

        if created_definition_dir:
            shutil.rmtree(
                identity.definition_dir
            )

        raise
