"""The store: made by the first write, never by a read; migrated; its checks; the row
writes; and each way a read or write fails."""

from __future__ import annotations

import os
import sqlite3
import sys

import pytest

from moxi_services import store
from moxi_services.errors import Busy, Refused, TooNew, Unreadable, UpgradeRefused, Usage

from services_kit import add, adopted, written

OWNER_TABLE = "_moxi_store_owner"
#: The tables the approvals step adds (with the table SQLite keeps for AUTOINCREMENT).
APPROVAL_TABLES = ("approvals", "declines", "holds", "marks", "messages", "notes",
                   "requests", "ring", "sqlite_sequence", "taken", "told", "watch")


def test_a_read_never_creates_the_store(store_path):
    assert store.read_rows() == []
    assert store.get("web") is None
    assert store.of_project("p") == []
    assert not store_path.exists()
    assert not store_path.parent.exists()


def test_the_first_write_creates_a_private_store_at_the_schema_version(store_path):
    row = add(**written())
    assert store_path.exists()
    if sys.platform != "win32":
        assert store_path.stat().st_mode & 0o777 == 0o600
    conn = sqlite3.connect(store_path)
    assert conn.execute("PRAGMA user_version").fetchone()[0] == store.VERSION
    assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    conn.close()
    assert store.read_rows() == [row]


def test_a_written_row_reads_back_with_its_fields():
    row = add(**written("mail", kind="timer", every="5m", cwd="/srv/mail", enabled=True,
                        health=["/usr/bin/true"], project="portfolio",
                        launches_session=True, doc="send the mail", by="moxi services"))
    assert row.id == "services/mail" and row.module == "services"
    assert (row.form, row.kind, row.every, row.at, row.days) == ("written", "timer", "5m",
                                                                 None, None)
    assert row.argv == ("/usr/bin/python3", "-m", "http.server")
    assert row.health == ("/usr/bin/true",)
    assert (row.enabled, row.removing, row.launches_session) == (True, False, True)
    assert (row.cwd, row.project, row.doc, row.stopped) == ("/srv/mail", "portfolio",
                                                            "send the mail", None)
    assert row.platform == sys.platform and row.here
    # `created` is to the microsecond, in the second `changed` names.
    assert row.created[:19] == row.changed[:19] and row.changed_by == "moxi services"
    assert row.created.endswith("Z")
    assert row.as_dict()["argv"] == ["/usr/bin/python3", "-m", "http.server"]
    assert row.as_dict()["id"] == "services/mail"


def test_an_adopted_row_and_a_timer_at_set_times():
    one = add(**adopted())
    two = add(**written("nightly", kind="timer", at=["02:30", "14:00"],
                        days=["mon", "fri"]))
    assert (one.form, one.unit, one.argv, one.enabled) == ("adopted", "backup.timer", None,
                                                           False)
    assert (two.at, two.days, two.every) == (("02:30", "14:00"), ("mon", "fri"), None)
    assert [r.name for r in store.read_rows()] == ["backup", "nightly"]


def test_a_row_of_another_system_is_not_here():
    row = add(**written(platform="darwin" if sys.platform != "darwin" else "linux"))
    assert not row.here


def test_a_name_is_unique_across_projects_and_the_refusal_suggests_one():
    add(**written(project="studio"))
    with pytest.raises(Refused) as caught:
        add(**written(project="portfolio"))
    assert caught.value.exit_code == 3
    assert caught.value.reason == ("web is taken (project studio); names are unique "
                                   "across projects")
    assert caught.value.fix == "try portfolio-web"
    with pytest.raises(Refused) as caught:
        add(**adopted("web", unit="web.service", kind="daemon"))
    assert caught.value.fix == "pick another name"


def test_a_suggestion_is_made_only_when_it_is_a_valid_name():
    add(**written("app-web"))
    with pytest.raises(Refused) as caught:
        add(**written("app-web", project="App"))
    assert caught.value.fix == "pick another name"
    add(**written("db"))
    with pytest.raises(Refused) as caught:
        add(**written("db", project="Delta.Web"))
    assert caught.value.fix == "try delta-web-db"


