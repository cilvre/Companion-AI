"""Companion trash: delete / list / restore / purge (milestone 12)."""

from pathlib import Path

import pytest

from app.companion_deletion import (
    CompanionDeletionError,
    CompanionTrash,
    trash_home,
)


def _make_companion(definitions_dir, data_home, cid, name):
    definition = definitions_dir / cid
    definition.mkdir(parents=True)
    (definition / "companion.toml").write_text(
        f'id = "{cid}"\ndisplay_name = "{name}"\n',
        encoding="utf-8",
    )
    (definition / "prompt.md").write_text("hi", encoding="utf-8")

    data = data_home / "companions" / cid
    data.mkdir(parents=True)
    (data / "runtime.db").write_text("db", encoding="utf-8")
    return definition, data


def test_delete_moves_both_dirs_and_writes_meta(tmp_path):
    definitions = tmp_path / "defs"
    data_home = tmp_path / "data"
    definition, data = _make_companion(
        definitions, data_home, "kaori", "Kaori"
    )

    trash = CompanionTrash(
        definitions_dir=definitions, data_home=data_home
    )
    meta = trash.delete("kaori")

    assert not definition.exists()
    assert not data.exists()

    entry = trash_home(data_home) / "kaori"
    assert (entry / "definition" / "companion.toml").is_file()
    assert (entry / "data" / "runtime.db").is_file()

    assert meta["id"] == "kaori"
    assert meta["display_name"] == "Kaori"
    assert meta["has_definition"] is True
    assert meta["has_data"] is True


def test_list_reports_age_and_window(tmp_path):
    definitions = tmp_path / "defs"
    data_home = tmp_path / "data"
    _make_companion(definitions, data_home, "kaori", "Kaori")

    trash = CompanionTrash(
        definitions_dir=definitions, data_home=data_home
    )
    trash.delete("kaori")

    rows = trash.list()
    assert len(rows) == 1
    assert rows[0]["id"] == "kaori"
    assert rows[0]["age_days"] == 0
    assert rows[0]["past_recovery_window"] is False


def test_restore_moves_dirs_back(tmp_path):
    definitions = tmp_path / "defs"
    data_home = tmp_path / "data"
    _make_companion(definitions, data_home, "kaori", "Kaori")

    trash = CompanionTrash(
        definitions_dir=definitions, data_home=data_home
    )
    trash.delete("kaori")
    meta = trash.restore("kaori")

    assert (definitions / "kaori" / "companion.toml").is_file()
    assert (data_home / "companions" / "kaori" / "runtime.db").is_file()
    assert not (trash_home(data_home) / "kaori").exists()
    assert meta["id"] == "kaori"
    assert trash.list() == []


def test_restore_refuses_over_existing(tmp_path):
    definitions = tmp_path / "defs"
    data_home = tmp_path / "data"
    _make_companion(definitions, data_home, "kaori", "Kaori")

    trash = CompanionTrash(
        definitions_dir=definitions, data_home=data_home
    )
    trash.delete("kaori")
    # Recreate a live companion with the same id.
    _make_companion(definitions, data_home, "kaori", "Kaori 2")

    with pytest.raises(CompanionDeletionError):
        trash.restore("kaori")


def _backdate_trash_entry(data_home, companion_id, days):
    """Rewrite deleted_at so the entry looks N days old."""
    import json
    from datetime import datetime, timedelta, timezone

    meta_path = trash_home(data_home) / companion_id / "meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    meta["deleted_at"] = (
        datetime.now(timezone.utc) - timedelta(days=days)
    ).isoformat()
    meta_path.write_text(json.dumps(meta), encoding="utf-8")


def test_purge_blocked_inside_recovery_window(tmp_path):
    definitions = tmp_path / "defs"
    data_home = tmp_path / "data"
    _make_companion(definitions, data_home, "kaori", "Kaori")

    trash = CompanionTrash(
        definitions_dir=definitions, data_home=data_home
    )
    trash.delete("kaori")

    with pytest.raises(CompanionDeletionError) as excinfo:
        trash.purge("kaori")
    assert "30" in str(excinfo.value) or "day" in str(excinfo.value)

    # Still trashed and still restorable.
    assert (trash_home(data_home) / "kaori").is_dir()
    rows = trash.list()
    assert rows[0]["purge_available"] is False
    assert rows[0]["purge_available_in_days"] == 30


def test_purge_allowed_after_recovery_window(tmp_path):
    definitions = tmp_path / "defs"
    data_home = tmp_path / "data"
    _make_companion(definitions, data_home, "kaori", "Kaori")

    trash = CompanionTrash(
        definitions_dir=definitions, data_home=data_home
    )
    trash.delete("kaori")
    _backdate_trash_entry(data_home, "kaori", 31)

    rows = trash.list()
    assert rows[0]["purge_available"] is True

    trash.purge("kaori")

    assert not (trash_home(data_home) / "kaori").exists()
    assert trash.list() == []


