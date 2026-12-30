"""services' doctor rows: the store, each user row's verdict, the project keys, and the
time they take whatever the supervisor and the health checks do."""

from __future__ import annotations

import sys
import threading
import time
from types import SimpleNamespace

import pytest

from moxi_services import alerts, awake, doctor, projects_link, state, store
from moxi.terminal import pasted_line
from moxi_services.errors import Busy, UpgradeRefused

from fake_units import Unit
from services_kit import add, adopted, written
from test_alerts import BadConfig, FakeComms
from test_approvals import a_daemon, a_timer, no_modules, run  # noqa: F401 - a fixture

PY = sys.executable


def by_name(found):
    return {row.name: row for row in found}


def parts(row):
    """A row's sentence and its fix in parts."""
    return row.problem, row.fix_words, row.fix_command


NOT_CHECKED = ", so its rows were not checked"


def test_no_store_is_ok_and_creates_nothing(fake, store_path):
    found = list(doctor.rows())
    assert [(r.name, r.state) for r in found] == [
        ("store", "ok"), ("alerts", "off"), ("schedule guard", "off")]
    assert not store_path.exists()


def test_a_store_newer_than_the_code_fails(fake, too_new):
    found = list(doctor.rows())
    assert [(r.name, r.state) for r in found] == [
        ("store", "fail"), ("alerts", "off"), ("schedule guard", "off")]
    assert "newer than" in found[0].detail
    # The fix is the error's own text, so it stays whole beside the sentence.
    assert found[0].fix == "upgrade it with `moxi install services`"
    assert parts(found[0]) == (
        "The services list was written by a newer version of services, so this one "
        "cannot read it", None, None)


def test_an_unreadable_store_fails(fake, store_path):
    store_path.parent.mkdir(parents=True, exist_ok=True)
    store_path.write_bytes(b"this is no database, not even close" * 100)
    found = list(doctor.rows())
    assert [(r.name, r.state) for r in found] == [
        ("store", "fail"), ("alerts", "off"), ("schedule guard", "off")]
    assert parts(found[0]) == (
        "The services list could not be read" + NOT_CHECKED, None, None)


def test_a_store_whose_upgrade_was_refused_fails_with_the_refusals_own_text(
        fake, monkeypatch):
    import moxi.store

    refusal = moxi.store.StoreUpgradeRefused(
        "services.db", 3, 4, SimpleNamespace(kind="loose", root=None), None)

    def refused(*a, **k):
        raise UpgradeRefused(refusal)

    monkeypatch.setattr(store, "read_rows", refused)
    row = next(iter(doctor.rows()))
    assert (row.name, row.state, row.detail, row.fix) == (
        "store", "fail", str(refusal), str(refusal))
    assert parts(row) == (
        "Moxi refused to upgrade the services list" + NOT_CHECKED, None, None)


def test_a_busy_store_warns(fake, monkeypatch):
    def busy(*a, **k):
        raise Busy()

    monkeypatch.setattr(store, "read_rows", busy)
    found = list(doctor.rows())
    assert [(r.name, r.state) for r in found] == [
        ("store", "warn"), ("alerts", "off"), ("schedule guard", "off")]
    assert found[0].fix == "try again in a moment"
    assert parts(found[0]) == (
        "Another process kept the services list locked" + NOT_CHECKED, None, None)


def test_each_user_row_is_its_verdict(fake):
    add(**written("web", enabled=True))
    add(**written("api", enabled=True))
    fake.written["web"] = Unit("daemon", enabled=True, active=True)
    found = by_name(doctor.rows())
    assert found["store"].state == "ok" and "2 rows" in found["store"].detail
    assert found["services/web"].state == "ok"
    api = found["services/api"]
    assert (api.state, api.detail, api.fix) == (
        "fail", "its unit is missing", "moxi services enable api")
    # The remedy is the verdict's own, as the list and the page show it.
    assert parts(api) == (
        "This daemon is on, but its unit is missing from the system, so it does not run",
        None, None)
    assert all(row.module == "services" for row in found.values())


