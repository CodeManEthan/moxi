"""The store: where it lives, the write sequence, reads that never write, schema versions,
and the row writes' rules."""

from __future__ import annotations

import os
import sqlite3
import stat
import sys

import moxi.store
import pytest

from moxi_projects import api, store
from moxi_projects.errors import Refused, UpgradeRefused, Usage


def rooted(path: str) -> str:
    """`path`, written from the root, as an absolute path on this system: on Windows
    the current drive first and its own separators, elsewhere `path` itself."""
    return os.path.splitdrive(os.getcwd())[0] + path.replace("/", os.sep)


def _bytes(path) -> bytes:
    return path.read_bytes()


def _user_version(path) -> int:
    conn = sqlite3.connect(path)
    try:
        return conn.execute("PRAGMA user_version").fetchone()[0]
    finally:
        conn.close()


def _set_user_version(path, version: int) -> None:
    conn = sqlite3.connect(path)
    try:
        conn.execute(f"PRAGMA user_version = {version}")
        conn.commit()
    finally:
        conn.close()


def _refuse_loose(monkeypatch) -> None:
    """This process is loose code, and the test fence does not own the store."""
    import importlib

    claim = importlib.import_module("moxi._store_claim")
    monkeypatch.setattr(claim, "source", lambda: claim.Source("loose"))
    monkeypatch.setattr(claim, "_test_owns", lambda path: False)
    monkeypatch.setattr(claim, "_checkout_store_upgrade", False)


# --- where it lives, and the first write -------------------------------------------------

def test_the_store_is_in_the_modules_data_dir(fence, store_path):
    import moxi.paths

    assert store_path == moxi.paths.Layout("projects").data_dir() / "projects.db"
    # On Windows a module's folders are the fenced home's known folders.
    assert store_path.is_relative_to(fence.home if os.name == "nt" else fence.short)


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX file modes")
def test_the_first_write_creates_a_private_wal_store_at_the_current_version(store_path):
    store.write(lambda conn: store.insert(conn, key="one", root=rooted("/srv/one")))
    assert stat.S_IMODE(store_path.stat().st_mode) == 0o600
    conn = sqlite3.connect(store_path)
    try:
        assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    finally:
        conn.close()
    assert _user_version(store_path) == len(store.STEPS) == api._VERSION


def test_the_read_versions_include_the_current_one():
    assert api._VERSION in api._READS
    assert api._VERSION == len(store.STEPS)


# --- reads never write -------------------------------------------------------------------

def test_a_missing_store_reads_as_no_projects_and_is_not_created(store_path):
    assert api.list_projects() == []
    with pytest.raises(api.NotFound):
        api.get("anything")
    assert api.for_path("/") is None
    assert not store_path.exists()
    assert not store_path.parent.exists()


def test_a_store_no_write_has_set_up_reads_as_empty(store_path):
    store_path.parent.mkdir(parents=True)
    store_path.write_bytes(b"")
    assert api.list_projects() == []
    assert store_path.read_bytes() == b""
    assert sorted(p.name for p in store_path.parent.iterdir()) == ["projects.db"]


def test_a_read_leaves_the_files_bytes_unchanged(golden_copy, store_path):
    before = _bytes(store_path)
    api.list_projects()
    api.get("alpha")
    api.for_path(os.path.join(golden_copy, "alpha", "src"))
    api.kinds()
    assert _bytes(store_path) == before


def test_a_read_of_an_older_store_answers_and_leaves_it_as_it_was(golden_copy, store_path,
                                                                  next_version):
    before = _bytes(store_path)
    assert [p.key for p in api.list_projects()] == ["alpha", "Beta", "delta.web", "gamma"]
    assert _bytes(store_path) == before
    assert _user_version(store_path) == next_version - 1


def test_a_write_migrates_an_older_store(golden_copy, store_path, next_version):
    store.write(lambda conn: store.add_agent(conn, "gamma", "new-agent"))
    assert _user_version(store_path) == next_version
    assert api.get("gamma").associated == ("new-agent",)


