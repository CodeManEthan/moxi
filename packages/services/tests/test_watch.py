"""The approval watch: its name and its unit, a pass, the change of each form of row, a
daemon's new version held back, a yes typed at `moxi install`, the landing step and the
guard's refusal of a raw stop of it."""

from __future__ import annotations

import json
import sqlite3
import sys

import moxi.config
import moxi.paths
import moxi.units
import pytest
from fake_units import Unit
from services_kit import add, adopted, written
from told_kit import Clock, FakeTeller, a_timer, approve, unheard

from moxi_services import (acts, approvals, cli, doctor, lifecycle, rows, schedule, state,
                           store, told, units as services_units, watch)

CONNECTOR = "claude-app"
LINUX = pytest.mark.skipif(sys.platform != "linux", reason="adopted timers are wrapped on Linux")


@pytest.fixture
def clock(monkeypatch):
    found = Clock()
    monkeypatch.setattr(store, "clock", found)
    return found


@pytest.fixture
def teller(comms):
    found = FakeTeller()
    comms["teller"], comms["identity"] = found, CONNECTOR
    return found


@pytest.fixture
def agent_run(person, agent):
    person["answer"] = False
    agent["harness"] = "claude"


def run(capsys, *argv):
    code = cli.main(list(argv))
    out, err = capsys.readouterr()
    return code, out, err


def a_pass() -> None:
    assert watch.run_pass(say=lambda _line: None) == 0


def standing(row_id: str):
    return store.read_ledger().standing(row_id)


# --- its name and its unit -----------------------------------------------------------------

def test_the_first_approval_starts_the_watch(fake, site, capsys, clock, person):
    a_timer(fake, on=False)
    assert watch.declared() == {}
    assert run(capsys, "enable", "nightly")[0] == 0
    assert "approvals" in services_units.declared()["timers"]
    assert fake.written["approvals"].enabled is not False
    assert store.read_watch().seen is not None
    # Its first start tells nobody: the store had never seen it written.
    assert store.read_messages() == ()
    # It shows as a row of services' own.
    assert "services/approvals" in [r.id for r in rows.module_rows()[0]]
    assert rows.own_units()["approvals"] == "timer"


@pytest.mark.parametrize("verb", ["disable", "stop", "remove"])
def test_the_watch_disabled_by_an_agent_is_refused(fake, site, capsys, clock, person, verb):
    a_timer(fake, on=False)
    assert run(capsys, "enable", "nightly")[0] == 0
    person["answer"] = False
    code, out, err = run(capsys, verb, "services/approvals")
    assert code == 3 and watch.KEEPS in out + err
    assert fake.written["approvals"].enabled is not False


def test_the_watch_found_missing_is_written_again_and_told(fake, site, capsys, clock, person):
    a_timer(fake, on=False)
    assert run(capsys, "enable", "nightly")[0] == 0
    del fake.written["approvals"]
    assert run(capsys, "start", "nightly")[0] == 0
    assert "approvals" in fake.written
    found = unheard()
    assert len(found) == 1 and "was missing" in found[0].text


@pytest.mark.parametrize("how", ["disabled", "stopped"])
def test_the_watch_found_off_is_enabled_and_told(fake, site, capsys, clock, person, how):
    a_timer(fake, on=False)
    assert run(capsys, "enable", "nightly")[0] == 0
    if how == "disabled":
        fake.written["approvals"].enabled = False
    else:
        fake.written["approvals"].stopped = True
    from moxi_services import doctor as doc

    assert [r.state for r in doc._told_rows()] == ["fail"]
    assert run(capsys, "start", "nightly")[0] == 0
    assert fake.written["approvals"].enabled is True
    assert fake.written["approvals"].stopped is False
    found = unheard()
    assert len(found) == 1 and "was off" in found[0].text


def test_a_pass_never_removes_its_own_unit_and_the_next_command_does(
        fake, site, capsys, clock, person):
    a_timer(fake, on=False)
    assert run(capsys, "enable", "nightly")[0] == 0
    # Nothing is left to watch: the approval ends and the timer is off.
    approvals.revoke(store.get("nightly"))
    store.write(lambda c: store.set_enabled(c, "nightly", enabled=False, by="test"))
    fake.written["nightly"].enabled = False
    assert watch.declared() == {}
    a_pass()
    assert "approvals" in fake.written
    code, _out, err = run(capsys, "start", "nightly")
    assert code == 0, err
    assert "approvals" not in fake.written, err