@pytest.mark.parametrize("fields", [
    written("Web"),
    written("web_1"),
    written(argv=["python3"]),
    written(argv=[]),
    written(cwd="relative"),
    written(kind="timer"),
    written(kind="timer", every="0m"),
    written(kind="timer", every="25h"),
    written(kind="timer", every="5m", at=["09:00"]),
    written(kind="timer", every="5m", days=["mon"]),
    written(kind="timer", at=["9:00"]),
    written(kind="timer", at=["09:00"], days=["monday"]),
    written(every="5m"),
    written(unit="web.service"),
    written(health=[]),
    written(doc="two\nlines"),
    written(platform="sunos"),
    written(form="module"),
    written(kind="socket"),
    adopted(unit=None),
    adopted(argv=["/bin/true"]),
    adopted(kind="daemon", unit="web.service", every="5m"),
    adopted(days=["mon"]),
    adopted(every="5m", at=["09:00"]),
], ids=lambda f: f"{f['name']}-{f['form']}-{len(f)}")
def test_fields_out_of_shape_are_a_usage_error_and_write_nothing(fields, store_path):
    with pytest.raises(Usage) as caught:
        add(**fields)
    assert caught.value.exit_code == 2
    assert store.read_rows() == []


@pytest.mark.parametrize("sql", [
    "INSERT INTO services (name, form, kind, unit, platform, created, changed, changed_by)"
    " VALUES ('a', 'written', 'daemon', 'x.service', 'linux', 't', 't', 'b')",
    "INSERT INTO services (name, form, kind, argv, platform, created, changed, changed_by)"
    " VALUES ('a', 'adopted', 'daemon', '[\"/bin/true\"]', 'linux', 't', 't', 'b')",
    "INSERT INTO services (name, form, kind, argv, platform, created, changed, changed_by)"
    " VALUES ('a', 'written', 'timer', '[\"/bin/true\"]', 'linux', 't', 't', 'b')",
    "INSERT INTO services (name, form, kind, argv, every, platform, created, changed,"
    " changed_by) VALUES ('a', 'written', 'daemon', '[\"/bin/true\"]', '5m', 'linux', 't',"
    " 't', 'b')",
    "INSERT INTO services (name, form, kind, argv, every, at, platform, created, changed,"
    " changed_by) VALUES ('a', 'written', 'timer', '[\"/bin/true\"]', '5m', '[]', 'linux',"
    " 't', 't', 'b')",
    "INSERT INTO services (name, form, kind, argv, every, days, platform, created,"
    " changed, changed_by) VALUES ('a', 'written', 'timer', '[\"/bin/true\"]', '5m', '[]',"
    " 'linux', 't', 't', 'b')",
    "INSERT INTO services (name, form, kind, unit, platform, created, changed, changed_by)"
    " VALUES ('a', 'module', 'daemon', 'x.service', 'linux', 't', 't', 'b')",
    "INSERT INTO services (name, form, kind, unit, platform, created, changed, changed_by)"
    " VALUES ('a', 'adopted', 'socket', 'x.service', 'linux', 't', 't', 'b')",
    "INSERT INTO services (name, form, kind, unit, platform, created, changed, changed_by)"
    " VALUES ('a', 'adopted', 'daemon', 'x.service', 'sunos', 't', 't', 'b')",
    "INSERT INTO services (name, form, kind, unit, enabled, platform, created, changed,"
    " changed_by) VALUES ('a', 'adopted', 'daemon', 'x.service', 2, 'linux', 't', 't', 'b')",
    "INSERT INTO services (name, form, kind, unit, removing, platform, created, changed,"
    " changed_by) VALUES ('a', 'adopted', 'daemon', 'x.service', 2, 'linux', 't', 't', 'b')",
    "INSERT INTO services (name, form, kind, unit, launches_session, platform, created,"
    " changed, changed_by) VALUES ('a', 'adopted', 'daemon', 'x.service', 2, 'linux', 't',"
    " 't', 'b')",
    "INSERT INTO services (name, form, kind, unit, every, platform, created, changed,"
    " changed_by) VALUES ('a', 'adopted', 'daemon', 'x.service', '5m', 'linux', 't', 't',"
    " 'b')",
    "INSERT INTO services (name, form, kind, unit, every, at, platform, created, changed,"
    " changed_by) VALUES ('a', 'adopted', 'timer', 'x.timer', '5m', '[]', 'linux', 't',"
    " 't', 'b')",
    "INSERT INTO services (name, form, kind, unit, days, platform, created, changed,"
    " changed_by) VALUES ('a', 'adopted', 'timer', 'x.timer', '[]', 'linux', 't', 't',"
    " 'b')",
])
def test_the_store_checks_hold_whatever_writes_to_it(sql):
    with pytest.raises(sqlite3.IntegrityError):
        store.write(lambda conn: conn.execute(sql))


