"""The connector's shown times follow the time settings: `status`'s last call, `log`'s
rows, a code's expiry, the grants' made and used and the doctor's last check, each
checked by exact text in a zone and clock away from the process's own, and in the
machine's zone. The `startup` tool's source line is `test_startup`'s."""

from __future__ import annotations

import datetime as dt
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from moxi_dev.testing import assert_no_raw_times, time_settings

from moxi import times
from moxi_connector import calllog, checks, cli, doctor, grants, instructions, startup

#: 2026-11-08 19:12:30 UTC: the next day, 00:42:30, in Asia/Kolkata.
AT_S = 1794165150.25
AT = calllog.stamp(AT_S)
#: Each clock's text of `AT` in Asia/Kolkata, to the minute and to the second.
KOLKATA = {"12-hour": ("2026-11-09 12:42 AM", "2026-11-09 12:42:30 AM"),
           "24-hour": ("2026-11-09 00:42", "2026-11-09 00:42:30")}


def machine_text(at_s: float, clock: str, *, show_seconds: bool = False) -> str:
    """`at_s` as `moment` shows it in the machine's zone, built here from the zone
    `moxi.times` reads, not by it."""
    shown = dt.datetime.fromtimestamp(at_s, ZoneInfo(times.read().zone_name))
    seconds = f":{shown.second:02d}" if show_seconds else ""
    if clock == "24-hour":
        return f"{shown:%Y-%m-%d %H:%M}{seconds}"
    half = "AM" if shown.hour < 12 else "PM"
    return f"{shown:%Y-%m-%d} {shown.hour % 12 or 12}:{shown.minute:02d}{seconds} {half}"


def snapshot(**changes) -> doctor.Snapshot:
    fields = dict(switch=False, port=8471, public_url="", address=None, origin=None,
                  answer=None, error=None, last_check=None, last_call=None, grants=None)
    return doctor.Snapshot(**(fields | changes))


@pytest.fixture
def status(monkeypatch, capsys, config_file):
    """`status()`: `moxi connector status`'s text with the last call at `AT`."""
    config_file("")
    call = {"at": AT, "route": "/mcp", "status": 200, "tool": "recall"}
    monkeypatch.setattr(doctor, "take", lambda **kw: snapshot(last_call=call))

    def run() -> str:
        assert cli.main(["status"]) == 0
        return capsys.readouterr().out

    return run


@pytest.mark.parametrize("clock", ["12-hour", "24-hour"])
def test_status_shows_the_last_call_in_the_setting(status, clock):
    time_settings("Asia/Kolkata", clock)
    out = status()
    assert f"last call: {KOLKATA[clock][1]} /mcp 200 recall" in out.splitlines()
    assert_no_raw_times(out, clock)


@pytest.mark.parametrize("clock", ["12-hour", "24-hour"])
def test_status_shows_the_last_call_in_the_machines_zone(status, clock):
    time_settings("machine", clock)
    out = status()
    assert f"last call: {machine_text(AT_S, clock, show_seconds=True)} /mcp" in out
    assert_no_raw_times(out, clock)


def test_log_rows_show_their_time_in_the_setting(config_file, capsys):
    time_settings("Asia/Kolkata", "12-hour")
    calllog.CallLog().write({"at": AT, "kind": "register", "client": "c1"}, durable=False,
                            collapse=None)
    assert cli.main(["log"]) == 0
    out = capsys.readouterr().out
    assert out.splitlines() == [f"{KOLKATA['12-hour'][1]} register client=c1"]
    assert_no_raw_times(out, "12-hour")
    assert cli.main(["log", "--json"]) == 0
    assert f'"at": "{AT}"' in capsys.readouterr().out


@pytest.mark.parametrize("clock, until", [("12-hour", "12:42:30 AM"),
                                          ("24-hour", "00:42:30")])