def test_a_users_row_named_approvals_keeps_its_name_and_the_watch_takes_the_next(
        fake, site, capsys, clock, person, store_path):
    _v5_store(store_path, extra=["approvals"])
    assert store.migrate_existing() is True
    assert store.read_watch().name == "approvals-2"
    assert store.get("approvals").form == "written"
    assert acts.resolve("approvals").id == "services/approvals"
    a_timer(fake, "other", on=False)
    fake.written["approvals"] = Unit("timer", enabled=True)
    assert run(capsys, "enable", "other")[0] == 0
    timers = services_units.declared()["timers"]
    assert "approvals" in timers and "approvals-2" in timers
    assert timers["approvals-2"]["every"] == watch.EVERY
    assert "approvals-2" in fake.written and fake.written["approvals"].kind == "timer"
    # The reserved name is the watch's: no new row may take it.
    code, _out, err = run(capsys, "add", "approvals-2", "--", sys.executable)
    assert code == 3 and "services' own" in err


# --- a pass ------------------------------------------------------------------------------

def test_an_approved_timer_found_off_is_told(fake, site, clock, teller):
    row = a_timer(fake)
    approve(row)
    fake.written["nightly"].enabled = False
    a_pass()
    assert standing(row.id) is None
    assert store.read_ledger().last_ended(row.id).end_reason == approvals.ENDED_OFF_OUTSIDE
    assert len(teller.mails()) == 1 and "Moxi did not do it" in \
        teller.records[teller.mails()[0]].text


def test_an_approved_timer_removed_by_an_agent_is_told(fake, site, capsys, clock, agent_run):
    approve(a_timer(fake))
    assert run(capsys, "remove", "nightly")[0] == 0
    found = unheard()
    assert len(found) == 1 and "was removed by claude" in found[0].text


def test_a_row_running_without_approval_is_told_again_once_it_was_approved(
        fake, site, clock, teller):
    row = a_timer(fake)
    a_pass()
    a_pass()
    assert len(teller.mails()) == 1
    assert "you never approved it" in teller.records[teller.mails()[0]].text
    approve(row)
    fake.written["nightly"].enabled = False
    a_pass()
    assert standing(row.id) is None and len(teller.mails()) == 2
    # Turned on again outside services, with no approval standing.
    fake.written["nightly"].enabled = True
    a_pass()
    a_pass()
    assert len(teller.mails()) == 3
    assert "its approval has ended" in teller.records[teller.mails()[-1]].text


def _on_off_between_passes(row_on, row_off):
    """An on and an off made outside services, one pass between them."""
    row_on()
    a_pass()
    row_off()
    a_pass()


@pytest.mark.parametrize("form", ["written", "adopted", pytest.param("wrapped", marks=LINUX),
                                  "module"])
def test_an_on_and_an_off_outside_with_one_pass_between_end_the_approval(
        fake, site, clock, teller, monkeypatch, form):
    row, on, off = _form(fake, site, monkeypatch, form)
    approve(row, on=False)
    _on_off_between_passes(on, off)
    assert standing(row.id) is None
    assert store.read_ledger().last_ended(row.id).end_reason == approvals.ENDED_OFF_OUTSIDE
    assert len(teller.mails()) == 1


# --- the change of each form -------------------------------------------------------------

SCHED = '''
SUMMARY = "sched"
TIMERS = {"sweep": {"command": "moxi-sched-sweep", "args": ["--all"], "every": "5m",
                    "switch": "sweep.enabled", "doc": "sweep"}}
DAEMONS = {"relay": {"command": "moxi-sched-relay", "switch": "relay.enabled",
                     "doc": "relay"}}
'''


def _switches(fake, monkeypatch):
    found = {"sweep.enabled": True, "relay.enabled": True}
    changes = []

    def config_set(module, key, value=None, *, by):
        if module == "services":
            return real_set(module, key, value, by=by)
        found[key] = value
        changes.append({"module": module, "key": key, "by": by})
        unit = fake.modules.get((module, key.split(".")[0]))
        if unit is not None and unit.kind == "daemon":
            unit.enabled = unit.active = value
        return []

    real_set = moxi.config.set_value
    real_history = moxi.config.history
    real_switch = state.switch_on
    monkeypatch.setattr(moxi.config, "set_value", config_set)
    monkeypatch.setattr(moxi.config, "history", lambda module, key=None, *, tail=200: (
        real_history(module, key, tail=tail) if module == "services" else
        [c for c in changes if c["module"] == module and c["key"] == key][-tail:]))
    monkeypatch.setattr(state, "switch_on", lambda module, switch: (
        real_switch(module, switch) if module == "services" else
        True if switch is None else found.get(switch)))
    return found