def test_the_row_writes_set_their_column_and_the_change_stamp():
    add(**written())
    row = store.write(lambda conn: store.set_enabled(conn, "web", enabled=True, by="page"))
    assert row.enabled and row.changed_by == "page"
    row = store.write(lambda conn: store.set_stopped(conn, "web", "2026-10-30T10:00:00Z",
                                                     by="moxi services"))
    assert row.stopped == "2026-10-30T10:00:00Z"
    row = store.write(lambda conn: store.set_stopped(conn, "web", None, by="x"))
    assert row.stopped is None
    row = store.write(lambda conn: store.set_removing(conn, "web", by="x"))
    assert row.removing
    assert store.write(lambda conn: store.delete(conn, "web")) is True
    assert store.write(lambda conn: store.delete(conn, "web")) is False
    assert store.read_rows() == []


def test_a_row_write_on_no_such_row_is_refused():
    add(**written())
    for write in (lambda c: store.set_enabled(c, "nope", enabled=True, by="x"),
                  lambda c: store.set_removing(c, "nope", by="x"),
                  lambda c: store.set_stopped(c, "nope", None, by="x")):
        with pytest.raises(Refused):
            store.write(write)


def test_a_write_that_raises_rolls_back():
    add(**written())

    def half(conn):
        store.set_enabled(conn, "web", enabled=True, by="x")
        raise RuntimeError("stop")

    with pytest.raises(RuntimeError):
        store.write(half)
    assert store.get("web").enabled is False


def test_of_project_matches_ignoring_case():
    add(**written("a", project="Portfolio"))
    add(**written("b", project="other"))
    add(**written("c"))
    assert [r.name for r in store.of_project("portfolio")] == ["a"]


# --- failures ---------------------------------------------------------------------------

def _set_user_version(path, version: int) -> None:
    conn = sqlite3.connect(path)
    try:
        conn.execute(f"PRAGMA user_version = {version}")
        conn.commit()
    finally:
        conn.close()


def _user_version(path) -> int:
    conn = sqlite3.connect(path)
    try:
        return conn.execute("PRAGMA user_version").fetchone()[0]
    finally:
        conn.close()


def _refuse_loose(monkeypatch) -> None:
    """This process is loose code, and the test fence does not own the store."""
    import importlib

    claim = importlib.import_module("moxi._store_claim")
    monkeypatch.setattr(claim, "source", lambda: claim.Source("loose"))
    monkeypatch.setattr(claim, "_test_owns", lambda path: False)
    monkeypatch.setattr(claim, "_checkout_store_upgrade", False)


def test_a_store_too_new_is_refused_for_reads_and_writes(too_new):
    with pytest.raises(TooNew) as caught:
        store.read_rows()
    assert caught.value.exit_code == 3
    assert "moxi install services" in caught.value.fix
    with pytest.raises(TooNew):
        add(**written())


def test_too_new_is_also_the_cores_store_too_new(too_new):
    import moxi.store

    with pytest.raises(moxi.store.StoreTooNew):
        store.read_rows()


def test_a_store_that_is_not_a_database_is_unreadable(store_path):
    store_path.parent.mkdir(parents=True)
    store_path.write_bytes(b"this is not a database, not even close" * 100)
    with pytest.raises(Unreadable) as caught:
        store.read_rows()
    assert caught.value.exit_code == 1 and caught.value.path == str(store_path)
    with pytest.raises(Unreadable):
        add(**written())


