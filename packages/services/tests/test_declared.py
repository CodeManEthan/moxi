"""Written rows as run-time declarations: the mapping field by field, what is left out,
each read failure raising, and the core reading them through `UNITS_FROM`."""

from __future__ import annotations

import sqlite3
import sys

import pytest

import moxi.units
from moxi_services import rows, store, units
from moxi_services.errors import Busy, TooNew, Unreadable

from services_kit import add, adopted, written

OTHER = "darwin" if sys.platform != "darwin" else "linux"


def test_no_store_declares_nothing(store_path):
    assert units.declared() == {}
    assert not store_path.exists()


def test_a_store_with_no_written_row_declares_nothing():
    add(**adopted())
    assert units.declared() == {}


def test_services_own_timer_is_no_written_row_the_core_reads():
    add(**written("web"))
    assert rows.module_rows(["services"])[0][0].id == "services/alerts"
    assert units.declared() == {"daemons": {"web": units.declared()["daemons"]["web"]}}
    assert "timers" not in units.declared()


def test_the_announcement_gives_the_short_line_and_its_timers_words():
    import moxi.modules
    from moxi_services import watch

    found = moxi.modules.load("services")
    assert found.ok, found.reason
    assert (found.announces, found.short_summary) == (
        6, "every daemon and timer on the machine")
    timer = found.timers["alerts"]
    assert timer["title"] == "Services alerts"
    assert timer["purpose"] == ("Tells the queue owner when a check or a timer's run "
                                "starts failing, reminds daily and says when it clears.")
    entry = watch.entry()
    assert entry["title"] == "Approval watch"
    assert entry["purpose"] == ("Turns off an approved timer that was changed, holds back "
                                "a changed daemon, and tells the operator.")
    row = watch.watch_row("approvals")
    assert (row.title, row.purpose) == (entry["title"], entry["purpose"])
    # The words ride along: no unit file and no digest changes with them.
    for unit in (timer, entry):
        bare = {k: v for k, v in unit.items() if k not in ("title", "purpose")}
        assert moxi.units.digest(unit) == moxi.units.digest(bare)


def test_a_daemon_maps_field_by_field():
    add(**written("web", cwd="/srv/web", doc="the site", enabled=True,
                  health=["/usr/bin/true"], project="portfolio", launches_session=True))
    assert units.declared() == {"daemons": {"web": {
        "argv": ["/usr/bin/python3", "-m", "http.server"],
        "cwd": "/srv/web",
        "platforms": [sys.platform],
        "stop": "group",
        "upgrade": "keep",
        "doc": "the site",
    }}}


def test_a_flag_that_is_off_declares_enabled_false_and_no_doc_when_empty():
    add(**written("web"))
    entry = units.declared()["daemons"]["web"]
    assert entry["enabled"] is False
    assert "doc" not in entry and "cwd" not in entry


def test_timers_carry_their_schedule_and_no_switch():
    add(**written("every", kind="timer", every="15m", enabled=True))
    add(**written("at", kind="timer", at=["02:30"]))
    add(**written("days", kind="timer", at=["09:00", "17:00"], days=["mon", "fri"],
                  enabled=True))
    timers = units.declared()["timers"]
    assert timers["every"] == {"argv": ["/usr/bin/python3", "-m", "http.server"],
                               "every": "15m", "platforms": [sys.platform]}
    assert timers["at"] == {"argv": ["/usr/bin/python3", "-m", "http.server"],
                            "at": ["02:30"], "enabled": False,
                            "platforms": [sys.platform]}
    assert timers["days"]["at"] == ["09:00", "17:00"]
    assert timers["days"]["days"] == ["mon", "fri"]
    for entry in timers.values():
        assert "switch" not in entry and "stop" not in entry and "upgrade" not in entry


def test_adopted_rows_are_left_out_and_a_row_being_removed_until_its_last_step():
    add(**written("web"))
    add(**written("gone"))
    add(**adopted())
    store.write(lambda conn: store.set_removing(conn, "gone", by="test"))
    # Marked, its unit stays declared, so an install while its listeners run keeps it.
    assert set(units.declared()["daemons"]) == {"gone", "web"}
    with units.leaving(store.get("gone")):
        assert set(units.declared()["daemons"]) == {"web"}
    # Its unit was being taken away: while the row is left, marked, it stays out.
    assert set(units.declared()["daemons"]) == {"web"}


def test_a_row_of_another_system_names_that_system():
    add(**written("web", platform=OTHER))
    assert units.declared()["daemons"]["web"]["platforms"] == [OTHER]


# --- failures raise ---------------------------------------------------------------------

def test_a_store_too_new_raises(too_new):
    with pytest.raises(TooNew):
        units.declared()


def test_an_unreadable_store_raises(store_path):
    store_path.parent.mkdir(parents=True)
    store_path.write_bytes(b"not a database at all" * 100)
    with pytest.raises(Unreadable):
        units.declared()


def test_a_store_not_set_up_raises_rather_than_declaring_nothing(store_path):
    store_path.parent.mkdir(parents=True)
    store_path.write_bytes(b"")
    with pytest.raises(Unreadable):
        units.declared()


def test_a_busy_store_raises(store_path, monkeypatch):
    add(**written())
    monkeypatch.setattr(store, "TIMEOUT", 0.05)
    conn = sqlite3.connect(store_path, isolation_level=None)
    conn.execute("PRAGMA locking_mode = EXCLUSIVE")
    conn.execute("BEGIN EXCLUSIVE")
    try:
        with pytest.raises(Busy):
            units.declared()
    finally:
        conn.execute("ROLLBACK")
        conn.close()


# --- through the core -------------------------------------------------------------------

def test_the_core_reads_written_rows_through_units_from():
    add(**written("web", enabled=True, cwd="/srv/web", doc="the site"))
    add(**written("nightly", kind="timer", at=["02:30"], days=["mon"]))
    add(**written("often", kind="timer", every="5m", platform=OTHER))
    found = moxi.units.declarations("services")
    assert found.rejected == {}
    assert set(found.daemons) == {"web"}
    assert set(found.timers) == {"alerts", "nightly", "often"}
    assert list(found.daemons["web"]["argv"]) == ["/usr/bin/python3", "-m", "http.server"]
    assert found.daemons["web"]["upgrade"] == "keep"


def test_the_core_sees_a_failed_read_as_a_declaration_error(too_new):
    with pytest.raises(moxi.units.DeclarationError) as caught:
        moxi.units.declarations("services")
    assert caught.value.module == "services"
    assert "TooNew" in caught.value.text