def _sched(fake, site, monkeypatch):
    site.module("sched", SCHED)
    fake.modules[("sched", "sweep")] = Unit("timer", enabled=True)
    fake.modules[("sched", "relay")] = Unit("daemon", enabled=False, active=False)
    switches = _switches(fake, monkeypatch)
    switches["relay.enabled"] = False
    entry = moxi.units.declarations("sched").timers["sweep"]
    _record(fake, "sched", "sweep", moxi.units.digest(entry), at="2026-01-01T00:00:00Z")
    return switches


def _record(fake, module, name, digest, *, at="2026-11-08T12:00:00Z", person=False,
            program=("/usr/bin/sweep",)):
    fake.records[(module, name)] = moxi.units.Written(
        module, name, "timer", "[Timer]\n", digest, tuple(program), at, person=person)


def _form(fake, site, monkeypatch, form):
    """A row of `form`, off, and how to turn it on and off outside services."""
    if form == "written":
        row = a_timer(fake, on=False)
        unit = fake.written["nightly"]
    elif form == "adopted":
        fake.foreign["site.service"] = Unit("daemon", enabled=False)
        row = add(**adopted("site", kind="daemon", unit="site.service", enabled=False))
        unit = fake.foreign["site.service"]
    elif form == "wrapped":
        fake.foreign["backup.timer"] = Unit("timer", enabled=False)
        row = add(**adopted("backup", platform="linux", enabled=False))
        moxi.config.set_value("services", state.key("backup"), value=False, by="test")
        fake.wrapped["backup.timer"] = moxi.units.Wrapped("services", state.key("backup"),
                                                          "backup")
        unit = fake.foreign["backup.timer"]
    else:
        switches = _sched(fake, site, monkeypatch)
        switches["sweep.enabled"] = False
        row = acts.resolve("sched/sweep")

        def on():
            moxi.config.set_value("sched", "sweep.enabled", value=True, by="someone")

        def off():
            moxi.config.set_value("sched", "sweep.enabled", value=False, by="someone")
        return row, on, off

    def flip(*, value):
        if form == "wrapped":
            moxi.config.set_value("services", state.key("backup"), value=value, by="someone")
        unit.enabled = value
        unit.active = value and unit.kind == "daemon"
    return row, lambda: flip(value=True), lambda: flip(value=False)


def test_a_written_timer_that_changed_is_turned_off_and_told(fake, site, clock, teller):
    row = a_timer(fake)
    approve(row)
    store.write(lambda c: c.execute("UPDATE services SET every = '5m' WHERE name = 'nightly'"))
    a_pass()
    assert standing(row.id) is None and fake.written["nightly"].enabled is False
    text = teller.records[teller.mails()[0]].text
    assert "Moxi turned off services/nightly" in text and "every 30m" in text \
        and "every 5m" in text
    assert f"Its code is {store.read_ledger().waiting(row.id).code}." in text


def test_the_watchs_message_is_the_same_with_the_launcher_and_asks_nothing(
        fake, site, clock, teller, launcher):
    from test_asking import FakeLauncher

    found = FakeLauncher()
    launcher["api"] = found
    row = a_timer(fake)
    approve(row)
    store.write(lambda c: c.execute("UPDATE services SET every = '5m' WHERE name = 'nightly'"))
    a_pass()
    request = store.read_ledger().waiting(row.id)
    text = teller.records[teller.mails()[0]].text
    assert f"Its code is {request.code}." in text
    assert "moxi services approve nightly" in text
    assert "plain yes" not in text and "moxi launcher answer" not in text
    assert found.asked == [] and request.rid is None


def test_a_written_timer_whose_unit_starts_another_program_is_turned_off(
        fake, site, clock, teller):
    row = a_timer(fake)
    approve(row)
    entry = services_units.entry(row)
    fake.records[("services", "nightly")] = moxi.units.Written(
        "services", "nightly", "timer", "", moxi.units.digest(entry), tuple(row.argv),
        "2026-11-08T12:00:00Z")
    fake.programs["moxi-services-nightly.timer"] = ("/usr/bin/other",)
    a_pass()
    assert standing(row.id) is None and fake.written["nightly"].enabled is False


