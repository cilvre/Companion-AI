from dataclasses import dataclass, field
import os
from pathlib import Path
import re
import tomllib

from app.creator.voice_identity import (
    CanonicalVoiceIdentity,
)
from app.creator.voice_resolution import (
    CreatorVoiceSetupResolution,
)

from app.paths import (
    companion_data_dir,
    companion_definitions_dir,
)
from app.portrait import find_portrait


COMPANION_ID_PATTERN = re.compile(
    r"^[a-z0-9][a-z0-9_-]*$"
)


@dataclass(frozen=True)
class CompanionProfile:
    id: str
    display_name: str
    definition_dir: Path
    data_dir: Path
    canonical_voice: CanonicalVoiceIdentity | None = None
    voice_disposition: str | None = None
    voice_provider: str | None = None
    voice_name: str | None = None
    prompt_file: Path | None = None
    default_avatar: Path | None = None
    avatar_variants: dict[str, Path] = field(
        default_factory=dict
    )

    @property
    def memory_db_path(self) -> Path:
        return self.data_dir / "memory.db"

    @property
    def runtime_db_path(self) -> Path:
        return self.data_dir / "runtime.db"

    def avatar_for(
        self,
        state: str | None = None,
    ) -> Path | None:
        if state:
            variant = self.avatar_variants.get(
                state
            )

            if variant is not None:
                return variant

        # A user-uploaded starter portrait (stored in the companion's
        # data directory) overrides the definition's default avatar.
        portrait = find_portrait(self.data_dir)

        if portrait is not None:
            return portrait

        return self.default_avatar


def _validate_companion_id(
    companion_id: str,
) -> None:
    if not COMPANION_ID_PATTERN.fullmatch(
        companion_id
    ):
        raise ValueError(
            "Invalid companion id: "
            f"{companion_id!r}"
        )


def _resolve_companion_path(
    definition_dir: Path,
    value: str | None,
    field_name: str,
) -> Path | None:
    if not value:
        return None

    relative = Path(value)

    if relative.is_absolute():
        raise ValueError(
            f"{field_name} must be relative "
            "to the companion directory"
        )

    base = definition_dir.resolve()
    resolved = (
        definition_dir
        / relative
    ).resolve()

    if not resolved.is_relative_to(base):
        raise ValueError(
            f"{field_name} escapes the "
            "companion directory"
        )

    return resolved


