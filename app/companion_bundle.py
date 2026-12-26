"""Companion export/import bundles.

Implements docs/companion-export-design.md: one portable file per
companion, two scopes (base = identity, full = identity + history),
safe-by-default import with per-component conflict rules.

A bundle is a zip archive (cross-platform, no symlinks/exec bits)
holding a manifest plus payload files addressed by forward-slash
paths. Every payload file carries a sha256 that import verifies
before writing anything.
"""

import getpass
import hashlib
import io
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

from app.companion import IMAGE_IDENTITY_OVERLAY_FILENAME, load_companion
from app.companion_deletion import trash_home
from app.paths import companion_data_home, companion_definitions_dir
from app.portrait import find_portrait

BUNDLE_FORMAT_VERSION = 1
BUNDLE_SUFFIX = ".cabundle"

SCOPE_BASE = "base"
SCOPE_FULL = "full"
VALID_SCOPES = (SCOPE_BASE, SCOPE_FULL)

# Name fragments marking local scratch/backups that never travel.
_EXCLUDED_NAME_PARTS = (".bak", ".backup", ".tmp", "~")

_COMPANION_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")


class BundleError(RuntimeError):
    """Any bundle construction, verification, or conflict failure."""


def voice_asset_dir(voice_id, provider="qwen", data_home=None):
    """Provisioned voice asset directory for one voice id."""
    home = Path(data_home) if data_home else companion_data_home()
    return home / "speech" / provider / "voices" / voice_id


def _excluded(name):
    lowered = name.lower()
    return any(part in lowered for part in _EXCLUDED_NAME_PARTS)


def _walk_files(root):
    root = Path(root)
    if not root.is_dir():
        return
    for path in sorted(root.rglob("*")):
        if path.is_file() and not _excluded(path.name):
            yield path


def _sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _safe_member(name):
    """Reject zip/manifest paths that could escape the target tree."""
    if name.startswith("/") or "\\" in name:
        return False
    if len(name) > 1 and name[1] == ":":  # windows drive
        return False
    parts = Path(name).parts
    if ".." in parts or (parts and parts[0].startswith("/")):
        return False
    return not Path(name).is_absolute()


def _sqlite_backup_copy(source, destination):
    """Copy a live SQLite db safely (backup API, not raw file copy).

    Note: ``with sqlite3.connect(...)`` only manages the transaction,
    it does NOT close the connection. The handles must be closed
    explicitly or Windows keeps the staged file locked and the caller
    cannot delete its staging tempdir (POSIX silently allows unlinking
    open files, which hid this for a long time).
    """
    source = Path(source)
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    src = sqlite3.connect(source)
    dst = sqlite3.connect(destination)
    try:
        src.backup(dst)
    finally:
        src.close()
        dst.close()


# ---------------------------------------------------------------- encryption
#
# An encrypted bundle is an envelope wrapping the ordinary zip:
#
#   magic(7) "CABENC1" | format(1)=0x01 | salt(16) | nonce(12) | ciphertext+tag
#
# The key is scrypt(passphrase, salt, n=2**15, r=8, p=1) -> 32 bytes and
# AES-256-GCM seals the whole zip with the header as additional
# authenticated data. The envelope is orthogonal to the bundle format:
# manifest, checksums, and the verify-before-write pipeline are untouched.

ENVELOPE_MAGIC = b"CABENC1"
ENVELOPE_FORMAT = 1
_SCRYPT_N = 2 ** 15
_SCRYPT_R = 8
_SCRYPT_P = 1
_SALT_BYTES = 16
_NONCE_BYTES = 12


def is_encrypted_bundle(path):
    """True when the file starts with the encryption envelope magic."""
    try:
        with Path(path).open("rb") as handle:
            return handle.read(len(ENVELOPE_MAGIC)) == ENVELOPE_MAGIC
    except OSError:
        return False


def _derive_key(passphrase, salt):
    from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

    return Scrypt(
        salt=salt, length=32, n=_SCRYPT_N, r=_SCRYPT_R, p=_SCRYPT_P
    ).derive(passphrase.encode("utf-8"))


def _encrypt_zip(zip_bytes, passphrase):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    salt = os.urandom(_SALT_BYTES)
    nonce = os.urandom(_NONCE_BYTES)
    key = _derive_key(passphrase, salt)
    header = ENVELOPE_MAGIC + bytes([ENVELOPE_FORMAT]) + salt + nonce
    ciphertext = AESGCM(key).encrypt(nonce, zip_bytes, header)
    return header + ciphertext