def test_a_program_that_cant_be_read_or_a_missing_record_is_no_change(fake, site, clock):
    row = a_timer(fake)
    approve(row)
    fake.programs["moxi-services-nightly.timer"] = "systemctl show failed"
    a_pass()
    assert standing(row.id) is not None


def test_an_adopted_timer_that_changed_is_turned_off_and_told(fake, site, clock, teller):
    fake.foreign["backup.timer"] = Unit("timer", enabled=True)
    row = add(**adopted("backup", platform="darwin", enabled=True))
    approve(row)
    fake.definitions["backup.timer"] = (("backup.timer", "TimersCalendar", "hourly"),)
    a_pass()
    assert standing(row.id) is None and fake.foreign["backup.timer"].enabled is False
    assert len(teller.mails()) == 1


@LINUX
def test_an_adopted_timer_behind_a_settings_switch_that_changed_is_turned_off(
        fake, site, clock, teller):
    fake.foreign["backup.timer"] = Unit("timer", enabled=True)
    row = add(**adopted("backup", platform="linux", enabled=True))
    moxi.config.set_value("services", state.key("backup"), value=True, by="test")
    fake.wrapped["backup.timer"] = moxi.units.Wrapped("services", state.key("backup"),
                                                      "backup")
    approve(row)
    fake.definitions["backup.timer"] = (("backup.timer", "TimersCalendar", "hourly"),)
    a_pass()
    assert standing(row.id) is None and state.key_on("backup") is False
    assert len(teller.mails()) == 1


def test_a_module_timer_written_anew_is_turned_off_and_its_daemon_left_alone(
        fake, site, clock, teller, monkeypatch):
    switches = _sched(fake, site, monkeypatch)
    timer, daemon = acts.resolve("sched/sweep"), acts.resolve("sched/relay")
    switches["relay.enabled"] = True
    fake.modules[("sched", "relay")].enabled = fake.modules[("sched", "relay")].active = True
    approve(timer)
    approve(daemon)
    _record(fake, "sched", "sweep", "a digest the approval didn't cover")
    a_pass()
    assert standing(timer.id) is None and switches["sweep.enabled"] is False
    assert standing(daemon.id) is not None and switches["relay.enabled"] is True
    assert len(teller.mails()) == 1


def test_a_held_install_ends_nothing(fake, site, clock, monkeypatch):
    _sched(fake, site, monkeypatch)
    timer = acts.resolve("sched/sweep")
    approve(timer)
    # The module's code declares a new version, and the install kept the old unit.
    site.write("moxi_sched/module.py", SCHED.replace("moxi-sched-sweep", "moxi-sched-new"))
    sys.modules.pop("moxi_sched.module", None)
    import moxi.modules

    moxi.modules.reset()
    a_pass()
    assert standing(timer.id) is not None
    assert store.read_messages() == ()


def test_a_module_daemon_that_changed_is_left_alone(fake, site, clock, monkeypatch):
    switches = _sched(fake, site, monkeypatch)
    switches["relay.enabled"] = True
    fake.modules[("sched", "relay")].enabled = fake.modules[("sched", "relay")].active = True
    approve(acts.resolve("sched/sweep"))
    daemon = acts.resolve("sched/relay")
    approve(daemon)
    site.write("moxi_sched/module.py", SCHED.replace("moxi-sched-relay", "moxi-sched-new"))
    sys.modules.pop("moxi_sched.module", None)
    import moxi.modules

    moxi.modules.reset()
    a_pass()
    assert standing(daemon.id) is not None and fake.held_refs == set()
    assert store.read_messages() == ()


@pytest.mark.parametrize("supervisor", ["systemd", "launchd", "schtasks"])
def test_an_adopted_daemon_that_changed_keeps_running_and_its_new_version_is_held(
        fake, site, clock, teller, supervisor):
    fake.supervisor = supervisor
    fake.foreign["site.service"] = Unit("daemon", enabled=True, active=True)
    row = add(**adopted("site", kind="daemon", unit="site.service", enabled=True))
    approve(row)
    fake.definitions["site.service"] = (("site.service", "ExecStart", "/usr/bin/site --new"),)
    a_pass()
    assert standing(row.id) is None
    assert fake.held_refs == {"site.service"}
    assert fake.foreign["site.service"].active is True  # the process isn't killed
    assert store.read_ledger().hold(row.id).unit == "site.service"
    text = teller.records[teller.mails()[0]].text
    assert "held back" in text
    assert ("launchd starts the version you approved again" in text) == (
        supervisor == "launchd")


