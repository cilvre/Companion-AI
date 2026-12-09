"""Definitions-directory resolution order (milestone 13, ava git exit)."""

from app.paths import (
    companion_data_home,
    companion_definitions_dir,
    companion_site_definitions_dir,
)


def test_env_override_wins(monkeypatch, tmp_path):
    monkeypatch.setenv("COMPANION_DEFINITIONS_DIR", str(tmp_path / "custom"))
    (tmp_path / "data").mkdir()
    monkeypatch.setenv("COMPANION_DATA_HOME", str(tmp_path / "data"))
    assert companion_definitions_dir() == (tmp_path / "custom").resolve()


def test_site_definitions_dir_preferred_when_present(monkeypatch, tmp_path):
    monkeypatch.delenv("COMPANION_DEFINITIONS_DIR", raising=False)
    monkeypatch.setenv("COMPANION_DATA_HOME", str(tmp_path / "data"))
    site = tmp_path / "data" / "definitions"
    site.mkdir(parents=True)
    assert companion_definitions_dir() == site.resolve()
    assert companion_site_definitions_dir() == site


def test_repo_companions_is_legacy_fallback(monkeypatch, tmp_path):
    monkeypatch.delenv("COMPANION_DEFINITIONS_DIR", raising=False)
    monkeypatch.setenv("COMPANION_DATA_HOME", str(tmp_path / "data"))
    # No <data_home>/definitions dir -> fall back to the repo checkout.
    result = companion_definitions_dir()
    assert result.name == "companions"
    assert result.parent.name != "data"


def test_data_home_respects_env(monkeypatch, tmp_path):
    monkeypatch.setenv("COMPANION_DATA_HOME", str(tmp_path / "dh"))
    assert companion_data_home() == (tmp_path / "dh").resolve()
