"""Every time services shows follows the core's time settings: the CLI's lines, the
verdicts' reasons, a schedule's times and the page's day, in a zone and clock opposite to
the process's own, by exact text and by `assert_no_raw_times`."""

from __future__ import annotations

import calendar
import io
import sys
import time
from types import SimpleNamespace

import pytest
from moxi_dev.testing import assert_no_raw_times, time_settings

import moxi.times
from moxi.units import UnitState
from moxi_services import cli, pagehandlers, rows, store
from moxi_services.errors import Usage
from moxi_services.verdict import judge

from fake_units import Unit
from services_kit import add, written

PY = sys.executable
AT = 1_794_146_589.0  # 2026-11-08T14:03:09Z; 19:33:09 in Asia/Kolkata
ISO = "2026-11-08T14:03:09Z"
#: The moment and the clock time of `AT` in Asia/Kolkata, by clock.
SHOWN = {"12-hour": ("2026-11-08 7:33 PM", "7:33:09 PM"),
         "24-hour": ("2026-11-08 19:33", "19:33:09")}
#: A schedule of 09:00 and 17:30 in each clock.
SCHEDULE = {"12-hour": "9:00 AM, 5:30 PM", "24-hour": "09:00, 17:30"}

CLOCKS = pytest.mark.parametrize("clock", ["12-hour", "24-hour"])


@pytest.fixture
def no_modules(monkeypatch):
    """No installed module declares a daemon or timer."""
    monkeypatch.setattr(rows, "module_rows", lambda modules=None: ([], []))


@pytest.fixture
def elsewhere(monkeypatch):
    """Times are shown in a zone other than the machine's own."""
    monkeypatch.setattr(moxi.times, "in_machine_zone", lambda: False)


def run(capsys, *argv):
    code = cli.main(list(argv))
    out, err = capsys.readouterr()
    for text in (out, err):
        assert_no_raw_times(text, moxi.times.read().clock)
    return code, out, err


def said(out: str) -> dict[str, str]:
    """`show`'s labelled lines, by label."""
    return {line.split(None, 1)[0]: line.split(None, 1)[1].strip()
            for line in out.splitlines()[1:] if line.startswith("  ")
            and not line.startswith("    ") and len(line.split(None, 1)) == 2}


@CLOCKS
def test_list_says_since_when_a_daemon_runs(fake, no_modules, capsys, clock):
    time_settings("Asia/Kolkata", clock)
    add(**written("web", enabled=True))
    fake.written["web"] = Unit("daemon", enabled=True, active=True, since=AT)
    code, out, _ = run(capsys, "list")
    assert code == 0
    [line] = [line for line in out.splitlines() if line.startswith("services/web")]
    assert line.endswith(f"since {SHOWN[clock][0]}")


@CLOCKS
def test_a_failed_last_run_and_the_runs_are_shown_in_the_zone_and_clock(
        fake, no_modules, capsys, monkeypatch, clock, elsewhere):
    time_settings("Asia/Kolkata", clock)
    monkeypatch.setattr(store, "now", lambda: ISO)
    monkeypatch.setattr(store, "clock", lambda: calendar.timegm(
        time.strptime(ISO, "%Y-%m-%dT%H:%M:%SZ")))
    add(**written("job", kind="timer", at=["09:00", "17:30"], days=["mon", "fri"],
                  enabled=True))
    fake.written["job"] = Unit("timer", enabled=True, runs=[
        {"unit": "services/job", "at": ISO, "seconds": 1.0, "result": "ran", "exit": 1}])
    moment = SHOWN[clock][0]
    code, out, _ = run(capsys, "show", "job")
    assert code == 0
    lines = said(out)
    assert lines["verdict"] == f"warn: last run failed (exit 1 at {moment})"
    assert lines["schedule"] == f"at {SCHEDULE[clock]} machine time on mon, fri"
    assert lines["added"] == f"{moment} on {store.get('job').platform}"
    assert f"    {moment}  ran  exit 1  1.0 s" in out.splitlines()
    code, out, _ = run(capsys, "list")
    [line] = [line for line in out.splitlines() if line.startswith("services/job")]
    assert line.endswith(f"last run exit 1 at {moment}")


@CLOCKS
def test_show_says_when_a_daemon_was_stopped_by_hand(fake, no_modules, capsys, clock):
    time_settings("Asia/Kolkata", clock)
    add(**written("web", enabled=True))
    store.write(lambda conn: store.set_stopped(conn, "web", ISO, by="test"))
    fake.written["web"] = Unit("daemon", enabled=True)
    code, out, _ = run(capsys, "show", "web")
    assert code == 0
    assert said(out)["stopped"] == f"by hand at {SHOWN[clock][0]}"


