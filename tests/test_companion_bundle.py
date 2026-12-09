"""Companion export/import bundles (milestone 13 follow-on feature)."""

import json
import shutil
import sqlite3
import zipfile
from pathlib import Path

import pytest

from app.companion_bundle import (
    BUNDLE_FORMAT_VERSION,
    BundleError,
    SCOPE_BASE,
    SCOPE_FULL,
    export_bundle,
    import_bundle,
    voice_asset_dir,
)

VOICE_ID = "op-" + "a" * 40


def _make_companion(definitions_dir, data_home, cid="testy", name="Testy",
                    with_voice=True):
    definition = definitions_dir / cid
    (definition / "avatar").mkdir(parents=True)
    toml = f'id = "{cid}"\ndisplay_name = "{name}"\n'
    if with_voice:
        toml += f'\n[voice]\nprovider = "qwen"\nname = "{VOICE_ID}"\n'
    (definition / "companion.toml").write_text(toml, encoding="utf-8")
    (definition / "prompt.md").write_text("You are Testy.", encoding="utf-8")
    (definition / "avatar" / "default.png").write_bytes(b"png-bytes")
    (definition / "prompt.md.bak-old").write_text("stale", encoding="utf-8")

    if with_voice:
        vdir = voice_asset_dir(VOICE_ID, "qwen", data_home=data_home)
        vdir.mkdir(parents=True)
        (vdir / "metadata.json").write_text(
            json.dumps({"voice_id": VOICE_ID}), encoding="utf-8"
        )
        (vdir / "xvec.npy").write_bytes(b"npy-bytes")

    data = data_home / "companions" / cid
    (data / "speech").mkdir(parents=True)
    with sqlite3.connect(data / "runtime.db") as db:
        db.execute("CREATE TABLE messages (id INTEGER PRIMARY KEY, text TEXT)")
        db.execute("INSERT INTO messages (text) VALUES ('hello')")
        db.commit()
    (data / "speech" / "clip.wav").write_bytes(b"wav-bytes")
    (data / "runtime.db.bak-old").write_text("stale", encoding="utf-8")
    return definition, data


def _export(definitions_dir, data_home, out_dir, scope=SCOPE_BASE):
    path, manifest = export_bundle(
        "testy",
        scope=scope,
        out_dir=out_dir,
        definitions_dir=definitions_dir,
        data_home=data_home,
    )
    return path, manifest


def _import(bundle, definitions_dir, data_home, **kwargs):
    return import_bundle(
        bundle,
        definitions_dir=definitions_dir,
        data_home=data_home,
        allow_live=True,
        **kwargs,
    )


# ------------------------------------------------------------------ export


def test_export_base_carries_identity_and_voice(tmp_path):
    defs, data_home = tmp_path / "defs", tmp_path / "data"
    _make_companion(defs, data_home)
    bundle, manifest = _export(defs, data_home, tmp_path / "out")

    paths = {entry["path"] for entry in manifest["files"]}
    assert "companion/companion.toml" in paths
    assert "companion/avatar/default.png" in paths
    assert f"voice/{VOICE_ID}/xvec.npy" in paths
    assert "data/runtime.db" not in paths
    # scratch backups never travel
    assert not any(".bak" in path for path in paths)
    assert manifest["scope"] == SCOPE_BASE
    assert manifest["voice_assets"] == [VOICE_ID]


def test_export_full_adds_databases_and_media(tmp_path):
    defs, data_home = tmp_path / "defs", tmp_path / "data"
    _make_companion(defs, data_home)
    bundle, manifest = _export(defs, data_home, tmp_path / "out", SCOPE_FULL)

    paths = {entry["path"] for entry in manifest["files"]}
    assert "data/runtime.db" in paths
    assert "data/speech/clip.wav" in paths
    # memory.db was never created -> noted, not fatal
    assert any("memory.db" in note for note in manifest["notes"])
    assert not any(".bak" in path for path in paths)


def test_export_missing_voice_is_fatal(tmp_path):
    defs, data_home = tmp_path / "defs", tmp_path / "data"
    _make_companion(defs, data_home)
    shutil.rmtree(voice_asset_dir(VOICE_ID, "qwen", data_home=data_home))

    with pytest.raises(BundleError, match="mute"):
        _export(defs, data_home, tmp_path / "out")


