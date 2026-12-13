"""The silent-timer count: awake time across short gaps only, a tick resets it, and the
doctor record of a silent timer is written and cleared."""

from __future__ import annotations

import json
from types import SimpleNamespace

from moxi.paths import Layout
from moxi.units import UnitState
from moxi_services import silence
from moxi_services.rows import ModuleRow, UserRow
from moxi_services.silence import Count, Timer

MINUTE = 60.0


def timer(last_at="2026-12-08T10:00:00Z", *, every_s=15 * MINUTE, active=True,
          log="journalctl --user -u moxi-notes-snapshot"):
    return Timer("notes/snapshot", every_s, active=active, last_at=last_at, log=log)


def passes(gaps_s, found, before=None):
    """The counts after one pass per gap in `gaps_s`, from `before`."""
    counts = dict(before or {})
    for gap in gaps_s:
        counts = silence.count(counts, found, gap_s=gap)
    return counts


def test_awake_time_adds_only_across_gaps_of_at_most_30_minutes():
    found = [timer()]
    first = silence.count({}, found, gap_s=None)
    assert first["notes/snapshot"].awake_s == 0
    counts = passes([15 * MINUTE, 30 * MINUTE], found, first)
    assert counts["notes/snapshot"].awake_s == 45 * MINUTE
    slept = passes([45 * MINUTE, 8 * 3600.0], found, counts)
    assert slept["notes/snapshot"].awake_s == 45 * MINUTE


def test_a_new_run_line_resets_the_count_and_an_off_tick_counts():
    counts = passes([None, 15 * MINUTE, 15 * MINUTE], [timer()])
    assert counts["notes/snapshot"].awake_s == 30 * MINUTE
    # The gate wrote a line for a switched-off run: its time is newer, so it is a tick.
    ticked = silence.count(counts, [timer("2026-12-08T10:30:00Z")], gap_s=15 * MINUTE)
    assert ticked["notes/snapshot"] == Count("2026-12-08T10:30:00Z", 0.0)


def test_silent_at_three_periods_and_at_least_an_hour():
    short = [timer(every_s=5 * MINUTE)]
    counts = passes([None] + [15 * MINUTE] * 3, short)
    assert counts["notes/snapshot"].awake_s == 45 * MINUTE
    assert not counts["notes/snapshot"].silent  # 3 periods, but under an hour
    counts = passes([15 * MINUTE], short, counts)
    assert counts["notes/snapshot"].silent
    hourly = [timer(every_s=3600.0)]
    counts = passes([None] + [30 * MINUTE] * 5, hourly)
    assert not counts["notes/snapshot"].silent
    counts = passes([30 * MINUTE], hourly, counts)
    assert counts["notes/snapshot"].silent


def test_a_timer_not_active_or_gone_has_no_count():
    counts = passes([None, 15 * MINUTE], [timer()])
    assert silence.count(counts, [timer(active=False)], gap_s=15 * MINUTE) == {}
    assert silence.count(counts, [], gap_s=15 * MINUTE) == {}


def test_the_record_is_written_when_silent_and_cleared_after_a_tick():
    found = [timer()]
    counts = passes([None] + [15 * MINUTE] * 4, found)
    calls = []

    def record(module, text, *, key, fix):
        calls.append(("record", module, key, text, fix))

    def clear(module, key):
        calls.append(("clear", module, key))

    silence.write_records({}, counts, found, record=record, clear=clear)
    assert len(calls) == 1
    kind, module, key, text, fix = calls[0]
    assert (kind, module, key) == ("record", "services", "silent notes/snapshot")
    assert text == "notes/snapshot has not run in 1h of awake time (it runs every 15m)"
    assert fix == "journalctl --user -u moxi-notes-snapshot"
    calls.clear()
    ticked = silence.count(counts, [timer("2026-12-08T11:00:00Z")], gap_s=15 * MINUTE)
    silence.write_records(counts, ticked, found, record=record, clear=clear)
    assert calls == [("clear", "services", "silent notes/snapshot")]
    calls.clear()
    silence.write_records(counts, {}, [], record=record, clear=clear)
    assert calls == [("clear", "services", "silent notes/snapshot")]


def test_the_record_reaches_moxi_doctor_and_its_fix_falls_back_to_show():
    found = [timer(log=None)]
    counts = passes([None] + [20 * MINUTE] * 3, found)
    silence.write_records({}, counts, found)
    records = Layout("services").state_dir() / "doctor.json"
    held = json.loads(records.read_text())
    assert held["silent notes/snapshot"]["fix"] == "moxi services show notes/snapshot"
    silence.write_records(counts, {}, [])
    assert "silent notes/snapshot" not in json.loads(records.read_text())


