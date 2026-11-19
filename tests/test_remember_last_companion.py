"""Remember-last-companion startup preference (chooser checkbox).

Covers the settings fields, the chooser endpoints that read/write the
preference, and the rule that a successful selection records the
companion id for future startups.
"""

import pytest
from fastapi.testclient import TestClient

from app.application_settings import (
    ApplicationSettings,
    ApplicationSettingsStore,
)
from app.webapp.chooser import build_chooser_container, create_chooser_app
from tests import contract_support as cs


@pytest.fixture
def chooser_client(tmp_path):
    container = cs.build_chooser_container_for_contract(tmp_path)
    container.application_settings = ApplicationSettingsStore(
        path=tmp_path / "settings.json"
    )
    return TestClient(create_chooser_app(container))


def test_settings_accept_new_fields():
    state = ApplicationSettings(
        remember_last_companion=True,
        last_companion_id="ava",
    )
    assert state.remember_last_companion is True
    assert state.last_companion_id == "ava"


def test_store_roundtrips_new_fields(tmp_path):
    store = ApplicationSettingsStore(path=tmp_path / "settings.json")
    store.update(remember_last_companion=True, last_companion_id="ember")
    reopened = ApplicationSettingsStore(path=tmp_path / "settings.json")
    assert reopened.state().remember_last_companion is True
    assert reopened.state().last_companion_id == "ember"


def test_store_rejects_non_boolean_remember(tmp_path):
    store = ApplicationSettingsStore(path=tmp_path / "settings.json")
    with pytest.raises(TypeError):
        store.update(remember_last_companion="yes")


def test_startup_preference_defaults(chooser_client):
    payload = chooser_client.get("/api/startup-preference").json()
    assert payload["remember_last_companion"] is False
    assert payload["last_companion_id"] is None


def test_startup_preference_toggle(chooser_client):
    response = chooser_client.post(
        "/api/startup-preference",
        json={"remember_last_companion": True},
    )
    assert response.status_code == 200
    assert response.json()["remember_last_companion"] is True
    again = chooser_client.get("/api/startup-preference").json()
    assert again["remember_last_companion"] is True


def test_startup_preference_rejects_non_boolean(chooser_client):
    response = chooser_client.post(
        "/api/startup-preference",
        json={"remember_last_companion": "true"},
    )
    assert response.status_code == 400


def test_select_records_last_companion(chooser_client):
    chooser_client.post("/api/select", json={"companion_id": "ember"})
    payload = chooser_client.get("/api/startup-preference").json()
    assert payload["last_companion_id"] == "ember"


def test_chooser_page_serves_checkbox():
    container = build_chooser_container(
        companions=[],
        model_info=None,
    )
    client = TestClient(create_chooser_app(container))
    html = client.get("/").text
    assert "remember-last-companion" in html
    assert "Remember last companion selected" in html