def _decrypt_bundle(data, passphrase):
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    header_len = len(ENVELOPE_MAGIC) + 1 + _SALT_BYTES + _NONCE_BYTES
    if len(data) < header_len:
        raise BundleError("encrypted bundle is truncated")
    if data[len(ENVELOPE_MAGIC)] != ENVELOPE_FORMAT:
        raise BundleError(
            f"unsupported envelope format {data[len(ENVELOPE_MAGIC)]!r}"
        )
    salt = data[len(ENVELOPE_MAGIC) + 1 : len(ENVELOPE_MAGIC) + 1 + _SALT_BYTES]
    nonce = data[len(ENVELOPE_MAGIC) + 1 + _SALT_BYTES : header_len]
    header = data[:header_len]
    key = _derive_key(passphrase, salt)
    try:
        return AESGCM(key).decrypt(nonce, data[header_len:], header)
    except InvalidTag:
        raise BundleError(
            "decryption failed: wrong passphrase or corrupted bundle"
        ) from None


def resolve_passphrase(passphrase_file=None, *, prompt, required=False,
                       interactive=True):
    """Collect a passphrase from file, env, or interactive prompt.

    Never reads argv: the passphrase must not leak via ps or shell
    history. Returns None when nothing is available and not required.
    """
    if passphrase_file:
        try:
            text = Path(passphrase_file).read_text(encoding="utf-8")
        except OSError as exc:
            raise BundleError(f"cannot read passphrase file: {exc}") from None
        passphrase = text.strip("\r\n")
        if not passphrase:
            raise BundleError(f"passphrase file is empty: {passphrase_file}")
        return passphrase
    env = os.environ.get("COMPANION_BUNDLE_PASSPHRASE")
    if env:
        return env
    if interactive and sys.stdin.isatty():
        return getpass.getpass(prompt) or None
    if required:
        raise BundleError(
            "a passphrase is required but none was available; supply "
            "--passphrase-file or set COMPANION_BUNDLE_PASSPHRASE"
        )
    return None


# ---------------------------------------------------------------- export


def export_bundle(
    companion_id,
    *,
    scope=SCOPE_BASE,
    out_dir=None,
    definitions_dir=None,
    data_home=None,
    passphrase=None,
):
    """Pack one companion into a bundle file; returns the bundle path.

    Full-scope bundles always carry personal history and are therefore
    always encrypted: a passphrase is mandatory. Base-scope bundles are
    encrypted only when a passphrase is supplied.
    """
    if scope not in VALID_SCOPES:
        raise BundleError(f"scope must be one of {VALID_SCOPES}")
    if scope == SCOPE_FULL and not passphrase:
        raise BundleError(
            "full-scope bundles contain personal history and must be "
            "encrypted; supply a passphrase (--passphrase-file or "
            "COMPANION_BUNDLE_PASSPHRASE)"
        )

    profile = load_companion(
        companion_id,
        definitions_dir=definitions_dir,
        data_home=data_home,
    )

    entries = []  # (arcname, source Path)
    notes = []

    for path in _walk_files(profile.definition_dir):
        rel = path.relative_to(profile.definition_dir).as_posix()
        entries.append((f"companion/{rel}", path))

    voice_ids = []
    if profile.voice_provider and profile.voice_name:
        vdir = voice_asset_dir(
            profile.voice_name,
            profile.voice_provider,
            data_home=data_home,
        )
        if not vdir.is_dir():
            raise BundleError(
                "referenced voice asset is missing; the exported "
                f"companion would be mute: {vdir}"
            )
        voice_ids.append(profile.voice_name)
        for path in _walk_files(vdir):
            rel = path.relative_to(vdir).as_posix()
            entries.append((f"voice/{profile.voice_name}/{rel}", path))
    else:
        notes.append("companion has no voice reference")

    with tempfile.TemporaryDirectory(prefix="cabundle-") as staging:
        staging_path = Path(staging)

        if scope == SCOPE_FULL:
            for label, db in (
                ("runtime.db", profile.runtime_db_path),
                ("memory.db", profile.memory_db_path),
            ):
                if Path(db).is_file():
                    staged = staging_path / label
                    _sqlite_backup_copy(db, staged)
                    entries.append((f"data/{label}", staged))
                else:
                    notes.append(f"no {label} (never used)")

            # Photo identity (punch #39 overlay) is per-companion
            # data: without it a migrated companion can chat and
            # speak but refuses its own photos until reconfigured.
            overlay = profile.data_dir / IMAGE_IDENTITY_OVERLAY_FILENAME
            if overlay.is_file():
                entries.append(("data/" + IMAGE_IDENTITY_OVERLAY_FILENAME, overlay))
            else:
                notes.append("no photo identity overlay")

            # The starter portrait is per-companion data at the data
            # dir root: without it a migrated companion arrives
            # faceless until the portrait is re-uploaded by hand
            # (issue #3).
            portrait = find_portrait(profile.data_dir)
            if portrait is not None:
                entries.append(("data/" + portrait.name, portrait))
            else:
                notes.append("no portrait")

            for label in ("speech", "images"):
                source = profile.data_dir / label
                if source.is_dir():
                    for path in _walk_files(source):
                        rel = path.relative_to(source).as_posix()
                        entries.append((f"data/{label}/{rel}", path))
                else:
                    notes.append(f"no {label} directory")

        files = []
        for arcname, source in entries:
            files.append(
                {
                    "path": arcname,
                    "bytes": Path(source).stat().st_size,
                    "sha256": _sha256(source),
                }
            )

        manifest = {
            "format_version": BUNDLE_FORMAT_VERSION,
            "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "tool_version": "0.1",
            "scope": scope,
            "companion": {
                "id": profile.id,
                "display_name": profile.display_name,
            },
            "voice_assets": voice_ids,
            "files": files,
            "notes": notes,
        }

        out_dir = Path(out_dir) if out_dir else Path.cwd()
        out_dir.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M", time.gmtime())
        bundle_path = out_dir / f"{profile.id}-{scope}-{stamp}{BUNDLE_SUFFIX}"

        with zipfile.ZipFile(bundle_path, "w", zipfile.ZIP_DEFLATED) as bundle:
            for arcname, source in entries:
                bundle.write(source, arcname)
            bundle.writestr(
                "manifest.json",
                json.dumps(manifest, indent=2, sort_keys=True),
            )

        if passphrase:
            bundle_path.write_bytes(
                _encrypt_zip(bundle_path.read_bytes(), passphrase)
            )
            manifest["encrypted"] = True
        else:
            manifest["encrypted"] = False

    return bundle_path, manifest