def test_a_held_daemon_approved_and_enabled_is_released_and_its_approval_stands(
        fake, site, capsys, clock, agent_run):
    fake.foreign["site.service"] = Unit("daemon", enabled=True, active=True)
    row = add(**adopted("site", kind="daemon", unit="site.service", enabled=True))
    approve(row)
    fake.definitions["site.service"] = (("site.service", "ExecStart", "/usr/bin/site --new"),)
    a_pass()
    assert fake.held_refs == {"site.service"}
    approve(store.get("site"))
    assert run(capsys, "enable", "site")[0] == 0
    assert fake.held_refs == set() and store.read_ledger().holds == ()
    assert fake.foreign["site.service"].enabled is True
    a_pass()
    assert standing(row.id) is not None


def test_a_hold_that_fails_keeps_its_mark_for_the_next_run(fake, site, clock):
    fake.foreign["site.service"] = Unit("daemon", enabled=True, active=True)
    row = add(**adopted("site", kind="daemon", unit="site.service", enabled=True))
    approve(row)
    fake.definitions["site.service"] = (("site.service", "ExecStart", "/usr/bin/site --new"),)
    fake.hold_fails.add("site.service")
    a_pass()
    assert [m.mark for m in store.read_ledger().marks] == ["to hold back"]
    fake.hold_fails.clear()
    a_pass()
    assert store.read_ledger().marks == () and fake.held_refs == {"site.service"}


def test_removing_a_held_daemon_releases_it(fake, site, capsys, clock, person):
    fake.foreign["site.service"] = Unit("daemon", enabled=True, active=True)
    row = add(**adopted("site", kind="daemon", unit="site.service", enabled=True))
    approve(row)
    fake.definitions["site.service"] = (("site.service", "ExecStart", "/usr/bin/site --new"),)
    a_pass()
    assert run(capsys, "remove", "site")[0] == 0
    assert fake.held_refs == set()


# --- a yes typed at `moxi install` --------------------------------------------------------

def _install_answer(fake, row, *, yes: bool):
    """`unit-writes.json` as the core leaves it after the question about `row`'s unit,
    read back through the core's own reader."""
    import moxi.paths

    entry = services_units.entry(row)
    path = moxi.paths.core().state_dir() / "unit-writes.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"version": 1, "units": {f"services/{row.name}": {
        "kind": "timer", "text": "[Timer]\n", "digest": moxi.units.digest(entry),
        "program": list(row.argv), "at": "2026-11-08T12:00:00Z", "files": [],
        **({"person": True} if yes else {})}}}))
    fake.records[("services", row.name)] = moxi.units.written("services", row.name)


@pytest.mark.parametrize("yes", [True, False])
def test_a_yes_at_install_approves_and_a_no_does_not(fake, site, clock, yes):
    row = a_timer(fake)
    _install_answer(fake, row, yes=yes)
    read = approvals.state_of(row, store.read_ledger(), flag=True, st=state.read_one(row),
                              digest=lambda: approvals.read_digest(row))
    assert read.state == (approvals.APPROVED if yes else approvals.UNAPPROVED)
    a_pass()
    found = standing(row.id)
    if yes:
        assert found is not None and found.way == "install"
    else:
        assert found is None


def test_a_yes_at_install_is_taken_once(fake, site, capsys, clock, person):
    row = a_timer(fake)
    _install_answer(fake, row, yes=True)
    a_pass()
    assert standing(row.id).way == "install"
    assert run(capsys, "revoke", "nightly")[0] == 0
    a_pass()
    assert standing(row.id) is None


# --- landing ------------------------------------------------------------------------------

def _v5_store(store_path, extra=()):
    import moxi.store

    store_path.parent.mkdir(parents=True, exist_ok=True)
    conn = moxi.store.connect(str(store_path))
    moxi.store.migrate(conn, store.STEPS[:5])
    for name in ("nightly", *extra):
        conn.execute(
            "INSERT INTO services (name, form, kind, argv, every, enabled, platform, "
            "created, changed, changed_by) VALUES (?, 'written', 'timer', "
            "'[\"/usr/bin/x\"]', '30m', 1, ?, 'c', 'c', 'x')", (name, sys.platform))
    conn.commit()
    conn.close()