def test_a_codes_expiry_is_a_time_of_day_in_the_setting(monkeypatch, config_file, capsys,
                                                        clock, until):
    time_settings("Asia/Kolkata", clock)
    config_file("enabled = true\n")
    monkeypatch.setattr(cli, "_local_gates",
                        lambda: [("p0", SimpleNamespace(shell=lambda env: None))])
    monkeypatch.setattr(checks, "ask", lambda method, params: {
        "code": "ABCD-EFGH", "expires": AT_S, "label": "phone"})
    assert cli.main(["code", "--label", "phone"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[1] == f"It works once, until {until}, label phone."
    assert_no_raw_times(lines[1], clock)


@pytest.mark.parametrize("clock", ["12-hour", "24-hour"])
def test_grants_show_made_and_used_in_the_setting(monkeypatch, config_file, capsys, clock):
    time_settings("Asia/Kolkata", clock)
    config_file("")
    monkeypatch.setattr(cli, "_store", lambda: SimpleNamespace(view=dict, days=30))
    monkeypatch.setattr(doctor, "take", lambda **kw: snapshot())
    monkeypatch.setattr(grants, "listing", lambda data, **kw: [
        {"id": "g1", "label": "phone", "client_name": "Claude", "client": "c1",
         "made": AT_S, "used": None, "state": "live", "stale": False}])
    assert cli.main(["grants"]) == 0
    out = capsys.readouterr().out
    assert (f"g1  phone  client Claude  made {KOLKATA[clock][0]}  used never  live  "
            "sign-in  app -  identity -" in out.splitlines())
    assert_no_raw_times(out, clock)


@pytest.mark.parametrize("arrangement", ["set", "default"])
def test_status_instruction_modified_is_shown_in_the_setting(arrangement):
    import io

    if arrangement == "set":
        time_settings("Asia/Kolkata", "12-hour")
        expected = KOLKATA["12-hour"][0]
    else:
        expected = machine_text(AT_S, times.read().clock)
    out = io.StringIO()
    modified = dt.datetime.fromtimestamp(AT_S, dt.UTC).isoformat()
    cli._print_instruction_status(
        [{"target": "alpha", "active": {"version": "v1", "modified": modified,
                                        "chars": 42}, "pending": None}], out)
    assert (f"instructions alpha active: version v1; modified {expected}; 42 chars"
            in out.getvalue().splitlines())
    assert_no_raw_times(out.getvalue(), times.read().clock)


@pytest.mark.parametrize("arrangement", ["set", "default"])
def test_proposed_instruction_modified_is_shown_in_the_setting(monkeypatch, arrangement):
    import io

    if arrangement == "set":
        time_settings("Asia/Kolkata", "12-hour")
        expected = KOLKATA["12-hour"][0]
    else:
        expected = machine_text(AT_S, times.read().clock)
    snap = instructions.Snapshot("body", "v1", dt.datetime.fromtimestamp(AT_S, dt.UTC), 4)
    monkeypatch.setattr(instructions, "propose", lambda path, identifier=None: snap)
    monkeypatch.setattr(cli, "_instruction_event", lambda *a, **kw: None)
    out = io.StringIO()
    assert cli._instructions_propose(SimpleNamespace(file="x", identifier=None), out) == 0
    assert f"modified {expected}, 4 characters" in out.getvalue().splitlines()
    assert_no_raw_times(out.getvalue(), times.read().clock)


@pytest.mark.parametrize("arrangement", ["set", "default"])
def test_startup_instruction_modified_is_shown_in_the_setting(arrangement):
    if arrangement == "set":
        time_settings("Asia/Kolkata", "12-hour")
        expected = KOLKATA["12-hour"][0]
    else:
        expected = machine_text(AT_S, times.read().clock)
    snap = instructions.Snapshot("body", "v1", dt.datetime.fromtimestamp(AT_S, dt.UTC), 4)
    assert startup._instruction_metadata(snap) == f"Version: v1; modified: {expected}"
    assert_no_raw_times(startup._instruction_metadata(snap), times.read().clock)


@pytest.mark.parametrize("zone", ["Asia/Kolkata", "machine"])
def test_the_doctors_last_check_is_shown_in_the_setting(zone):
    time_settings(zone, "12-hour")
    at = KOLKATA["12-hour"][0] if zone != "machine" else machine_text(AT_S, "12-hour")
    assert doctor.check_line({"at": AT, "passed": True}) == (
        f"The last check, at {at}, passed.")
    failed = doctor.check_line({"at": AT, "passed": False, "failed": "prm"})
    assert failed == f"The last check, at {at}, failed at its prm step."
    assert_no_raw_times(failed, "12-hour")