@CLOCKS
def test_a_stop_by_hand_is_a_reason_in_the_zone_and_clock(clock):
    time_settings("Asia/Kolkata", clock)
    add(**written("web", enabled=True))
    row = store.write(lambda conn: store.set_stopped(conn, "web", ISO, by="test"))
    found = judge(row, UnitState("services", "web", "daemon", "systemd", "inactive",
                                 enabled=True), is_enabled=True, booted=AT - 60)
    assert (found.state, found.reason) == ("warn", f"stopped by hand at {SHOWN[clock][0]}")
    assert_no_raw_times(found.reason, clock)
    module_stop = judge(rows.ModuleRow(module="notes", name="sync", kind="daemon", switch=None,
                                      doc="", platforms=None),
                        UnitState("notes", "sync", "daemon", "systemd", "inactive",
                                  enabled=True),
                        is_enabled=True, booted=AT - 60, module_stop=ISO)
    assert module_stop.reason == f"stopped by hand at {SHOWN[clock][0]}"


@CLOCKS
def test_watch_lines_carry_the_clock_to_the_second(monkeypatch, clock):
    time_settings("Asia/Kolkata", clock)
    monkeypatch.setattr(cli.time, "time", lambda: AT)
    out = io.StringIO()
    cli._watch_line(out, as_json=False, ident="services/web", view=None)
    assert out.getvalue() == f"{SHOWN[clock][1]}  services/web  gone\n"
    assert_no_raw_times(out.getvalue(), clock)


@CLOCKS
def test_at_takes_a_time_of_day_in_either_clock(fake, capsys, clock):
    time_settings("Asia/Kolkata", clock)
    code, _, err = run(capsys, "add", "job", "--timer", "--at", "5:30 PM, 9:00, 7:05am", "--",
                       PY, "-c", "pass")
    assert code == 0, err
    assert store.get("job").at == ("17:30", "09:00", "07:05")


@CLOCKS
def test_a_time_that_isnt_one_is_refused_in_the_clock(fake, capsys, clock, elsewhere):
    time_settings("Asia/Kolkata", clock)
    code, _, err = run(capsys, "add", "job", "--timer", "--at", "noon", "--", PY, "-c",
                       "pass")
    assert code == 2
    first, second = SCHEDULE[clock].split(", ")
    assert (f"--at ['noon']: give one or more times of day, separated by commas, such as "
            f"{first} or {second} in machine time") in err
    with pytest.raises(Usage):
        rows.schedule_at(["5:30:10 PM"])


def test_a_schedule_says_machine_time_only_when_the_zones_differ(monkeypatch):
    time_settings("Asia/Kolkata", "12-hour")
    row = SimpleNamespace(every=None, at=("09:00", "17:30"), days=None)
    monkeypatch.setattr(moxi.times, "in_machine_zone", lambda: True)
    assert rows.schedule_text(row) == "at 9:00 AM, 5:30 PM"
    monkeypatch.setattr(moxi.times, "in_machine_zone", lambda: False)
    assert rows.schedule_text(row) == "at 9:00 AM, 5:30 PM machine time"
    assert rows.schedule_text(SimpleNamespace(every="5m", at=None, days=None)) == "every 5m"


def test_the_page_counts_todays_runs_by_the_shown_zones_day(monkeypatch):
    time_settings("Asia/Kolkata", "12-hour")
    # 20:00Z on Nov 8 is Nov 9 in Kolkata, from 18:30Z on.
    monkeypatch.setattr(pagehandlers.time, "time", lambda: AT + 6 * 3600)
    lines = [{"at": "2026-11-08T18:00:00Z", "result": "ran", "exit": 0},
             {"at": "2026-11-08T18:45:00Z", "result": "ran", "exit": 1},
             {"at": "2026-11-08T19:30:00Z", "result": "ran", "exit": 0}]
    assert pagehandlers.count_today(lines) == {"runs": 2, "failed": 1, "more": False}


def test_the_rows_value_says_whether_times_are_in_the_machines_zone(fake, no_modules,
                                                                     monkeypatch):
    time_settings("Asia/Kolkata", "12-hour")
    monkeypatch.setattr(moxi.times, "in_machine_zone", lambda: False)
    assert pagehandlers.gather()["in_machine_zone"] is False
    monkeypatch.setattr(moxi.times, "in_machine_zone", lambda: True)
    assert pagehandlers.gather()["in_machine_zone"] is True