def test_landing_on_a_machine_with_rows_on_records_one_message_and_approves_nothing(
        fake, site, clock, store_path):
    _v5_store(store_path)
    fake.written["nightly"] = Unit("timer", enabled=True)
    assert lifecycle.setup() == 0
    assert len(unheard()) == 1
    assert watch.declared_name() == "approvals"
    assert store.read_ledger().approvals == ()
    assert "nightly" in store.read_told() or "services/nightly" in store.read_told()
    # A second run finds nothing new.
    assert lifecycle.setup() == 0
    assert len(store.read_messages()) == 1


def test_landing_with_no_store_and_one_timer_no_row_holds_makes_the_store(
        fake, site, clock, store_path):
    fake.armed = ("backup.timer",)
    assert not store_path.exists()
    assert lifecycle.setup() == 0
    assert store_path.exists() and len(unheard()) == 1
    assert "1 timer that no row of moxi services holds" in unheard()[0].text
    assert watch.declared_name() == "approvals"


def test_landing_with_no_store_and_only_the_systems_own_timers_makes_nothing(
        fake, site, clock, store_path):
    fake.armed = ("moxi-notes-sync.timer",)
    assert lifecycle.setup() == 0
    assert not store_path.exists()


def test_landing_with_a_supervisor_that_cant_be_read_says_so_and_goes_on(
        fake, site, clock, store_path, capsys):
    fake.armed_problem = "systemctl list-timers failed"
    assert lifecycle.setup() == 0
    assert "couldn't be read" in capsys.readouterr().err


def test_a_version_5_store_reads_with_no_message_mark_or_watch(fake, site, store_path):
    _v5_store(store_path)
    before = store_path.read_bytes()
    assert [r.name for r in store.read_rows()] == ["nightly"]
    assert "nightly" in services_units.declared()["timers"]
    assert watch.declared() == {}
    assert store.read_messages() == () and store.read_watch() is None
    assert store.read_ledger().marks == () and store.read_ledger().approvals == ()
    assert store_path.read_bytes() == before


def test_the_step_from_5_to_6_keeps_every_row(fake, site, store_path):
    _v5_store(store_path, extra=["approvals"])
    conn = sqlite3.connect(store_path)
    conn.execute("INSERT INTO services (name, form, kind, unit, enabled, platform, created,"
                 " changed, changed_by) VALUES ('site', 'adopted', 'daemon', 'site.service',"
                 " 1, 'linux', 'c', 'c', 'x')")
    conn.execute("INSERT INTO services (name, form, kind, unit, enabled, platform, created,"
                 " changed, changed_by) VALUES ('note', 'adopted', 'triggered',"
                 " 'x@failure.service', 1, 'linux', 'c', 'c', 'x')")
    conn.execute("INSERT INTO requests (id, row, digest, code, block, asked_by, asked) "
                 "VALUES ('r1', 'services/site', 'd', 'amber fox', 'b', 'claude', 't')")
    conn.execute("INSERT INTO approvals (row, digest, way, pointer, given, given_by) "
                 "VALUES ('services/nightly', 'd', 'comms', 'comms:1', 't', 'x')")
    conn.execute("INSERT INTO declines (row, digest, declined, declined_by, live) "
                 "VALUES ('services/site', 'd', 't', 'x', 1)")
    conn.commit()
    conn.close()
    before_rows = store.read_rows()
    before = store.read_ledger()
    assert store.migrate_existing() is True
    assert store.read_rows() == before_rows
    after = store.read_ledger()
    assert [(a.row, a.way, a.pointer) for a in after.approvals] == \
        [(a.row, a.way, a.pointer) for a in before.approvals]
    assert [r.id for r in after.requests] == ["r1"] and after.requests[0].asker is None
    assert after.declines == before.declines
    assert store.read_watch().name == "approvals-2"
    store.write(lambda c: store.insert_approval(c, row="services/site", digest="d",
                                                way="install", pointer=None, by="x"))


# --- the doctor ---------------------------------------------------------------------------

def test_doctor_fails_while_something_is_approved_and_the_watch_is_missing(
        fake, site, clock):
    approve(a_timer(fake))
    found = [r for r in doctor._told_rows()]
    assert [(r.name, r.state) for r in found] == [(doctor.WATCH_ROW, "fail")]
    assert "is missing" in found[0].detail
    assert (found[0].problem, found[0].fix_words, found[0].fix_command) == (
        "The approval watch is missing while something is approved, so no change is "
        "caught or reported",
        "Install services again, which puts the approval watch back; any moxi services "
        "command that changes something does so too", "moxi install services")