def test_an_empty_store_reads_as_no_rows_unless_strict(store_path):
    store_path.parent.mkdir(parents=True)
    store_path.write_bytes(b"")
    assert store.read_rows() == []
    with pytest.raises(Unreadable) as caught:
        store.read_rows(strict=True)
    assert "not set up" in caught.value.reason
    assert store_path.read_bytes() == b""


def test_a_store_at_version_zero_reads_as_no_rows_unless_strict(store_path):
    store_path.parent.mkdir(parents=True)
    sqlite3.connect(store_path).execute("CREATE TABLE x (y)").connection.close()
    assert store.read_rows() == []
    with pytest.raises(Unreadable):
        store.read_rows(strict=True)


def test_a_store_held_locked_past_the_wait_is_busy(store_path, monkeypatch):
    add(**written())
    monkeypatch.setattr(store, "TIMEOUT", 0.05)
    conn = sqlite3.connect(store_path, isolation_level=None)
    conn.execute("PRAGMA locking_mode = EXCLUSIVE")
    conn.execute("BEGIN EXCLUSIVE")
    try:
        with pytest.raises(Busy) as caught:
            store.read_rows()
        assert caught.value.exit_code == 75
        with pytest.raises(Busy):
            add(**written("other"))
    finally:
        conn.execute("ROLLBACK")
        conn.close()


@pytest.mark.skipif(sys.platform == "win32" or os.geteuid() == 0,
                    reason="POSIX modes; root reads anything")
def test_a_store_the_user_cannot_read_says_so(store_path):
    add(**written())
    store_path.chmod(0)
    try:
        with pytest.raises(Unreadable) as caught:
            store.read_rows()
        assert "access" in caught.value.fix or "move the file" in caught.value.fix
    finally:
        store_path.chmod(0o600)


# --- migration for SETUP ----------------------------------------------------------------

def test_migrate_existing_makes_no_store(store_path):
    assert store.migrate_existing() is False
    assert not store_path.exists()


def test_migrate_existing_sets_up_a_store_a_write_left_at_version_zero(store_path):
    store_path.parent.mkdir(parents=True)
    sqlite3.connect(store_path).execute("CREATE TABLE x (y)").connection.close()
    assert store.migrate_existing() is True
    assert store.read_rows(strict=True) == []


def test_migrate_existing_refuses_a_store_too_new(too_new):
    with pytest.raises(TooNew):
        store.migrate_existing()


def test_a_migration_the_core_refuses_keeps_its_words(store_path, monkeypatch):
    import moxi.store

    add(**written())
    _set_user_version(store_path, store.VERSION - 1)
    _refuse_loose(monkeypatch)
    assert [row.name for row in store.read_rows()] == ["web"]
    with pytest.raises(UpgradeRefused) as caught:
        add(**written("other"))
    exc = caught.value
    assert exc.reason == exc.fix == str(exc)
    assert exc.exit_code == 3
    assert isinstance(exc, Unreadable)
    assert isinstance(exc, moxi.store.StoreUpgradeRefused)
    assert not isinstance(exc, TooNew)
    assert "Nothing was changed" in str(exc)
    assert "MOXI_CHECKOUT_STORE_UPGRADE=1" in str(exc)
    assert "moxi install services" not in str(exc)
    assert _user_version(store_path) == store.VERSION - 1
    with pytest.raises(UpgradeRefused):
        store.migrate_existing()
    assert _user_version(store_path) == store.VERSION - 1


def test_a_next_version_migrates_a_store_forward(monkeypatch):
    add(**written())
    monkeypatch.setattr(store, "STEPS", (*store.STEPS,
                                         "ALTER TABLE services ADD COLUMN extra TEXT;"))
    monkeypatch.setattr(store, "VERSION", len(store.STEPS))
    monkeypatch.setattr(store, "READS", store.READS | {len(store.STEPS)})
    assert store.migrate_existing() is True
    assert [r.name for r in store.read_rows()] == ["web"]