def test_export_voiceless_companion_notes_it(tmp_path):
    defs, data_home = tmp_path / "defs", tmp_path / "data"
    _make_companion(defs, data_home, with_voice=False)
    bundle, manifest = _export(defs, data_home, tmp_path / "out")
    assert manifest["voice_assets"] == []
    assert any("no voice" in note for note in manifest["notes"])


def test_exported_db_is_a_valid_sqlite_copy(tmp_path):
    defs, data_home = tmp_path / "defs", tmp_path / "data"
    _make_companion(defs, data_home)
    bundle, _ = _export(defs, data_home, tmp_path / "out", SCOPE_FULL)

    with zipfile.ZipFile(bundle) as zf:
        with zf.open("data/runtime.db") as handle:
            staged = tmp_path / "copy.db"
            staged.write_bytes(handle.read())
    with sqlite3.connect(staged) as db:
        rows = db.execute("SELECT text FROM messages").fetchall()
    assert rows == [("hello",)]


# ------------------------------------------------------------------ import


def test_import_fresh_companion(tmp_path):
    src_defs, src_data = tmp_path / "src-defs", tmp_path / "src-data"
    _make_companion(src_defs, src_data)
    bundle, _ = _export(src_defs, src_data, tmp_path / "out", SCOPE_FULL)

    dst_defs, dst_data = tmp_path / "dst-defs", tmp_path / "dst-data"
    report = _import(bundle, dst_defs, dst_data)

    assert (dst_defs / "testy" / "companion.toml").is_file()
    assert (dst_data / "speech" / "qwen" / "voices" / VOICE_ID / "xvec.npy").is_file()
    assert (dst_data / "companions" / "testy" / "runtime.db").is_file()
    assert any("definition" in item for item in report["imported"])
    assert any("data" in item for item in report["imported"])


def test_import_is_idempotent(tmp_path):
    defs, data_home = tmp_path / "defs", tmp_path / "data"
    _make_companion(defs, data_home)
    bundle, _ = _export(defs, data_home, tmp_path / "out", SCOPE_FULL)

    # Exported from the same tree it imports into: everything already
    # matches, so the first pass already skips everything and lands
    # nothing new.
    first = _import(bundle, defs, data_home)
    second = _import(bundle, defs, data_home)
    assert first["imported"] == []
    assert second["imported"] == []
    assert any("data" in item for item in first["skipped"])
    assert any("definition" in item for item in second["skipped"])
    assert any("voice" in item for item in second["skipped"])


def test_import_definition_conflict_aborts_then_force(tmp_path):
    src_defs, src_data = tmp_path / "src-defs", tmp_path / "src-data"
    _make_companion(src_defs, src_data)
    bundle, _ = _export(src_defs, src_data, tmp_path / "out")

    dst_defs, dst_data = tmp_path / "dst-defs", tmp_path / "dst-data"
    _make_companion(dst_defs, dst_data, name="Different")
    (dst_defs / "testy" / "prompt.md").write_text("OLD PROMPT")

    with pytest.raises(BundleError, match="--force"):
        _import(bundle, dst_defs, dst_data)
    # untouched by the aborted import
    assert (dst_defs / "testy" / "prompt.md").read_text() == "OLD PROMPT"

    report = _import(bundle, dst_defs, dst_data, force=True)
    assert (dst_defs / "testy" / "prompt.md").read_text() == "You are Testy."
    assert any("overwritten" in item for item in report["imported"])


def test_import_data_skipped_without_replace_data(tmp_path):
    src_defs, src_data = tmp_path / "src-defs", tmp_path / "src-data"
    _make_companion(src_defs, src_data)
    bundle, _ = _export(src_defs, src_data, tmp_path / "out", SCOPE_FULL)

    dst_defs, dst_data = tmp_path / "dst-defs", tmp_path / "dst-data"
    _make_companion(dst_defs, dst_data)
    mine = dst_data / "companions" / "testy" / "speech" / "mine.wav"
    mine.write_bytes(b"mine")

    report = _import(bundle, dst_defs, dst_data)
    assert any("--replace-data" in item for item in report["skipped"])
    assert mine.is_file()  # untouched