# ---------------------------------------------------------------- import


def _live_app_check(url):
    """Return a reason string if a chat app appears to be running."""
    try:
        with urllib.request.urlopen(url, timeout=2) as response:
            body = response.read(64 * 1024)
    except urllib.error.HTTPError as exc:
        # 401 etc: the app is up but we cannot read the active
        # companion; treat as live to stay safe.
        return f"chat app answered {exc.code} at {url}"
    except (urllib.error.URLError, OSError):
        return None

    try:
        active = json.loads(body).get("companion", {}).get("id")
    except (ValueError, AttributeError):
        return f"chat app answered at {url} (unreadable state)"
    if active:
        return f"chat app is serving companion {active!r} at {url}"
    return f"chat app answered at {url}"


def import_bundle(
    bundle_path,
    *,
    force=False,
    replace_data=False,
    allow_live=False,
    definitions_dir=None,
    data_home=None,
    live_check_url="http://127.0.0.1:8765/api/state",
    passphrase=None,
    passphrase_file=None,
):
    """Import one bundle; returns a report dict.

    Nothing is written until every verification and conflict check has
    passed, so an abort always leaves the previous state untouched.
    """
    definitions_dir = (
        Path(definitions_dir)
        if definitions_dir is not None
        else companion_definitions_dir()
    )
    data_home = Path(data_home) if data_home else companion_data_home()

    if not allow_live:
        live = _live_app_check(live_check_url)
        if live:
            raise BundleError(
                f"{live}; stop the app (app.services down) or pass "
                "--allow-live if you are certain it is unrelated"
            )

    encrypted = is_encrypted_bundle(bundle_path)
    if encrypted and passphrase is None:
        passphrase = resolve_passphrase(
            passphrase_file,
            prompt=f"Bundle passphrase for {Path(bundle_path).name}: ",
            required=True,
        )

    with tempfile.TemporaryDirectory(prefix="cabundle-in-") as workdir:
        work = Path(workdir)
        if encrypted:
            # Decrypt fully in memory (a stray file inside work would
            # trip the unlisted-file check) and hand the bytes to the
            # unchanged verify/extract pipeline below. A supplied
            # passphrase for a plain bundle is simply ignored.
            bundle_source = io.BytesIO(
                _decrypt_bundle(Path(bundle_path).read_bytes(), passphrase)
            )
        else:
            bundle_source = bundle_path
        with zipfile.ZipFile(bundle_source) as bundle:
            for member in bundle.infolist():
                if not _safe_member(member.filename):
                    raise BundleError(
                        f"unsafe path in bundle: {member.filename!r}"
                    )
            bundle.extractall(work)

        manifest_path = work / "manifest.json"
        if not manifest_path.is_file():
            raise BundleError("bundle has no manifest.json")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

        version = manifest.get("format_version")
        if not isinstance(version, int) or version > BUNDLE_FORMAT_VERSION:
            raise BundleError(
                f"bundle format_version {version!r} is newer than this "
                f"importer supports ({BUNDLE_FORMAT_VERSION})"
            )

        companion = manifest.get("companion") or {}
        companion_id = str(companion.get("id") or "")
        if not _COMPANION_ID_RE.fullmatch(companion_id):
            raise BundleError(f"bundle companion id is unusable: {companion_id!r}")

        listed = {}
        for entry in manifest.get("files", []):
            path = entry.get("path", "")
            if not _safe_member(path):
                raise BundleError(f"unsafe manifest path: {path!r}")
            listed[path] = entry

        payload = {
            path.relative_to(work).as_posix(): path
            for path in sorted(work.rglob("*"))
            if path.is_file() and path.name != "manifest.json"
        }
        unknown = sorted(set(payload) - set(listed))
        if unknown:
            raise BundleError(
                "bundle contains files missing from its manifest: "
                + ", ".join(unknown[:5])
            )
        for path, entry in listed.items():
            source = payload.get(path)
            if source is None:
                raise BundleError(f"bundle is missing manifest file: {path}")
            if _sha256(source) != entry.get("sha256"):
                raise BundleError(f"checksum mismatch for {path}")

        report = {
            "companion_id": companion_id,
            "scope": manifest.get("scope"),
            "imported": [],
            "skipped": [],
            "notes": list(manifest.get("notes", [])),
        }

        _import_voice(work, manifest, data_home, report)
        _import_definition(work, manifest, definitions_dir, companion_id, force, report)
        _import_data(work, manifest, data_home, companion_id, replace_data, report)

        return report