def test_a_stored_row_named_as_services_own_timer_warns_in_place_of_its_verdict(fake):
    add(**written("alerts", kind="timer", every="1h", enabled=True))
    add(**written("web", enabled=True))
    fake.written["web"] = Unit("daemon", enabled=True, active=True)
    found = list(doctor.rows())
    named = [row.name for row in found]
    assert named.count("services/alerts") == 1 and "services/web" in named
    hidden = by_name(found)["services/alerts"]
    assert (hidden.state, hidden.detail, hidden.fix) == (
        "warn", "a stored row named alerts is hidden by services' own timer services/alerts",
        "Remove the row you added. Run: moxi services remove alerts")
    assert parts(hidden) == (
        "A row you added has the name of one of services' own units, so it never shows",
        "Remove the row you added", "moxi services remove alerts")
    assert "2 rows" in by_name(found)["store"].detail


@pytest.mark.parametrize(("kind", "cause", "state_", "sentence"), [
    ("daemon", "removing", "warn", "The removal of this daemon was started and never finished"),
    ("timer", "unknown", "warn",
     "Services could not read this timer's state, so it is not known whether it runs"),
    ("timer", "missing", "fail",
     "This timer is on, but its unit is missing from the system, so it does not run"),
    ("daemon", "missing", "warn", "This daemon's unit is missing from the system"),
    ("timer", "not-wrapped", "warn",
     "This adopted timer lost the wrapper services gave it, so its runs are neither held "
     "nor recorded"),
    ("daemon", "stopped", "warn",
     "This daemon was stopped by hand and has not been started again"),
    ("daemon", "not-running", "fail", "This daemon is on, but it is not running"),
    ("daemon", "no-login", "warn",
     "This daemon runs now, but it will not start at the next login"),
    ("daemon", "running-off", "warn",
     "This daemon is off, but it still runs until the next login"),
    ("daemon", "login-off", "warn",
     "This daemon is off, but it is still set to start at login"),
    ("timer", "armed-off", "warn",
     "This timer is off, but its schedule is still armed, so it keeps running"),
    ("timer", "not-armed", "fail",
     "This timer is on, but its schedule is not armed, so it never runs"),
    ("timer", "schedule-failed", "fail", "This timer's schedule failed, so it does not run"),
    ("timer", "paused", "fail",
     "This timer's pause record could not be read, so it is not known whether it is paused"),
    ("timer", "paused", "warn",
     "This timer is kept off by a pause that ends only when someone resumes it"),
    ("timer", "last-run", "warn", "The last run of this timer failed"),
    ("triggered", "last-run", "warn", "The last run of this service failed"),
    ("daemon", "health", "fail", "This daemon is running, but its health check fails"),
    ("daemon", "health", "warn",
     "This daemon is running, but its health check gives a warning"),
    # A cause this code doesn't know still gets a sentence, never None.
    ("daemon", "a-new-cause", "warn", "This daemon is not as it should be"),
    ("timer", None, "fail", "This timer does not work as it should"),
])
def test_each_verdict_cause_has_its_sentence(kind, cause, state_, sentence):
    from moxi_services.verdict import Verdict

    found = doctor._verdict_problem(SimpleNamespace(kind=kind),
                                    Verdict(state_, "a reason", cause=cause))
    assert found == sentence


def test_every_cause_a_verdict_can_warn_or_fail_with_has_a_sentence():
    from moxi_services import verdict

    silent = {"elsewhere", "no-supervisor", "switched-off", "not-here", "listening", "idle",
              "running", "off", "armed"}
    assert set(doctor._VERDICT_PROBLEMS) == set(verdict.CAUSES) - silent


def test_a_failing_health_check_fails_the_row(fake):
    add(**written("web", enabled=True, health=[PY, "-c", "print('503'); exit(1)"]))
    fake.written["web"] = Unit("daemon", enabled=True, active=True)
    row = by_name(doctor.rows())["services/web"]
    assert (row.state, row.detail) == ("fail", "health check failed: 503")
    assert row.problem == "This daemon is running, but its health check fails"