# --- module stops -----------------------------------------------------------------------

def _version_one(store_path):
    """A store made by a release whose schema had only step 1."""
    import moxi.store

    store_path.parent.mkdir(parents=True)
    conn = moxi.store.connect(str(store_path))
    moxi.store.migrate(conn, store.STEPS[:1])
    conn.close()


def test_a_module_stop_is_recorded_by_row_id_and_cleared(store_path):
    assert store.read_module_stops() == {}
    assert not store_path.exists()
    store.write(lambda c: store.set_module_stop(c, "notes/sync", "2030-01-01T00:00:00Z",
                                                by="test"))
    store.write(lambda c: store.set_module_stop(c, "notes/sync", "2030-01-02T00:00:00Z",
                                                by="test"))
    assert store.read_module_stops() == {"notes/sync": "2030-01-02T00:00:00Z"}
    store.write(lambda c: store.set_module_stop(c, "notes/sync", None, by="test"))
    assert store.read_module_stops() == {}
    assert store.read_rows() == []


def test_a_version_one_store_reads_as_no_module_stops(store_path):
    _version_one(store_path)
    assert store.read_module_stops() == {}
    assert store.read_rows() == []
    conn = sqlite3.connect(store_path)
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 1
    conn.close()


def test_a_version_one_store_migrates_to_step_two_on_a_write(store_path):
    _version_one(store_path)
    store.write(lambda c: store.set_module_stop(c, "notes/sync", "2030-01-01T00:00:00Z",
                                                by="test"))
    conn = sqlite3.connect(store_path)
    assert conn.execute("PRAGMA user_version").fetchone()[0] == store.VERSION
    conn.close()
    assert store.read_module_stops() == {"notes/sync": "2030-01-01T00:00:00Z"}


def test_module_stops_of_a_store_too_new_are_refused(too_new):
    with pytest.raises(TooNew):
        store.read_module_stops()


# --- an adopted timer's schedule --------------------------------------------------------

def test_an_adopted_timer_stores_the_schedule_its_unit_runs_on_or_none():
    every = add(**adopted("pulse", unit="pulse.timer", every="5m"))
    hours = add(**adopted("hours", unit="hours.timer", at=["08:00", "09:00"],
                          days=["mon"]))
    bare = add(**adopted())
    assert (every.every, every.at, every.days) == ("5m", None, None)
    assert (hours.every, hours.at, hours.days) == (None, ("08:00", "09:00"), ("mon",))
    assert (bare.every, bare.at, bare.days) == (None, None, None)
    assert store.read_rows() == [bare, hours, every]


_STEP_TWO_ROWS = [
    "INSERT INTO services (name, form, kind, argv, cwd, enabled, stopped, health, project,"
    " launches_session, platform, doc, created, changed, changed_by) VALUES ('web',"
    " 'written', 'daemon', '[\"/bin/true\"]', '/srv', 1, '2026-12-01T00:00:00Z',"
    " '[\"/bin/true\"]', 'studio', 0, 'linux', 'the site', 'c1', 'h1', 'moxi services')",
    "INSERT INTO services (name, form, kind, argv, at, days, platform, created, changed,"
    " changed_by) VALUES ('nightly', 'written', 'timer', '[\"/bin/true\"]',"
    " '[\"02:30\"]', '[\"mon\"]', 'darwin', 'c2', 'h2', 'page')",
    "INSERT INTO services (name, form, kind, argv, every, launches_session, platform,"
    " created, changed, changed_by) VALUES ('mail', 'written', 'timer',"
    " '[\"/bin/true\"]', '5m', 1, 'linux', 'c3', 'h3', 'x')",
    "INSERT INTO services (name, form, kind, unit, enabled, removing, platform, created,"
    " changed, changed_by) VALUES ('backup', 'adopted', 'timer', 'backup.timer', 1, 1,"
    " 'linux', 'c4', 'h4', 'x')",
    "INSERT INTO services (name, form, kind, unit, platform, created, changed, changed_by)"
    " VALUES ('agent', 'adopted', 'daemon', '\\\\Vendor\\\\agent', 'win32', 'c5',"
    " 'h5', 'x')",
]