def test_import_replace_data_moves_old_to_trash(tmp_path):
    src_defs, src_data = tmp_path / "src-defs", tmp_path / "src-data"
    _make_companion(src_defs, src_data)
    bundle, _ = _export(src_defs, src_data, tmp_path / "out", SCOPE_FULL)

    dst_defs, dst_data = tmp_path / "dst-defs", tmp_path / "dst-data"
    _make_companion(dst_defs, dst_data)
    mine = dst_data / "companions" / "testy" / "speech" / "mine.wav"
    mine.write_bytes(b"mine")

    report = _import(bundle, dst_defs, dst_data, replace_data=True)
    assert not mine.exists()
    assert any("trash" in note for note in report["notes"])
    trashed = list((dst_data / "trash").rglob("mine.wav"))
    assert trashed, "old data must remain recoverable"
    assert (dst_data / "companions" / "testy" / "speech" / "clip.wav").is_file()


def test_base_bundle_never_touches_existing_data(tmp_path):
    src_defs, src_data = tmp_path / "src-defs", tmp_path / "src-data"
    _make_companion(src_defs, src_data)
    bundle, _ = _export(src_defs, src_data, tmp_path / "out", SCOPE_BASE)

    dst_defs, dst_data = tmp_path / "dst-defs", tmp_path / "dst-data"
    _make_companion(dst_defs, dst_data)
    mine = dst_data / "companions" / "testy" / "speech" / "mine.wav"
    mine.write_bytes(b"mine")

    _import(bundle, dst_defs, dst_data)
    assert mine.is_file()


def test_import_voice_conflict_content_mismatch_aborts(tmp_path):
    src_defs, src_data = tmp_path / "src-defs", tmp_path / "src-data"
    _make_companion(src_defs, src_data)
    bundle, _ = _export(src_defs, src_data, tmp_path / "out")

    dst_defs, dst_data = tmp_path / "dst-defs", tmp_path / "dst-data"
    vdir = voice_asset_dir(VOICE_ID, "qwen", data_home=dst_data)
    vdir.mkdir(parents=True)
    (vdir / "xvec.npy").write_bytes(b"DIFFERENT")

    with pytest.raises(BundleError, match="content-addressed"):
        _import(bundle, dst_defs, dst_data)


# ------------------------------------------------------------- tamper safety


def test_import_rejects_checksum_mismatch(tmp_path):
    defs, data_home = tmp_path / "defs", tmp_path / "data"
    _make_companion(defs, data_home)
    bundle, _ = _export(defs, data_home, tmp_path / "out")

    tampered = tmp_path / "tampered.cabundle"
    with zipfile.ZipFile(bundle) as src, zipfile.ZipFile(tampered, "w") as dst:
        for item in src.infolist():
            data = src.read(item.filename)
            if item.filename == "companion/prompt.md":
                data = b"INJECTED PROMPT"
            dst.writestr(item, data)

    dst_defs, dst_data = tmp_path / "dst-defs", tmp_path / "dst-data"
    with pytest.raises(BundleError, match="checksum mismatch"):
        _import(tampered, dst_defs, dst_data)
    assert not dst_defs.exists()


def test_import_rejects_path_traversal(tmp_path):
    defs, data_home = tmp_path / "defs", tmp_path / "data"
    _make_companion(defs, data_home)
    bundle, manifest = _export(defs, data_home, tmp_path / "out")

    evil = tmp_path / "evil.cabundle"
    manifest["files"].append(
        {"path": "../escaped.txt", "bytes": 1, "sha256": "x"}
    )
    with zipfile.ZipFile(evil, "w") as dst:
        dst.writestr("manifest.json", json.dumps(manifest))
        dst.writestr("../escaped.txt", b"x")

    with pytest.raises(BundleError, match="unsafe"):
        _import(evil, tmp_path / "dst-defs", tmp_path / "dst-data")