def _import_voice(work, manifest, data_home, report):
    for voice_id in manifest.get("voice_assets", []):
        source = work / "voice" / voice_id
        if not source.is_dir():
            continue
        provider = "qwen"  # op- ids are qwen-provisioned
        target_root = voice_asset_dir(voice_id, provider, data_home=data_home)
        existing = target_root.is_dir()
        if existing:
            for path in _walk_files(source):
                rel = path.relative_to(source)
                twin = target_root / rel
                if twin.is_file() and _sha256(twin) != _sha256(path):
                    raise BundleError(
                        f"voice {voice_id} already exists with different "
                        f"content at {twin}; refusing to overwrite a "
                        "content-addressed asset"
                    )
        target_root.mkdir(parents=True, exist_ok=True)
        changed = 0
        for path in _walk_files(source):
            rel = path.relative_to(source)
            twin = target_root / rel
            if twin.is_file() and _sha256(twin) == _sha256(path):
                continue
            shutil.copy2(path, twin)
            changed += 1
        if changed:
            report["imported"].append(f"voice {voice_id} ({changed} files)")
        else:
            report["skipped"].append(f"voice {voice_id} (already present)")


def _import_definition(work, manifest, definitions_dir, companion_id, force, report):
    source = work / "companion"
    if not source.is_dir():
        raise BundleError("bundle carries no companion/ definition")
    target = definitions_dir / companion_id
    diffs = []
    planned = []
    for path in _walk_files(source):
        rel = path.relative_to(source)
        twin = target / rel
        planned.append((path, twin, rel))
        if twin.is_file() and _sha256(twin) != _sha256(path):
            diffs.append(
                f"{rel.as_posix()} ({twin.stat().st_size} -> "
                f"{path.stat().st_size} bytes)"
            )
    if diffs and not force:
        raise BundleError(
            f"companion {companion_id!r} already exists and the "
            f"definition differs; re-run with --force to overwrite:\n  "
            + "\n  ".join(diffs)
        )
    target.mkdir(parents=True, exist_ok=True)
    written = 0
    for path, twin, rel in planned:
        if twin.is_file() and _sha256(twin) == _sha256(path):
            continue
        twin.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, twin)
        written += 1
    if written:
        verb = "overwritten" if diffs else "created"
        report["imported"].append(f"definition ({verb}, {written} files)")
    else:
        report["skipped"].append("definition (already identical)")


def _import_data(work, manifest, data_home, companion_id, replace_data, report):
    source = work / "data"
    if not source.is_dir():
        return  # base-scope bundle: data is untouched by construction

    # Same layout as app.paths.companion_data_dir, but always relative
    # to the data_home this import targets (tests and staging pass a
    # custom home; the env var may not point at it).
    target = data_home / "companions" / companion_id

    has_payload = any(path.is_file() for path in source.rglob("*"))
    if not has_payload:
        report["notes"].append("bundle data section was empty")
        return

    if target.is_dir() and any(target.iterdir()):
        if not replace_data:
            report["skipped"].append(
                "data (companion already has data; use --replace-data)"
            )
            return
        stamp = time.strftime("%Y%m%d-%H%M%S", time.gmtime())
        recovery = trash_home(data_home) / f"companion-data-{companion_id}-{stamp}"
        recovery.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(target), str(recovery))
        report["notes"].append(f"previous data moved to {recovery}")

    target.mkdir(parents=True, exist_ok=True)
    for path in _walk_files(source):
        rel = path.relative_to(source)
        twin = target / rel
        twin.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, twin)
    report["imported"].append("data (databases + media)")