def _tables(path) -> set[str]:
    conn = sqlite3.connect(path)
    try:
        return {name for (name,) in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'")}
    finally:
        conn.close()


def test_a_version_1_store_still_reads_and_is_left_as_it_was(v1_copy, store_path):
    before = _bytes(store_path)
    assert [p.key for p in api.list_projects()] == ["alpha", "Beta", "delta.web", "gamma"]
    assert api.get("alpha").associated == ("helper", "scout")
    assert dict(api.get("alpha").dirs) == {}
    assert api.for_path(os.path.join(v1_copy, "work", "delta", "x")).key == "delta.web"
    assert store.remove_status("a" * 43) is None
    assert _bytes(store_path) == before
    assert _user_version(store_path) == 1
    assert "remove_status" not in _tables(store_path)
    assert "project_dirs" not in _tables(store_path)


def test_a_write_migrates_a_version_1_store_to_3(v1_copy, store_path):
    store.write(lambda conn: store.add_agent(conn, "gamma", "new-agent"))
    assert _user_version(store_path) == 3 == api._VERSION
    assert {"remove_status", "project_dirs"} <= _tables(store_path)
    assert api.get("gamma").associated == ("new-agent",)
    assert [p.key for p in api.list_projects()] == ["alpha", "Beta", "delta.web", "gamma"]


def test_a_version_2_store_still_reads_and_is_left_as_it_was(v2_copy, store_path):
    before = _bytes(store_path)
    assert [p.key for p in api.list_projects()] == ["alpha", "Beta", "delta.web", "gamma"]
    assert dict(api.get("alpha").dirs) == {}
    assert _bytes(store_path) == before
    assert _user_version(store_path) == 2
    assert "project_dirs" not in _tables(store_path)


def test_a_write_or_setup_migrates_a_version_2_store_to_3(v2_copy, store_path):
    assert store.setup() == 0
    assert _user_version(store_path) == 3 == api._VERSION
    assert "project_dirs" in _tables(store_path)
    updated = store.write(lambda conn: store.update(conn, "gamma", dirs={"media": "code/gamma"}))
    assert dict(updated.dirs) == {"media": os.path.normpath("code/gamma")}
    assert [p.key for p in api.list_projects()] == ["alpha", "Beta", "delta.web", "gamma"]


def test_the_status_read_never_writes(golden_copy, store_path):
    store.write(lambda conn: store.keep_remove_status(conn, "j" * 43, "gamma",
                                                      {"state": "removed", "key": "gamma"}))
    before = _bytes(store_path)
    assert store.remove_status("j" * 43)["state"] == "removed"
    assert store.remove_status("k" * 43) is None
    assert _bytes(store_path) == before


def test_the_status_read_of_a_missing_store_makes_no_file(store_path):
    assert store.remove_status("j" * 43) is None
    assert not store_path.exists() and not store_path.parent.exists()


def test_the_status_read_of_a_newer_store_is_too_new(golden_copy, store_path):
    _set_user_version(store_path, api._VERSION + 1)
    before = _bytes(store_path)
    with pytest.raises(api.TooNew):
        store.remove_status("j" * 43)
    assert _bytes(store_path) == before


def test_a_store_older_than_the_code_reads_is_unreadable_naming_the_install(
        golden_copy, store_path, next_version, monkeypatch):
    monkeypatch.setattr(api, "_READS", frozenset({next_version}))
    before = _bytes(store_path)
    with pytest.raises(api.Unreadable) as caught:
        api.list_projects()
    assert caught.value.exit_code == 1
    assert "moxi install projects" in str(caught.value)
    assert _bytes(store_path) == before


def test_a_newer_store_refuses_a_read_with_exit_3(golden_copy, store_path):
    _set_user_version(store_path, api._VERSION + 1)
    before = _bytes(store_path)
    with pytest.raises(api.TooNew) as caught:
        api.get("alpha")
    exc = caught.value
    assert isinstance(exc, api.Unreadable)
    assert isinstance(exc, moxi.store.StoreTooNew)
    assert exc.exit_code == 3
    assert "moxi install projects" in str(exc)
    assert _bytes(store_path) == before


def test_a_newer_store_refuses_a_write_with_exit_3(golden_copy, store_path):
    _set_user_version(store_path, api._VERSION + 1)
    before = _bytes(store_path)
    with pytest.raises(moxi.store.StoreTooNew) as caught:
        store.write(lambda conn: store.add_agent(conn, "gamma", "x"))
    assert isinstance(caught.value, api.TooNew)
    assert caught.value.exit_code == 3
    assert _bytes(store_path) == before


def test_a_migration_the_core_refuses_keeps_its_words(golden_copy, store_path, monkeypatch):
    _set_user_version(store_path, api._VERSION - 1)
    _refuse_loose(monkeypatch)
    assert api.get("alpha").key == "alpha"
    with pytest.raises(UpgradeRefused) as caught:
        store.write(lambda conn: store.add_agent(conn, "gamma", "x"))
    exc = caught.value
    assert exc.reason == exc.fix == str(exc)
    assert exc.exit_code == 3
    assert isinstance(exc, api.Unreadable)
    assert isinstance(exc, moxi.store.StoreUpgradeRefused)
    assert not isinstance(exc, api.TooNew)
    assert "Nothing was changed" in str(exc)
    assert "MOXI_CHECKOUT_STORE_UPGRADE=1" in str(exc)
    assert "moxi install projects" not in str(exc)
    assert _user_version(store_path) == api._VERSION - 1


def test_a_write_stops_when_another_release_migrated_past_it_under_the_lock(
        golden_copy, store_path, monkeypatch):
    migrate = moxi.store.migrate

    def migrate_then_overtaken(conn, steps):
        done = migrate(conn, steps)
        _set_user_version(store_path, api._VERSION + 1)
        return done

    monkeypatch.setattr(moxi.store, "migrate", migrate_then_overtaken)
    with pytest.raises(api.TooNew):
        store.write(lambda conn: store.add_agent(conn, "gamma", "late"))
    monkeypatch.setattr(moxi.store, "migrate", migrate)
    _set_user_version(store_path, api._VERSION)
    assert api.get("gamma").associated == ()


def test_the_migration_runs_outside_the_writes_transaction(store_path, monkeypatch):
    seen = []
    migrate = moxi.store.migrate

    def watched(conn, steps):
        seen.append(conn.in_transaction)
        return migrate(conn, steps)

    monkeypatch.setattr(moxi.store, "migrate", watched)
    store.write(lambda conn: store.insert(conn, key="one", root=rooted("/srv/one")))
    assert seen == [False]


def test_a_write_locked_out_past_the_wait_is_busy_with_exit_75(golden_copy, store_path,
                                                                monkeypatch):
    monkeypatch.setattr(store, "TIMEOUT", 0.05)
    holder_conn = sqlite3.connect(store_path, isolation_level=None)
    try:
        holder_conn.execute("BEGIN IMMEDIATE")
        with pytest.raises(api.Busy) as caught:
            store.write(lambda conn: store.add_agent(conn, "gamma", "x"))
        assert caught.value.exit_code == 75
        assert isinstance(caught.value, api.Unreadable)
    finally:
        holder_conn.execute("ROLLBACK")
        holder_conn.close()


def test_a_corrupt_store_is_unreadable_with_exit_1(store_path):
    store_path.parent.mkdir(parents=True)
    store_path.write_bytes(b"this is not a database, not at all, " * 200)
    with pytest.raises(api.Unreadable) as caught:
        api.list_projects()
    assert caught.value.exit_code == 1
    assert caught.value.fix
    with pytest.raises(api.Unreadable):
        store.write(lambda conn: store.insert(conn, key="x", root="/x"))


def test_busy_errors_map_to_busy():
    err = sqlite3.OperationalError("database is locked")
    assert isinstance(api._unreadable("/s.db", err), api.Busy)


# --- the row writes ----------------------------------------------------------------------

def test_insert_returns_the_row_with_a_utc_birth_time(store_path):
    project = store.write(lambda conn: store.insert(conn, key="one", root=rooted("/srv/one/./x/.."),
                                                    lead="boss"))
    assert project.key == "one" and project.root == rooted("/srv/one") and project.kind == "project"
    assert project.lead == "boss" and project.associated == () and project.notes_root is None
    assert project.created.endswith("Z") and project.created[10] == "T"
    assert api.get("one") == project


def test_a_key_taken_ignoring_case_is_refused(golden_copy):
    with pytest.raises(Refused, match="keys ignore case"):
        store.write(lambda conn: store.insert(conn, key="ALPHA", root="/elsewhere"))


def test_a_taken_root_is_refused(golden_copy):
    root = os.path.join(golden_copy, "alpha")
    with pytest.raises(Refused, match="already project 'alpha'"):
        store.write(lambda conn: store.insert(conn, key="other", root=root + "/."))


def test_insert_applies_the_rules(store_path):
    for bad in (dict(key="con", root="/x"), dict(key="ok", root="rel"),
                dict(key="ok", root="/x", lead="two words"),
                dict(key="ok", root="/x", notes_root="rel"),
                dict(key="ok", root="/x", kind="bad kind")):
        with pytest.raises(Refused):
            store.write(lambda conn, bad=bad: store.insert(conn, **bad))
    assert api.list_projects() == []


def test_a_refused_write_leaves_nothing_behind(golden_copy, store_path):
    def two(conn):
        store.insert(conn, key="first", root=rooted("/srv/first"))
        store.insert(conn, key="alpha", root=rooted("/srv/again"))

    with pytest.raises(Refused):
        store.write(two)
    with pytest.raises(api.NotFound):
        api.get("first")


@pytest.mark.usefixtures("needs_symlinks")
def test_update_changes_named_fields_and_rewrites_the_resolved_root(golden_copy, tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "link"
    link.symlink_to(real)
    project = store.write(lambda conn: store.update(conn, "GAMMA", root=str(link),
                                                    lead=None, kind="agent"))
    assert (project.key, project.root, project.kind, project.lead) == (
        "gamma", str(link), "agent", None)
    conn = sqlite3.connect(api._store_path())
    try:
        assert conn.execute("SELECT root_real FROM projects WHERE key = 'gamma'"
                            ).fetchone()[0] == str(real)
    finally:
        conn.close()


def test_update_with_nothing_named_is_usage(golden_copy):
    with pytest.raises(Usage) as caught:
        store.write(lambda conn: store.update(conn, "alpha"))
    assert caught.value.exit_code == 2


def test_update_of_an_unknown_key_is_not_found(golden_copy):
    with pytest.raises(api.NotFound) as caught:
        store.write(lambda conn: store.update(conn, "nope", lead="x"))
    assert caught.value.key == "nope" and caught.value.exit_code == 3


def test_update_refuses_a_root_another_project_holds(golden_copy):
    with pytest.raises(Refused):
        store.write(lambda conn: store.update(conn, "gamma",
                                              root=os.path.join(golden_copy, "alpha")))


def test_a_lead_already_in_the_set_is_refused(golden_copy):
    with pytest.raises(Refused, match="agents remove alpha helper"):
        store.write(lambda conn: store.update(conn, "alpha", lead="helper"))


def test_the_lead_is_not_added_to_the_set(golden_copy):
    with pytest.raises(Refused, match="is the lead"):
        store.write(lambda conn: store.add_agent(conn, "alpha", "lead-a"))


def test_adding_a_pair_twice_is_refused(golden_copy):
    with pytest.raises(Refused, match="already associated"):
        store.write(lambda conn: store.add_agent(conn, "alpha", "helper"))


def test_removing_a_pair_that_is_not_there_is_refused(golden_copy):
    with pytest.raises(Refused) as caught:
        store.write(lambda conn: store.remove_agent(conn, "alpha", "stranger"))
    assert caught.value.exit_code == 3
    with pytest.raises(Refused, match="--no-lead"):
        store.write(lambda conn: store.remove_agent(conn, "alpha", "lead-a"))


def test_agents_are_kept_by_the_stored_key(golden_copy):
    project = store.write(lambda conn: store.add_agent(conn, "BETA", "watcher"))
    assert project.key == "Beta" and project.associated == ("watcher",)
    project = store.write(lambda conn: store.remove_agent(conn, "beta", "watcher"))
    assert project.associated == ()


def test_delete_refuses_while_agents_are_associated(golden_copy):
    with pytest.raises(Refused, match="agents remove alpha NAME"):
        store.write(lambda conn: store.delete(conn, "alpha"))
    assert api.get("alpha")


def test_delete_removes_the_row_and_returns_it(golden_copy):
    gone = store.write(lambda conn: store.delete(conn, "GAMMA"))
    assert gone.key == "gamma"
    with pytest.raises(api.NotFound):
        api.get("gamma")


def test_dirs_are_stored_updated_cleared_and_deleted_with_the_project(store_path):
    added = store.write(lambda conn: store.insert(
        conn, key="one", root=rooted("/srv/one"),
        dirs={"media": "code/one", "datasets": rooted("/srv/data/one")}))
    assert dict(added.dirs) == {"datasets": rooted("/srv/data/one"),
                                "media": os.path.normpath("code/one")}
    assert api.get("ONE").dirs == added.dirs
    updated = store.write(lambda conn: store.update(
        conn, "one", dirs={"media": rooted("/srv/other/one"), "datasets": None,
                           "absent": None}))
    assert dict(updated.dirs) == {"media": rooted("/srv/other/one")}
    with pytest.raises(Usage):
        store.write(lambda conn: store.update(conn, "one", dirs={}))
    gone = store.write(lambda conn: store.delete(conn, "one"))
    assert dict(gone.dirs) == {"media": rooted("/srv/other/one")}
    again = store.write(lambda conn: store.insert(conn, key="one", root=rooted("/srv/one")))
    assert dict(again.dirs) == {}


def test_insert_and_update_refuse_bad_dir_names_and_paths(store_path):
    for bad in ({"notes": "code/x"}, {"BAD": "code/x"}, {"media": "../escape"},
                {"media": "a/../b"}):
        with pytest.raises(Refused):
            store.write(lambda conn, bad=bad: store.insert(
                conn, key="one", root=rooted("/srv/one"), dirs=bad))
    store.write(lambda conn: store.insert(conn, key="one", root=rooted("/srv/one")))
    for bad in ({"notes": None}, {"BAD": None}, {"media": "../escape"}):
        with pytest.raises(Refused):
            store.write(lambda conn, bad=bad: store.update(conn, "one", dirs=bad))
