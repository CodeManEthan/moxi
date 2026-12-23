"""services' doctor rows: the store, each user row's verdict, the project keys, and the
time they take whatever the supervisor and the health checks do."""

from __future__ import annotations

import sys
import threading
import time

import pytest

from moxi_services import alerts, awake, doctor, projects_link, state, store
from moxi_services.errors import Busy

from fake_units import Unit
from services_kit import add, adopted, written
from test_alerts import BadConfig, FakeComms
from test_approvals import a_daemon, a_timer, no_modules, run  # noqa: F401 - a fixture

PY = sys.executable


def by_name(found):
    return {row.name: row for row in found}


def test_no_store_is_ok_and_creates_nothing(fake, store_path):
    found = list(doctor.rows())
    assert [(r.name, r.state) for r in found] == [
        ("store", "ok"), ("alerts", "off"), ("schedule guard", "off")]
    assert not store_path.exists()


def test_a_store_newer_than_the_code_fails(fake, too_new):
    found = list(doctor.rows())
    assert [(r.name, r.state) for r in found] == [
        ("store", "fail"), ("alerts", "off"), ("schedule guard", "off")]
    assert "newer than" in found[0].detail and "moxi install services" in found[0].fix


def test_an_unreadable_store_fails(fake, store_path):
    store_path.parent.mkdir(parents=True, exist_ok=True)
    store_path.write_bytes(b"this is no database, not even close" * 100)
    found = list(doctor.rows())
    assert [(r.name, r.state) for r in found] == [
        ("store", "fail"), ("alerts", "off"), ("schedule guard", "off")]


def test_a_busy_store_warns(fake, monkeypatch):
    def busy(*a, **k):
        raise Busy()

    monkeypatch.setattr(store, "read_rows", busy)
    assert [(r.name, r.state) for r in doctor.rows()] == [
        ("store", "warn"), ("alerts", "off"), ("schedule guard", "off")]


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
        "moxi services remove alerts")
    assert "2 rows" in by_name(found)["store"].detail


def test_a_failing_health_check_fails_the_row(fake):
    add(**written("web", enabled=True, health=[PY, "-c", "print('503'); exit(1)"]))
    fake.written["web"] = Unit("daemon", enabled=True, active=True)
    row = by_name(doctor.rows())["services/web"]
    assert (row.state, row.detail) == ("fail", "health check failed: 503")


def test_each_armed_timer_no_row_holds_warns_with_its_register_line(fake):
    add(**adopted("held", unit="held.timer", enabled=True))
    add(**written("backup"))
    fake.armed = ("backup.timer", "held.timer", "moxi-demo-own.timer",
                  "Nightly Reports.timer")

    found = by_name(doctor.rows())

    assert "timer:held.timer" not in found and "timer:moxi-demo-own.timer" not in found
    backup = found["timer:backup.timer"]
    assert (backup.state, backup.detail, backup.fix) == (
        "warn", "backup.timer is armed, but no services row holds it",
        "moxi services add backup-2 --unit backup.timer --timer --enable")
    nightly = found["timer:Nightly Reports.timer"]
    unit = '"Nightly Reports.timer"' if sys.platform == "win32" else "'Nightly Reports.timer'"
    assert nightly.fix == (
        f"moxi services add nightly-reports --unit {unit} --timer --enable")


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


def test_a_timer_inventory_that_fails_is_one_warning_that_says_why(fake):
    fake.armed_problem = "inventory denied"
    found = list(doctor.rows())
    assert [(row.name, row.state) for row in found] == [
        ("store", "ok"), ("timer inventory", "warn"), ("alerts", "off"),
        ("schedule guard", "off")]
    assert "not all read" in found[1].detail and "inventory denied" in found[1].detail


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
    assert "moxi projects add gone" in found["project:gone"].fix


def test_projects_unreadable_warns_once(fake, monkeypatch):
    add(**written("web", project="studio"))

    def busy():
        raise Busy("projects' store stayed locked")

    monkeypatch.setattr(projects_link, "known_keys", busy)
    row = by_name(doctor.rows())["project keys"]
    assert row.state == "warn" and "stayed locked" in row.detail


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
    no_owner = doctor.alerts_row(comms=FakeComms(owner=""))
    assert no_owner.state == "warn"
    assert no_owner.fix == "moxi config set comms policy.queue_owner NAME"


def test_the_alerts_row_names_a_comms_config_that_does_not_read(fake):
    alerts_on()
    row = doctor.alerts_row(comms=BadConfig())
    assert row.state == "warn" and "comms' config can't be read" in row.detail
    assert "the file is malformed" in row.detail and row.fix == "fix comms.toml"


@pytest.mark.parametrize(("state", "fix"), [("off", doctor.RING_OFF_FIX),
                                            ("failed", doctor.RING_FAILED_FIX)])
def test_the_alerts_row_warns_on_a_ring_of_the_last_day_off_or_failed(fake, state, fix):
    alerts_on()
    ring_record(state)
    row = doctor.alerts_row(comms=FakeComms(), now=T0 + 3600)
    assert (row.state, row.fix) == ("warn", fix)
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


def test_the_doctor_warns_of_each_row_changed_since_approved(fake, no_modules, capsys):
    a_timer(fake)
    a_timer(fake, "hourly")
    assert run(capsys, "enable", "nightly", "hourly")[0] == 0
    store.write(lambda c: c.execute("UPDATE services SET every = '5m' WHERE name = 'nightly'"))
    found = {r.name: r for r in doctor.rows()}
    assert found["approval:services/nightly"].state == "warn"
    assert "approval:services/hourly" not in found
    assert doctor.APPROVALS_ROW not in found
    assert all(r.state != "fail" for r in found.values() if "approval" in r.name)