def load_companion(
    companion_id: str,
    *,
    definitions_dir: Path | None = None,
    data_home: Path | None = None,
) -> CompanionProfile:
    _validate_companion_id(companion_id)

    definitions_dir = (
        Path(definitions_dir)
        if definitions_dir is not None
        else companion_definitions_dir()
    )

    definition_dir = (
        definitions_dir
        / companion_id
    )

    manifest_path = (
        definition_dir
        / "companion.toml"
    )

    if not manifest_path.is_file():
        raise FileNotFoundError(
            "Companion manifest not found: "
            f"{manifest_path}"
        )

    with manifest_path.open("rb") as handle:
        manifest = tomllib.load(handle)

    manifest_id = manifest.get("id")

    if manifest_id != companion_id:
        raise ValueError(
            "Companion manifest id does not "
            "match its directory: "
            f"{manifest_id!r} != "
            f"{companion_id!r}"
        )

    display_name = str(
        manifest.get("display_name", "")
    ).strip()

    if not display_name:
        raise ValueError(
            "Companion display_name is required"
        )

    voice = manifest.get("voice", {})

    if not isinstance(
        voice,
        dict,
    ):
        raise ValueError(
            "Companion voice configuration "
            "must be a table"
        )

    canonical_value = voice.get(
        "canonical"
    )

    canonical_voice = None

    if canonical_value is not None:
        if not isinstance(
            canonical_value,
            dict,
        ):
            raise ValueError(
                "Companion canonical voice "
                "must be a table"
            )

        expected_canonical_fields = {
            "id",
            "source_provider",
            "source_candidate",
            "source_kind",
        }

        actual_canonical_fields = set(
            canonical_value
        )

        if (
            actual_canonical_fields
            != expected_canonical_fields
        ):
            missing = (
                expected_canonical_fields
                - actual_canonical_fields
            )

            extra = (
                actual_canonical_fields
                - expected_canonical_fields
            )

            if missing:
                field_name = sorted(
                    missing
                )[0]

                raise ValueError(
                    "Companion canonical voice "
                    "is missing field: "
                    f"{field_name}"
                )

            field_name = sorted(
                extra
            )[0]

            raise ValueError(
                "Companion canonical voice "
                "contains unknown field: "
                f"{field_name}"
            )

        canonical_voice = (
            CanonicalVoiceIdentity(
                canonical_voice_id=(
                    canonical_value[
                        "id"
                    ]
                ),
                source_provider_id=(
                    canonical_value[
                        "source_provider"
                    ]
                ),
                source_candidate_id=(
                    canonical_value[
                        "source_candidate"
                    ]
                ),
                source_kind=(
                    canonical_value[
                        "source_kind"
                    ]
                ),
            )
        )

    voice_resolution = (
        CreatorVoiceSetupResolution(
            canonical_voice=canonical_voice,
            disposition=voice.get(
                "disposition"
            ),
        )
    )

    voice_disposition = (
        voice_resolution.disposition
    )

    if (
        voice_disposition is not None
        and (
            voice.get("provider")
            is not None
            or voice.get("name")
            is not None
        )
    ):
        raise ValueError(
            "A deferred or no-voice companion "
            "cannot have runtime voice delivery "
            "configuration"
        )

    prompt = manifest.get("prompt", {})
    avatar = manifest.get("avatar", {})

    variant_values = avatar.get(
        "variants",
        {},
    )

    if not isinstance(variant_values, dict):
        raise ValueError(
            "avatar.variants must be a table"
        )

    avatar_variants = {
        state: _resolve_companion_path(
            definition_dir,
            path,
            f"avatar.variants.{state}",
        )
        for state, path
        in variant_values.items()
    }

    if data_home is None:
        data_dir = companion_data_dir(
            companion_id
        )
    else:
        data_dir = (
            Path(data_home)
            / "companions"
            / companion_id
        )

    return CompanionProfile(
        id=companion_id,
        display_name=display_name,
        definition_dir=definition_dir,
        data_dir=data_dir,
        canonical_voice=(
            voice_resolution
            .canonical_voice
        ),
        voice_disposition=(
            voice_disposition.value
            if voice_disposition
            is not None
            else None
        ),
        voice_provider=voice.get(
            "provider"
        ),
        voice_name=voice.get("name"),
        prompt_file=_resolve_companion_path(
            definition_dir,
            prompt.get("file"),
            "prompt.file",
        ),
        default_avatar=_resolve_companion_path(
            definition_dir,
            avatar.get("default"),
            "avatar.default",
        ),
        avatar_variants=avatar_variants,
    )


def discover_companions(
    *,
    definitions_dir: Path | None = None,
    data_home: Path | None = None,
) -> list[CompanionProfile]:
    """
    Discover loadable companion definitions.

    A companion definition is a directory containing
    companion.toml.

    Directories without a manifest and ordinary files are ignored.
    A discovered manifest that is invalid is not silently skipped;
    load_companion() raises so broken companion definitions remain
    visible instead of disappearing from the chooser.

    Results are ordered by display name, then companion id, so
    presentation layers receive deterministic chooser ordering.
    """
    definitions_dir = (
        Path(definitions_dir)
        if definitions_dir is not None
        else companion_definitions_dir()
    )

    if not definitions_dir.exists():
        return []

    if not definitions_dir.is_dir():
        raise NotADirectoryError(
            "Companion definitions path is not a directory: "
            f"{definitions_dir}"
        )

    profiles = []

    for definition_dir in definitions_dir.iterdir():
        if not definition_dir.is_dir():
            continue

        manifest_path = (
            definition_dir
            / "companion.toml"
        )

        if not manifest_path.is_file():
            continue

        profiles.append(
            load_companion(
                definition_dir.name,
                definitions_dir=definitions_dir,
                data_home=data_home,
            )
        )

    profiles.sort(
        key=lambda profile: (
            profile.display_name.casefold(),
            profile.id,
        )
    )

    return profiles


def load_active_companion(
    *,
    definitions_dir: Path | None = None,
    data_home: Path | None = None,
) -> CompanionProfile:
    """
    Load the companion already activated by application bootstrap.

    Startup selection is deliberately handled outside app.config.
    Runtime modules consume COMPANION_ACTIVE_ID only after a bootstrap
    path has selected a companion.
    """
    companion_id = os.environ.get(
        "COMPANION_ACTIVE_ID"
    )

    if not companion_id:
        raise ValueError(
            "No active companion is configured. "
            "COMPANION_ACTIVE_ID must be established "
            "before loading the runtime."
        )

    return load_companion(
        companion_id,
        definitions_dir=definitions_dir,
        data_home=data_home,
    )
