"""Chooser bundle import/export routes (milestone 16 increment 3).

Routes are mounted by create_bundle_routes(app, container) on the
chooser app. The chooser is only reachable when no companion is
selected, so imports run with allow_live semantics by construction.
"""

import shutil
import sqlite3

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.companion_chooser import CompanionChooserState

TEST_PASSPHRASE = "correct horse battery staple"
CABENC_MAGIC = b"CABENC1"


def _make_companion(definitions_dir, data_home, cid="testy", name="Testy"):
    definition = definitions_dir / cid
    (definition / "avatar").mkdir(parents=True)
    toml = f'id = "{cid}"\ndisplay_name = "{name}"\n'
    (definition / "companion.toml").write_text(toml, encoding="utf-8")
    (definition / "prompt.md").write_text("You are Testy.", encoding="utf-8")
    (definition / "avatar" / "default.png").write_bytes(b"png-bytes")

    data = data_home / "companions" / cid
    (data / "speech").mkdir(parents=True)
    with sqlite3.connect(data / "runtime.db") as db:
        db.execute("CREATE TABLE messages (id INTEGER PRIMARY KEY, text TEXT)")
        db.execute("INSERT INTO messages (text) VALUES ('hello')")
        db.commit()
    return definition, data


class _Container:
    """Minimal container stand-in: only chooser_state is exercised."""

    def __init__(self, state):
        self.chooser_state = state


@pytest.fixture()
def env(tmp_path, monkeypatch):
    defs = tmp_path / "defs"
    data_home = tmp_path / "data"
    defs.mkdir()
    data_home.mkdir()
    monkeypatch.setenv("COMPANION_DEFINITIONS_DIR", str(defs))
    monkeypatch.setenv("COMPANION_DATA_HOME", str(data_home))
    _make_companion(defs, data_home)

    from app.companion import load_companion

    state = CompanionChooserState([load_companion("testy")])
    app = FastAPI()
    from app.webapp.bundles import create_bundle_routes

    create_bundle_routes(app, _Container(state))
    client = TestClient(app)
    return client, state, defs, data_home


def _export_bytes(client, cid="testy", scope="base", passphrase=None):
    payload = {"companion_id": cid, "scope": scope}
    if passphrase:
        payload["passphrase"] = passphrase
    response = client.post("/api/bundles/export", json=payload)
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith(
        "application/octet-stream"
    )
    assert "attachment;" in response.headers["content-disposition"]
    assert response.headers["content-disposition"].endswith(".cabundle\"") or \
        ".cabundle" in response.headers["content-disposition"]
    return response.content


def _upload(client, content):
    return client.post(
        "/api/bundles/upload",
        content=content,
        headers={"Content-Type": "application/octet-stream"},
    )


def test_export_returns_plain_zip_for_base_scope(env):
    content = _export_bytes(env[0])
    assert content[:2] == b"PK"
    assert not content.startswith(CABENC_MAGIC)


def test_export_full_requires_passphrase(env):
    response = env[0].post(
        "/api/bundles/export",
        json={"companion_id": "testy", "scope": "full"},
    )
    assert response.status_code == 400
    assert "passphrase" in response.json()["error"]


def test_export_unknown_companion_is_404(env):
    response = env[0].post(
        "/api/bundles/export",
        json={"companion_id": "ghost", "scope": "base"},
    )
    assert response.status_code == 404


def test_export_rejects_bad_scope(env):
    response = env[0].post(
        "/api/bundles/export",
        json={"companion_id": "testy", "scope": "wat"},
    )
    assert response.status_code == 400


def test_export_full_encrypted_import_roundtrip(env):
    client, state, defs, data_home = env
    content = _export_bytes(
        client, scope="full", passphrase=TEST_PASSPHRASE
    )
    assert content.startswith(CABENC_MAGIC)

    # Wipe the original so the import is a fresh creation.
    shutil.rmtree(defs / "testy")
    shutil.rmtree(data_home / "companions" / "testy")

    upload = _upload(client, content)
    assert upload.status_code == 200, upload.text
    meta = upload.json()
    assert meta["encrypted"] is True
    assert meta["size"] == len(content)

    wrong = client.post(
        "/api/bundles/import",
        json={"upload_id": meta["upload_id"], "passphrase": "nope"},
    )
    assert wrong.status_code == 400

    # Failed import must NOT consume the upload id (retry without re-upload).
    ok = client.post(
        "/api/bundles/import",
        json={"upload_id": meta["upload_id"], "passphrase": TEST_PASSPHRASE},
    )
    assert ok.status_code == 200, ok.text
    report = ok.json()
    assert report["companion_id"] == "testy"
    assert any("definition" in item for item in report["imported"])

    ids = [row["id"] for row in state.serialized_companions()]
    assert "testy" in ids


def test_upload_rejects_non_bundle(env):
    response = _upload(env[0], b"not a bundle at all")
    assert response.status_code == 400


def test_upload_rejects_empty_body(env):
    response = _upload(env[0], b"")
    assert response.status_code == 400


def test_identical_reimport_is_skipped_not_conflict(env):
    client, state, defs, data_home = env
    meta = _upload(client, _export_bytes(client)).json()
    response = client.post(
        "/api/bundles/import", json={"upload_id": meta["upload_id"]}
    )
    assert response.status_code == 200, response.text
    report = response.json()
    assert any("definition" in item for item in report["skipped"])


def test_differing_definition_conflicts_without_force(env):
    client, state, defs, data_home = env
    content = _export_bytes(client)
    # Diverge the local definition so the import genuinely conflicts.
    (defs / "testy" / "prompt.md").write_text(
        "Diverged persona.", encoding="utf-8"
    )
    meta = _upload(client, content).json()

    conflict = client.post(
        "/api/bundles/import", json={"upload_id": meta["upload_id"]}
    )
    assert conflict.status_code == 409

    forced = client.post(
        "/api/bundles/import",
        json={"upload_id": meta["upload_id"], "force": True},
    )
    assert forced.status_code == 200, forced.text
    assert forced.json()["companion_id"] == "testy"


def test_import_rejects_unknown_upload(env):
    response = env[0].post(
        "/api/bundles/import", json={"upload_id": "nonexistent"}
    )
    assert response.status_code == 400


def test_import_requires_upload_id(env):
    response = env[0].post("/api/bundles/import", json={})
    assert response.status_code == 400