def test_delete_unknown_raises(tmp_path):
    trash = CompanionTrash(
        definitions_dir=tmp_path / "defs",
        data_home=tmp_path / "data",
    )
    with pytest.raises(CompanionDeletionError):
        trash.delete("nobody")


def test_delete_twice_requires_purge_first(tmp_path):
    definitions = tmp_path / "defs"
    data_home = tmp_path / "data"
    _make_companion(definitions, data_home, "kaori", "Kaori")

    trash = CompanionTrash(
        definitions_dir=definitions, data_home=data_home
    )
    trash.delete("kaori")
    # A fresh live companion with the same id cannot be re-deleted
    # while the trash entry still exists.
    _make_companion(definitions, data_home, "kaori", "Kaori")
    with pytest.raises(CompanionDeletionError):
        trash.delete("kaori")


def test_id_path_traversal_rejected(tmp_path):
    trash = CompanionTrash(
        definitions_dir=tmp_path / "defs",
        data_home=tmp_path / "data",
    )
    for bad in ("../escape", "", "  ", ".."):
        with pytest.raises(CompanionDeletionError):
            trash.delete(bad)


# ---- chooser state + endpoint wiring ----

def _state_with_companion(tmp_path):
    """A real CompanionChooserState with one properly-laid-out
    companion and a trash pointed at the same dirs."""

    import app.companion_chooser as chooser

    definitions = tmp_path / "defs"
    data_home = tmp_path / "datahome"
    _make_companion(definitions, data_home, "kaori", "Kaori")

    profile = chooser.load_companion(
        "kaori",
        definitions_dir=definitions,
        data_home=data_home,
    )

    trash = CompanionTrash(
        definitions_dir=definitions, data_home=data_home
    )

    state = chooser.CompanionChooserState(
        [profile],
        companion_trash=trash,
    )
    return state, profile, definitions, data_home


def test_state_delete_removes_from_list(tmp_path):
    state, profile, definitions, data_home = (
        _state_with_companion(tmp_path)
    )

    result = state.delete_companion("kaori")

    assert result["was_selected"] is False
    assert state.companion("kaori") is None
    assert "kaori" not in state._profiles
    assert all(item.id != "kaori" for item in state._ordered)
    assert state.list_trash()[0]["id"] == "kaori"


def test_state_delete_active_clears_selection(tmp_path):
    state, profile, definitions, data_home = (
        _state_with_companion(tmp_path)
    )

    # Mark the companion selected directly: select() gates on model
    # readiness, which this deletion test does not need to exercise.
    with state._lock:
        state._selected = profile
        state._selected_event.set()
    assert state.selected_companion() is not None

    result = state.delete_companion("kaori")

    assert result["was_selected"] is True
    assert state.selected_companion() is None


def test_state_delete_unknown_raises(tmp_path):
    state, *_ = _state_with_companion(tmp_path)
    with pytest.raises(KeyError):
        state.delete_companion("nobody")


def test_state_restore_readds_to_list(tmp_path):
    state, profile, definitions, data_home = (
        _state_with_companion(tmp_path)
    )

    state.delete_companion("kaori")
    assert state.companion("kaori") is None

    # Restore must reload from the same dirs the trash used.
    # restore_companion lives in the registry mixin split out of
    # companion_chooser (increment 3b); patch the name where it is called.
    from app import chooser_state_registry

    original_load = chooser_state_registry.load_companion

    def load_from_fixture(cid, **kwargs):
        return original_load(
            cid,
            definitions_dir=definitions,
            data_home=data_home,
        )

    state_module_load = chooser_state_registry.load_companion
    chooser_state_registry.load_companion = load_from_fixture
    try:
        meta = state.restore_companion("kaori")
    finally:
        chooser_state_registry.load_companion = state_module_load

    assert meta["id"] == "kaori"
    assert state.companion("kaori") is not None
    assert state.list_trash() == []


def test_chooser_ui_wires_delete_and_trash():
    """Source guard: the chooser must offer a per-card delete and a
    trash panel wired to the delete/restore/purge endpoints."""
    from pathlib import Path as _Path

    web = _Path(__file__).parent.parent / "web"
    js = (web / "chooser.js").read_text(encoding="utf-8")
    html = (web / "chooser.html").read_text(encoding="utf-8")

    assert "/api/companion/delete" in js
    assert "/api/companion/restore" in js
    assert "/api/companion/purge" in js
    assert "/api/trash" in js
    assert "chooser-card-delete" in js
    assert 'id="chooser-trash"' in html
    assert 'id="chooser-trash-list"' in html
    # Delete buttons stay hidden until Manage mode is engaged.
    assert "chooser-manage" in js
    assert "setManageMode" in js
    assert 'remove.hidden = !manageMode' in js
    assert 'id="chooser-manage"' in html