def test_each_armed_timer_no_row_holds_warns_with_its_register_line(fake):
    add(**adopted("held", unit="held.timer", enabled=True))
    add(**written("backup"))
    fake.armed = ("backup.timer", "held.timer", "moxi-demo-own.timer",
                  "Nightly Reports.timer")

    found = by_name(doctor.rows())

    assert "timer:held.timer" not in found and "timer:moxi-demo-own.timer" not in found
    backup = found["timer:backup.timer"]
    problem = "A timer is armed on this account that the services list does not hold"
    command = "moxi services add backup-2 --unit backup.timer --timer --enable"
    assert (backup.state, backup.detail) == (
        "warn", "backup.timer is armed, but no services row holds it")
    assert parts(backup) == (
        problem, "Add it to the services list as backup-2, which leaves it on", command)
    assert backup.fix == f"{backup.fix_words}. Run: {command}"
    nightly = found["timer:Nightly Reports.timer"]
    # The unit's name is one word of the command, quoted for this system's shell.
    assert parts(nightly) == (
        problem, "Add it to the services list as nightly-reports, which leaves it on",
        pasted_line(["moxi", "services", "add", "nightly-reports", "--unit",
                     "Nightly Reports.timer", "--timer", "--enable"]))
    assert "'Nightly Reports.timer'" in nightly.fix_command


def test_an_armed_task_scheduler_path_no_row_holds_warns_with_its_register_line(fake):
    fake.supervisor = "schtasks"
    fake.armed = ("\\Jobs\\Nightly",)
    found = by_name(doctor.rows())
    row = found["timer:\\Jobs\\Nightly"]
    problem = "A timer is armed on this account that the services list does not hold"
    assert (row.state, row.detail) == (
        "warn", "\\Jobs\\Nightly is armed, but no services row holds it")
    assert parts(row) == (
        problem, "Add it to the services list as jobs-nightly, which leaves it on",
        pasted_line(["moxi", "services", "add", "jobs-nightly", "--unit",
                     "\\Jobs\\Nightly", "--timer", "--enable"]))
    assert row.fix == f"{row.fix_words}. Run: {row.fix_command}"


def test_windows_matches_a_rows_task_ref_without_case(fake):
    add(**adopted("held", unit="\\Jobs\\Nightly", enabled=True, platform="win32"))
    fake.supervisor = "schtasks"
    fake.armed = ("\\jobs\\nightly",)
    assert "timer:\\jobs\\nightly" not in by_name(doctor.rows())


def test_a_timer_inventory_that_does_not_answer_is_one_warning(fake, monkeypatch):
    stuck = threading.Event()
    monkeypatch.setattr(fake, "armed_timers", lambda: stuck.wait(30))
    monkeypatch.setattr(doctor, "STATUS_SECONDS", 0.2)
    began = time.monotonic()
    found = list(doctor.rows())
    took = time.monotonic() - began
    stuck.set()
    assert took < 2 and not [row for row in found if row.name.startswith("timer:")]
    unread = by_name(found)["timer inventory"]
    assert unread.state == "warn" and "timed out after 0.2 s" in unread.detail
    assert parts(unread) == (
        "The read of this account's armed timers timed out, so one that no row holds "
        "may be missing", None, None)
    assert unread.fix is None


def test_a_timer_inventory_that_fails_is_one_warning_that_says_why(fake):
    fake.armed_problem = "inventory denied"
    found = list(doctor.rows())
    assert [(row.name, row.state) for row in found] == [
        ("store", "ok"), ("timer inventory", "warn"), ("alerts", "off"),
        ("schedule guard", "off")]
    assert "not all read" in found[1].detail and "inventory denied" in found[1].detail
    assert parts(found[1]) == (
        "Some of this account's armed timers could not be read, so one that no row holds "
        "may be missing", None, None)
    assert found[1].fix is None


def test_a_timer_inventory_read_in_part_keeps_the_timers_it_found(fake):
    fake.armed = ("backup.timer",)
    fake.armed_problem = "broken.plist cannot be read"
    found = by_name(doctor.rows())
    assert found["timer:backup.timer"].state == "warn"
    assert "broken.plist" in found["timer inventory"].detail


def test_a_timer_inventory_read_in_full_with_nothing_to_tell_adds_no_row(fake):
    assert [row.name for row in doctor.rows()] == ["store", "alerts", "schedule guard"]


def test_the_limits_fit_inside_the_doctors():
    assert doctor.STATUS_SECONDS + state.HEALTH_SECONDS <= 8


