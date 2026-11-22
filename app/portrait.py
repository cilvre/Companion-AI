"""Starter portrait uploads for companions.

A portrait is a single image a user uploads to give their companion a
face before (or without) photo generation. Portraits live in the
companion's DATA directory, never the definition directory, so uploads
survive repository updates and work for created companions whose
definition may be read-only.

Uploads arrive as raw request bodies (no multipart dependency); the
server trusts nothing but the magic bytes.
"""

from pathlib import Path


MAX_PORTRAIT_BYTES = 8 * 1024 * 1024

PORTRAIT_BASENAME = "portrait"

_MAGIC_FORMATS = (
    (b"\x89PNG\r\n\x1a\n", "png"),
    (b"\xff\xd8\xff", "jpeg"),
)


class PortraitError(ValueError):
    """Raised for rejected uploads; message is user-facing."""


def sniff_image_format(content: bytes) -> str | None:
    """Return 'png', 'jpeg', or 'webp' from magic bytes, else None."""

    for magic, fmt in _MAGIC_FORMATS:
        if content.startswith(magic):
            return fmt

    if (
        content[:4] == b"RIFF"
        and content[8:12] == b"WEBP"
    ):
        return "webp"

    return None


def validate_portrait(content: bytes) -> str:
    """Validate raw upload bytes; return the detected format."""

    if not content:
        raise PortraitError("The uploaded file is empty.")

    if len(content) > MAX_PORTRAIT_BYTES:
        raise PortraitError(
            "The portrait image is too large "
            "(limit is 8 MB)."
        )

    fmt = sniff_image_format(content)

    if fmt is None:
        raise PortraitError(
            "The portrait must be a PNG, JPEG, or "
            "WebP image."
        )

    return fmt


def portrait_path_for(
    data_dir: Path,
    fmt: str,
) -> Path:
    return Path(data_dir) / f"{PORTRAIT_BASENAME}.{fmt}"


def find_portrait(data_dir: Path) -> Path | None:
    """Return the stored portrait file for a data dir, if any."""

    data_dir = Path(data_dir)

    for fmt in ("png", "jpeg", "webp"):
        candidate = portrait_path_for(data_dir, fmt)
        if candidate.is_file():
            return candidate

    return None


def save_portrait(data_dir: Path, content: bytes) -> Path:
    """Validate and store an upload, replacing any previous portrait."""

    fmt = validate_portrait(content)

    data_dir = Path(data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)

    target = portrait_path_for(data_dir, fmt)

    # Replace any portrait stored under a different format.
    previous = find_portrait(data_dir)
    if previous is not None and previous != target:
        previous.unlink(missing_ok=True)

    temporary = target.with_suffix(target.suffix + ".tmp")
    temporary.write_bytes(content)
    temporary.replace(target)

    return target


def delete_portrait(data_dir: Path) -> bool:
    """Remove a stored portrait; return whether one existed."""

    existing = find_portrait(Path(data_dir))

    if existing is None:
        return False

    existing.unlink(missing_ok=True)
    return True