def test_a_step_two_store_migrates_to_step_three_keeping_every_row(store_path):
    import moxi.store

    store_path.parent.mkdir(parents=True)
    conn = moxi.store.connect(str(store_path))
    moxi.store.migrate(conn, store.STEPS[:2])
    for sql in _STEP_TWO_ROWS:
        conn.execute(sql)
    conn.commit()
    conn.close()
    before = store.read_rows()
    assert [r.name for r in before] == ["agent", "backup", "mail", "nightly", "web"]
    conn = sqlite3.connect(store_path)
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 2  # the read wrote nothing
    conn.close()
    assert store.migrate_existing() is True
    conn = sqlite3.connect(store_path)
    assert conn.execute("PRAGMA user_version").fetchone()[0] == store.VERSION
    tables = {r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert tables - {OWNER_TABLE} == {"module_stops", "services", *APPROVAL_TABLES}
    conn.close()
    assert store.read_rows() == before
    # The new check: an adopted timer may hold a schedule, a written timer must, and a
    # daemon holds none.
    add(**adopted("pulse", unit="pulse.timer", every="5m"))
    add(**adopted("bare", unit="bare.timer"))
    for sql in (
            "INSERT INTO services (name, form, kind, argv, platform, created, changed,"
            " changed_by) VALUES ('a', 'written', 'timer', '[\"/bin/true\"]', 'linux',"
            " 't', 't', 'b')",
            "INSERT INTO services (name, form, kind, unit, every, platform, created,"
            " changed, changed_by) VALUES ('a', 'adopted', 'daemon', 'x.service', '5m',"
            " 'linux', 't', 't', 'b')"):
        with pytest.raises(sqlite3.IntegrityError):
            store.write(lambda c, sql=sql: c.execute(sql))
    assert [r.name for r in store.read_rows()] == ["agent", "backup", "bare", "mail",
                                                   "nightly", "pulse", "web"]


def test_a_step_three_store_migrates_to_step_four_keeping_every_row(store_path):
    import moxi.store

    store_path.parent.mkdir(parents=True)
    conn = moxi.store.connect(str(store_path))
    moxi.store.migrate(conn, store.STEPS[:3])
    for sql in _STEP_TWO_ROWS:
        conn.execute(sql)
    conn.commit()
    conn.close()
    before = store.read_rows()
    assert [r.name for r in before] == ["agent", "backup", "mail", "nightly", "web"]
    assert store.migrate_existing() is True
    conn = sqlite3.connect(store_path)
    assert conn.execute("PRAGMA user_version").fetchone()[0] == store.VERSION
    conn.close()
    assert store.read_rows() == before
    row = add(**adopted("note", kind="triggered", unit="x@failure.service", enabled=True))
    assert row.kind == "triggered" and row.enabled is True
    with pytest.raises(sqlite3.IntegrityError):
        store.write(lambda c: c.execute(
            "INSERT INTO services (name, form, kind, unit, enabled, platform, created,"
            " changed, changed_by) VALUES ('off', 'adopted', 'triggered',"
            " 'y@failure.service', 0, 'linux', 't', 't', 'b')"))
    assert store.get("note").kind == "triggered"


def test_a_services_before_step_three_refuses_a_step_three_store(monkeypatch):
    add(**adopted(every="5m"))
    monkeypatch.setattr(store, "STEPS", store.STEPS[:2])
    monkeypatch.setattr(store, "VERSION", 2)
    monkeypatch.setattr(store, "READS", frozenset({1, 2}))
    with pytest.raises(TooNew):
        store.read_rows()
    with pytest.raises(TooNew):
        store.write(lambda conn: None)


# --- the approvals step -----------------------------------------------------------------

def _store_at(store_path, version: int) -> None:
    """A store made by this code's first `version` steps, holding the step-two rows (the
    triggered one too, from version 4)."""
    import moxi.store

    store_path.parent.mkdir(parents=True, exist_ok=True)
    conn = moxi.store.connect(str(store_path))
    moxi.store.migrate(conn, store.STEPS[:version])
    if version >= 2:
        for sql in _STEP_TWO_ROWS:
            conn.execute(sql)
    else:
        conn.execute(_STEP_TWO_ROWS[0])
    if version >= 4:
        conn.execute(
            "INSERT INTO services (name, form, kind, unit, enabled, platform, created,"
            " changed, changed_by) VALUES ('note', 'adopted', 'triggered',"
            " 'x@failure.service', 1, 'linux', 'c6', 'h6', 'x')")
    conn.commit()
    conn.close()


def test_a_step_four_store_migrates_keeping_every_row(store_path):
    _store_at(store_path, 4)
    before = store.read_rows()
    assert [r.name for r in before] == ["agent", "backup", "mail", "nightly", "note", "web"]
    assert store.migrate_existing() is True
    conn = sqlite3.connect(store_path)
    assert conn.execute("PRAGMA user_version").fetchone()[0] == store.VERSION == 10
    tables = {r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table'")}
    conn.close()
    assert {"requests", "approvals", "declines"} <= tables
    assert store.read_rows() == before
    assert store.read_ledger() == store.Ledger()
    # One waiting request a row, one standing approval a row.
    request = store.Request("r1", "services/web", "d", "amber fox", "b", "claude", store.now())
    store.write(lambda c: store.insert_request(c, request))
    with pytest.raises(sqlite3.IntegrityError):
        store.write(lambda c: store.insert_request(c, store.Request(
            "r2", "services/web", "d", "cobalt wren", "b", "claude", store.now())))
    with pytest.raises(sqlite3.IntegrityError):
        store.write(lambda c: store.insert_request(c, store.Request(
            "r3", "services/api", "d", "amber fox", "b", "claude", store.now())))
    store.write(lambda c: store.insert_approval(c, row="services/web", digest="d",
                                                way="terminal", pointer=None, by="x"))
    store.write(lambda c: store.insert_approval(c, row="services/web", digest="e",
                                                way="comms", pointer="comms:1", by="x"))
    found = store.read_ledger()
    assert [a.digest for a in found.approvals] == ["d", "e"]
    assert found.standing("services/web").digest == "e"
    assert found.approvals[0].end_reason == "replaced by a new approval"
    # The services page's way, with no pointer, as the terminal's.
    store.write(lambda c: store.insert_approval(c, row="services/web", digest="f",
                                                way="page", pointer=None, by="x"))
    assert store.read_ledger().standing("services/web").way == "page"
    with pytest.raises(sqlite3.IntegrityError):
        store.write(lambda c: store.insert_approval(c, row="services/web", digest="g",
                                                    way="page", pointer="page:1", by="x"))


@pytest.mark.parametrize("version", [1, 2, 3, 4])
def test_an_older_store_reads_as_no_approvals_and_changes_no_byte(store_path, version):
    _store_at(store_path, version)
    before = store_path.read_bytes()
    assert store.read_ledger() == store.Ledger()
    assert store.read_rows()
    assert store_path.read_bytes() == before


def test_declared_on_a_step_four_store_returns_its_rows(store_path):
    from moxi_services import units

    _store_at(store_path, 4)
    conn = sqlite3.connect(store_path)
    conn.execute("UPDATE services SET platform = ?, removing = 0", (sys.platform,))
    conn.commit()
    conn.close()
    before = store_path.read_bytes()
    found = units.declared()
    assert sorted(found["daemons"]) == ["web"]
    assert sorted(found["timers"]) == ["mail", "nightly"]
    assert store_path.read_bytes() == before


def test_a_services_before_step_five_refuses_a_step_five_store(monkeypatch):
    add(**written())
    store.write(lambda c: store.insert_approval(c, row="services/web", digest="d",
                                                way="terminal", pointer=None, by="x"))
    monkeypatch.setattr(store, "STEPS", store.STEPS[:4])
    monkeypatch.setattr(store, "VERSION", 4)
    monkeypatch.setattr(store, "READS", frozenset({1, 2, 3, 4}))
    with pytest.raises(TooNew):
        store.read_rows()
    with pytest.raises(TooNew):
        store.write(lambda conn: None)