def test_a_status_call_that_never_returns_leaves_every_row_unknown(fake, monkeypatch):
    for name in ("a", "b", "c"):
        add(**written(name, enabled=True, health=[PY, "-c", "pass"]))
    stuck = threading.Event()
    monkeypatch.setattr(fake, "status", lambda *a, **k: stuck.wait(30) and [])
    monkeypatch.setattr(doctor, "STATUS_SECONDS", 0.3)
    ran = []
    monkeypatch.setattr(state, "run_health", lambda argv: ran.append(argv) or ("ok", ""))
    began = time.monotonic()
    found = by_name(doctor.rows())
    took = time.monotonic() - began
    stuck.set()
    assert took < 2
    for name in ("a", "b", "c"):
        row = found[f"services/{name}"]
        assert (row.state, row.detail) == (
            "warn", "unknown: the supervisor did not answer in 0.3 s")
        assert parts(row) == (
            "Services could not read this daemon's state, so it is not known whether it "
            "runs", None, None)
    assert ran == []


def test_wedged_health_commands_run_at_once_each_under_its_limit(fake, monkeypatch):
    monkeypatch.setattr(state, "HEALTH_SECONDS", 1)
    names = [f"d{i}" for i in range(12)]
    for name in names:
        add(**written(name, enabled=True, health=[PY, "-c", "import time; time.sleep(60)"]))
        fake.written[name] = Unit("daemon", enabled=True, active=True)
    began = time.monotonic()
    found = by_name(doctor.rows())
    took = time.monotonic() - began
    assert took < 6, took  # twelve one-second checks, side by side
    for name in names:
        row = found[f"services/{name}"]
        assert row.state == "fail" and "did not finish in 1 s" in row.detail
        assert row.problem == "This daemon is running, but its health check fails"


# --- project keys -----------------------------------------------------------------------

def test_project_keys_are_off_while_projects_is_absent(fake, monkeypatch):
    add(**written("web", project="studio"))
    add(**written("api", project="studio"))
    monkeypatch.setattr(projects_link, "known_keys", lambda: None)
    monkeypatch.setattr(projects_link, "absent", lambda: True)
    row = by_name(doctor.rows())["project:studio"]
    assert (row.state, row.detail) == ("off", "projects is not installed; api, web keep "
                                              "the key")
    assert row.needs == "projects"


def test_project_keys_of_a_projects_that_wont_load_need_nothing(fake, monkeypatch):
    add(**written("web", project="studio"))
    monkeypatch.setattr(projects_link, "known_keys", lambda: None)
    monkeypatch.setattr(projects_link, "absent", lambda: False)
    row = by_name(doctor.rows())["project:studio"]
    assert row.state == "off" and row.needs is None


def test_projects_is_absent_when_its_package_cant_be_imported(monkeypatch):
    import moxi.modules

    assert not projects_link.absent()  # the workspace installs projects
    monkeypatch.setitem(sys.modules, "moxi_projects", None)
    moxi.modules.reset()
    try:
        assert projects_link.absent()
    finally:
        monkeypatch.undo()
        moxi.modules.reset()


def test_a_key_projects_does_not_have_warns(fake, monkeypatch):
    add(**written("web", project="Studio"))
    add(**written("api", project="gone"))
    monkeypatch.setattr(projects_link, "known_keys", lambda: frozenset({"studio"}))
    found = by_name(doctor.rows())
    assert "project:Studio" not in found
    assert found["project:gone"].state == "warn"
    # The folder is the person's to fill in, so the remedy is words with no command.
    assert parts(found["project:gone"]) == (
        "A services row names a project that projects does not have",
        "Add it with moxi projects add gone --root DIR, giving the project's folder, or "
        "remove those rows and add them again without --project", None)
    assert found["project:gone"].fix == found["project:gone"].fix_words


def test_a_key_two_rows_name_projects_does_not_have_warns_as_some(fake, monkeypatch):
    add(**written("web", project="gone"))
    add(**written("api", project="gone"))
    monkeypatch.setattr(projects_link, "known_keys", lambda: frozenset({"studio"}))
    row = by_name(doctor.rows())["project:gone"]
    assert row.state == "warn"
    assert row.problem == "Some services rows name a project that projects does not have"


def test_projects_unreadable_warns_once(fake, monkeypatch):
    add(**written("web", project="studio"))

    def busy():
        raise Busy("projects' store stayed locked")

    monkeypatch.setattr(projects_link, "known_keys", busy)
    row = by_name(doctor.rows())["project keys"]
    assert row.state == "warn" and "stayed locked" in row.detail
    assert row.fix == "try again in a moment"
    assert parts(row) == (
        "Projects could not be read, so the rows' project keys were not checked",
        None, None)