def test_import_rejects_newer_format_version(tmp_path):
    defs, data_home = tmp_path / "defs", tmp_path / "data"
    _make_companion(defs, data_home)
    bundle, manifest = _export(defs, data_home, tmp_path / "out")

    future = tmp_path / "future.cabundle"
    manifest["format_version"] = BUNDLE_FORMAT_VERSION + 1
    with zipfile.ZipFile(bundle) as src, zipfile.ZipFile(future, "w") as dst:
        for item in src.infolist():
            data = src.read(item.filename)
            if item.filename == "manifest.json":
                data = json.dumps(manifest).encode()
            dst.writestr(item, data)

    with pytest.raises(BundleError, match="newer than"):
        _import(future, tmp_path / "dst-defs", tmp_path / "dst-data")


def test_import_rejects_unlisted_file(tmp_path):
    defs, data_home = tmp_path / "defs", tmp_path / "data"
    _make_companion(defs, data_home)
    bundle, _ = _export(defs, data_home, tmp_path / "out")

    smuggled = tmp_path / "smuggled.cabundle"
    with zipfile.ZipFile(bundle) as src, zipfile.ZipFile(smuggled, "w") as dst:
        for item in src.infolist():
            dst.writestr(item, src.read(item.filename))
        dst.writestr("companion/smuggled.txt", b"surprise")

    with pytest.raises(BundleError, match="missing from its manifest"):
        _import(smuggled, tmp_path / "dst-defs", tmp_path / "dst-data")


def test_import_default_paths_branch(tmp_path, monkeypatch):
    # Regression: the default definitions_dir/data_home branch was
    # shipped broken (undefined name) because every other test passes
    # both explicitly. Exercise the defaults end to end.
    defs, data_home = tmp_path / "defs", tmp_path / "data"
    _make_companion(defs, data_home)
    bundle, _ = _export(defs, data_home, tmp_path / "out", scope=SCOPE_FULL)

    dst_data = tmp_path / "dst-data"
    (dst_data / "definitions").mkdir(parents=True)
    monkeypatch.setenv("COMPANION_DATA_HOME", str(dst_data))
    monkeypatch.delenv("COMPANION_DEFINITIONS_DIR", raising=False)

    report = import_bundle(bundle, allow_live=True)

    assert report["companion_id"] == "testy"
    assert (dst_data / "definitions" / "testy" / "companion.toml").is_file()
    assert (dst_data / "speech" / "qwen" / "voices" / VOICE_ID).is_dir()
    assert (dst_data / "companions" / "testy" / "runtime.db").is_file()


def test_full_bundle_carries_photo_identity_overlay(tmp_path):
    # Rehearsal gap 2026-12-09: image_identity.toml lived in the data
    # dir but was not part of the bundle data set, so a migrated
    # companion refused its own photos until manual reconfiguration.
    defs, data_home = tmp_path / "defs", tmp_path / "data"
    _make_companion(defs, data_home)
    overlay = data_home / "companions" / "testy" / "image_identity.toml"
    overlay.write_text(
        'lora = "vlnry_v5b_ship.safetensors"\n'
        'trigger = "vlnry"\nstrength = 0.9\n',
        encoding="utf-8",
    )
    bundle, manifest = _export(defs, data_home, tmp_path / "out", scope=SCOPE_FULL)

    paths = {entry["path"] for entry in manifest["files"]}
    assert "data/image_identity.toml" in paths

    report = _import(bundle, tmp_path / "dst-defs", tmp_path / "dst-data")
    landed = tmp_path / "dst-data" / "companions" / "testy" / "image_identity.toml"
    assert landed.is_file()
    assert "vlnry" in landed.read_text(encoding="utf-8")
    assert report["companion_id"] == "testy"


def test_base_bundle_omits_overlay_and_full_without_overlay_notes(tmp_path):
    defs, data_home = tmp_path / "defs", tmp_path / "data"
    _make_companion(defs, data_home)

    base_bundle, base_manifest = _export(defs, data_home, tmp_path / "out", scope=SCOPE_BASE)
    assert not any(
        entry["path"] == "data/image_identity.toml"
        for entry in base_manifest["files"]
    )

    full, full_manifest = _export(defs, data_home, tmp_path / "out2", scope=SCOPE_FULL)
    assert "no photo identity overlay" in full_manifest["notes"]