# --- a pointer to a yes -------------------------------------------------------------------

def test_note_puts_a_pointer_beside_a_row_and_approves_nothing(fake, site, capsys, clock,
                                                              agent_run):
    a_timer(fake)
    assert run(capsys, "note", "nightly", "--approval", "comms:42")[0] == 0
    assert standing("services/nightly") is None
    code, out, _ = run(capsys, "show", "nightly")
    assert "comms:42, put there by claude" in out and "approves nothing" in out
    code, out, _ = run(capsys, "list", "--json")
    found = {r["id"]: r for r in json.loads(out)}
    assert found["services/nightly"]["note"]["pointer"] == "comms:42"
    assert found["services/nightly"]["note"]["approves"] is False


# --- the guard ---------------------------------------------------------------------------

STOPS = {
    "sh": [
        "systemctl --user stop {sd}.timer", "systemctl --user disable --now {sd}.timer",
        "systemctl --user mask {sd}.timer", "systemctl --user kill {sd}.service",
        "systemctl --user edit {sd}.timer", "systemctl --user revert {sd}.timer",
        "systemctl --user set-property {sd}.timer CPUQuota=1%",
        "launchctl unload ~/Library/LaunchAgents/{ld}.plist",
        "launchctl bootout gui/501/{ld}", "launchctl disable gui/501/{ld}",
        "launchctl remove {ld}", "launchctl kill TERM gui/501/{ld}",
    ],
    "powershell": [
        "schtasks /delete /tn \\Moxi\\{st} /f", "schtasks /end /tn \\Moxi\\{st}",
        "schtasks /change /tn \\Moxi\\{st} /disable",
        "Disable-ScheduledTask -TaskName {st} -TaskPath \\Moxi\\",
        "Unregister-ScheduledTask -TaskName {st} -Confirm:$false",
        "Stop-ScheduledTask -TaskName {st}",
    ],
}


#: The forms the guard read before, for any timer: they reach the judge for another unit
#: too, as they did.
EARLIER = ("systemctl --user edit", "systemctl --user revert", "systemctl --user set-property",
           "schtasks /change")


def _forms(name: str, *, other: bool = False):
    stem = "backup-thing" if other else f"services-{name}"
    names = dict(sd=f"moxi-{stem}" if not other else stem,
                 ld=f"moxi.{stem.replace('-', '.', 1)}" if not other else "com.example.backup",
                 st=stem)
    return [(dialect, form.format(**names)) for dialect, forms in STOPS.items()
            for form in forms if not (other and form.startswith(EARLIER))]


@pytest.mark.parametrize("name", ["approvals", "approvals-2"])
def test_the_guard_refuses_each_raw_stop_of_the_watch(name):
    for dialect, command in _forms(name):
        assert schedule._match().search(command), command
        assert schedule.refusal(command, dialect=dialect, watch=name) == \
            schedule.WATCH_REFUSAL, command


def test_the_guard_reads_the_watchs_name_at_the_call_and_a_tagged_unit_too():
    assert schedule.refusal("systemctl --user stop moxi-home2-services-approvals.timer",
                            watch="approvals") == schedule.WATCH_REFUSAL
    # The watch is approvals-2: `approvals` is a user's row, and passes.
    assert schedule.refusal("systemctl --user stop moxi-services-approvals.timer",
                            watch="approvals-2") is None
    assert schedule.refusal("systemctl --user stop moxi-services-approvals.timer",
                            watch=False) is None


def test_the_same_forms_on_another_unit_pass_and_never_reach_the_judge():
    for dialect, command in _forms("approvals", other=True):
        assert schedule._match().search(command) is None, command
        assert schedule.refusal(command, dialect=dialect, watch="approvals") is None


def test_with_no_store_the_guard_refuses_nothing(store_path):
    assert not store_path.exists()
    assert schedule.refusal("systemctl --user stop moxi-services-approvals.timer") is None


def test_a_pass_without_its_console_script_starts_this_module_with_p(monkeypatch):
    def missing(name):
        raise FileNotFoundError(name)

    monkeypatch.setattr(moxi.paths, "script", missing)
    assert watch.argv() == [sys.executable, "-P", "-m", "moxi_services.watch"]