def test_rows_with_no_project_add_no_project_row(fake):
    add(**written("web"))
    assert not [r for r in doctor.rows() if r.name.startswith("project")]


@pytest.mark.parametrize("state_", ["ok", "warn", "fail", "off"])
def test_every_row_state_is_one_the_doctor_reads(state_):
    from moxi.doctor import STATES

    assert state_ in STATES


# --- the alert pass's row ----------------------------------------------------------------

T0 = 1_796_000_000.0
DAY = 24 * 3600.0
NOBODY_TOLD = ", so nobody is told of a failing check"


def alerts_on():
    import moxi.config

    moxi.config.set_value("services", "alerts.enabled", value=True, by="test")


def ring_record(state, *, at=T0, why="no chat address is recorded"):
    alerts.write_record(alerts.Record(at=alerts.iso(at), ring=awake.Ring(
        state, alerts.iso(at), why)))


def test_the_alerts_row_is_off_while_its_switch_is(fake):
    row = doctor.alerts_row(comms=FakeComms())
    assert (row.name, row.state) == ("alerts", "off")
    assert row.fix == "moxi config set services alerts.enabled true"


def test_the_alerts_row_warns_without_comms_or_a_queue_owner(fake):
    alerts_on()
    absent = doctor.alerts_row(comms=None)
    assert absent.state == "warn" and "comms is absent" in absent.detail
    assert parts(absent) == (
        "Alerts are on, but comms is not installed" + NOBODY_TOLD, "Install comms",
        "moxi install comms")
    assert absent.fix == "Install comms. Run: moxi install comms"
    no_owner = doctor.alerts_row(comms=FakeComms(owner=""))
    assert no_owner.state == "warn"
    # The name is the person's to fill in, so the remedy is words with no command.
    assert parts(no_owner) == (
        "Alerts are on, but comms has no queue owner" + NOBODY_TOLD,
        "Name the queue owner: moxi config set comms policy.queue_owner NAME", None)
    assert no_owner.fix == no_owner.fix_words


def test_the_alerts_row_says_when_the_queue_owner_cant_be_read(fake):
    class Unread(FakeComms):
        def queue_owner(self):
            raise OSError("the store is gone")

    alerts_on()
    row = doctor.alerts_row(comms=Unread())
    assert (row.state, row.detail) == (
        "warn", "alerts are on and comms' queue owner can't be read: the store is gone")
    assert parts(row) == (
        "Alerts are on, but comms' queue owner could not be read" + NOBODY_TOLD,
        "Name the queue owner: moxi config set comms policy.queue_owner NAME", None)


def test_the_alerts_row_names_a_comms_config_that_does_not_read(fake):
    alerts_on()
    row = doctor.alerts_row(comms=BadConfig())
    assert row.state == "warn" and "comms' config can't be read" in row.detail
    assert "the file is malformed" in row.detail and row.fix == "fix comms.toml"
    # The fix is the config error's own, so it stays whole beside the sentence.
    assert parts(row) == (
        "Alerts are on, but comms' settings could not be read" + NOBODY_TOLD, None, None)


def test_the_alerts_row_warns_when_services_settings_dont_read(fake, monkeypatch):
    import moxi.config

    def unread(*a, **k):
        raise moxi.config.ConfigError("services.toml", "alerts.enabled",
                                      "the file is malformed", "fix services.toml")

    monkeypatch.setattr(moxi.config, "load", unread)
    row = doctor.alerts_row(comms=FakeComms())
    assert (row.state, row.fix) == ("warn", "fix services.toml")
    assert parts(row) == (
        "Services' settings could not be read, so it is not known whether alerts are on",
        None, None)


@pytest.mark.parametrize(("state", "want"), [
    ("off", ("Ringing the operator's chat is off, so an alert nobody read waits in the "
             "comms mail",
             "Open a Claude chat with the Moxi connector so its startup records the "
             "address, or turn ringing on with moxi config set comms connector.ring_chat "
             "true", None)),
    ("failed", ("The last ring of the operator's chat failed",
                "Check the connector's ring in comms' checks; the next alert pass rings "
                "again", "moxi doctor comms"))])