def test_period_of_every_and_at_schedules():
    assert silence.period_s("15m") == 15 * MINUTE
    assert silence.period_s("2h") == 7200.0
    assert silence.period_s(at=("09:00",)) == 86400.0
    assert silence.period_s(at=("09:00", "21:00")) == 12 * 3600.0
    assert silence.period_s(at=("09:00",), days=("mon", "fri")) == 4 * 86400.0
    assert silence.period_s(at=("09:00",), days=("sun",)) == 7 * 86400.0
    assert silence.period_s() is None


def st(state="active", last=None, log=None):
    return UnitState(module=None, name="x", kind="timer", backend="systemd", state=state,
                     last=last, log=log)


def user_row(name, form, platform="linux", every="10m"):
    return UserRow(name=name, form=form, kind="timer", argv=None, cwd=None, unit=None,
                   every=every, at=None, days=None, enabled=True, removing=False,
                   stopped=None, health=None, project=None, launches_session=False,
                   platform=platform, doc="", created="", changed="", changed_by="")


def test_timers_from_views_leave_out_unwrapped_adopted_and_unread_rows():
    module = ModuleRow(module="notes", name="snapshot", kind="timer", switch=None, doc="",
                       platforms=None, every="15m")
    daemon = ModuleRow(module="comms", name="daemon", kind="daemon", switch=None, doc="",
                       platforms=None)
    line = {"unit": "notes/snapshot", "at": "2026-12-08T10:00:00Z", "result": "off",
            "exit": 0, "supervisor": {"result": "success"}}
    views = [SimpleNamespace(row=module, st=st(last=line, log="journalctl")),
             SimpleNamespace(row=daemon, st=st()),
             SimpleNamespace(row=user_row("wrapped", "adopted"), st=st(state="inactive")),
             SimpleNamespace(row=user_row("mac", "adopted", platform="darwin"), st=st()),
             SimpleNamespace(row=user_row("written", "written"), st=None)]
    found = silence.timers(views)
    assert found == [Timer("notes/snapshot", 15 * MINUTE, active=True,
                           last_at="2026-12-08T10:00:00Z", log="journalctl"),
                     Timer("services/wrapped", 10 * MINUTE, active=False)]


def test_counts_round_trip_through_the_record():
    counts = {"a/b": Count("2026-12-08T10:00:00Z", 900.0, silent=True),
              "c/d": Count(None, 0.0)}
    assert silence.from_record(silence.as_record(counts)) == counts
    assert silence.from_record({"a/b": {"awake_s": "x"}, "c": 3}) == {}
    assert silence.from_record(None) == {}


def test_an_adopted_wrapped_timer_is_counted_by_its_recorded_schedule(store_path):
    from moxi_services import store

    from services_kit import add, adopted

    add(**adopted("pulse", unit="pulse.timer", every="5m", platform="linux"))
    add(**adopted("bare", unit="bare.timer", platform="linux"))
    add(**adopted("task", unit="\\Vendor\\task", every="5m", platform="win32"))
    line = {"unit": "services/pulse", "at": "2026-12-08T10:00:00Z", "result": "ok",
            "exit": 0}
    views = [SimpleNamespace(row=row, st=st(last=line if row.name == "pulse" else None,
                                            log="journalctl --user -u pulse.service"))
             for row in store.read_rows()]
    found = silence.timers(views)
    # The timer with no schedule has no period; the Windows task isn't wrapped, so it
    # has no run lines.
    assert found == [Timer("services/pulse", 5 * MINUTE, active=True,
                           last_at="2026-12-08T10:00:00Z",
                           log="journalctl --user -u pulse.service")]
    calls = []

    def record(module, text, *, key, fix):
        calls.append((module, key, text))

    counts = passes([None] + [15 * MINUTE] * 3, found)
    assert not counts["services/pulse"].silent  # 3 periods, but under an hour
    silence.write_records({}, counts, found, record=record, clear=lambda *a: None)
    assert calls == []
    later = passes([15 * MINUTE], found, counts)
    assert later["services/pulse"].silent
    silence.write_records(counts, later, found, record=record, clear=lambda *a: None)
    assert calls == [("services", "silent services/pulse",
                      "services/pulse has not run in 1h of awake time (it runs every 5m)")]
