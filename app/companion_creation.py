from dataclasses import dataclass
from pathlib import Path
import unicodedata

from app.companion import (
    COMPANION_ID_PATTERN,
    load_companion,
)
from app.paths import (
    companion_data_dir,
    companion_definitions_dir,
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