def test_the_alerts_row_warns_on_a_ring_of_the_last_day_off_or_failed(fake, state, want):
    alerts_on()
    ring_record(state)
    row = doctor.alerts_row(comms=FakeComms(), now=T0 + 3600)
    assert row.state == "warn" and parts(row) == want
    assert want[1] == (doctor.RING_OFF_FIX if state == "off" else doctor.RING_FAILED_FIX)
    assert row.fix == (want[1] if want[2] is None else f"{want[1]}. Run: {want[2]}")
    assert "no chat address is recorded" in row.detail
    assert doctor.alerts_row(comms=FakeComms(), now=T0 + DAY + 60).state == "ok"


def test_the_alerts_row_counts_the_last_days_alerts_by_reader(fake):
    alerts_on()
    readers = {}
    for n, (reader, age) in enumerate([("owner", 60), ("owner", 120), ("operator", 60),
                                       ("pending", 30), ("nobody", 2 * DAY)]):
        key = ("doctor", "box-1", f"d{n}", "try-1")
        readers[key] = awake.Reader(key, alerts.iso(T0 - age), reader)
    alerts.write_record(alerts.Record(at=alerts.iso(T0), readers=readers,
                                      ring=awake.Ring("rung", alerts.iso(T0))))
    row = doctor.alerts_row(comms=FakeComms(), now=T0)
    assert row.state == "ok"
    assert row.detail == ("on; 4 alerts in the last day, by reader: 2 owner, 1 operator, "
                          "1 pending")
    alerts.path().unlink()
    assert doctor.alerts_row(comms=FakeComms(), now=T0).detail == (
        "on; no alert in the last day")


def test_the_alerts_row_warns_on_a_record_that_does_not_read(fake):
    alerts_on()
    alerts.path().parent.mkdir(parents=True, exist_ok=True)
    alerts.path().write_text("{not json", encoding="utf-8")
    row = doctor.alerts_row(comms=FakeComms())
    assert row.state == "warn" and "starts its counts again" in row.detail
    assert parts(row) == (
        "The alert pass's record could not be read, so the next pass starts its counts "
        "again", "Run an alert pass now, which writes the record again",
        "moxi services alerts")


# --- approvals --------------------------------------------------------------------------

def test_the_doctor_counts_rows_running_without_approval_and_names_the_first_few(
        fake, no_modules):
    for n in range(5):
        a_daemon(fake, f"web{n}", on=True)
    a_daemon(fake, "idle")
    found = [r for r in doctor.rows() if r.name == doctor.APPROVALS_ROW]
    assert len(found) == 1 and found[0].state == "warn"
    assert found[0].detail == ("5 rows run without approval: services/web0, services/web1, "
                               "services/web2, and 2 more")
    assert parts(found[0]) == (
        "Some timers or daemons run without the operator's approval",
        "Approve each one at the operator's own terminal: the first with this command, "
        "the others the same way with their own ids", "moxi services approve services/web0")


def test_one_row_running_without_approval_has_its_own_words(fake, no_modules):
    a_daemon(fake, "web", on=True)
    found = [r for r in doctor.rows() if r.name == doctor.APPROVALS_ROW]
    assert [r.detail for r in found] == ["1 row runs without approval: services/web"]
    assert parts(found[0]) == (
        "A timer or daemon runs without the operator's approval",
        "Approve it at the operator's own terminal", "moxi services approve services/web")


def test_the_doctor_warns_of_each_row_changed_since_approved(fake, no_modules, capsys):
    a_timer(fake)
    a_timer(fake, "hourly")
    assert run(capsys, "enable", "nightly", "hourly")[0] == 0
    store.write(lambda c: c.execute("UPDATE services SET every = '5m' WHERE name = 'nightly'"))
    found = {r.name: r for r in doctor.rows()}
    assert found["approval:services/nightly"].state == "warn"
    assert parts(found["approval:services/nightly"]) == (
        "A timer or daemon was changed after the operator approved it",
        "Look at it as it is now; if the change is wanted, approve it with moxi services "
        "approve services/nightly", "moxi services show services/nightly")
    assert "approval:services/hourly" not in found
    assert doctor.APPROVALS_ROW not in found
    assert all(r.state != "fail" for r in found.values() if "approval" in r.name)
