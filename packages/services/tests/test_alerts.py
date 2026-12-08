"""The alert pass: episodes (confirmed on two passes in a row, told once, reminded daily,
cleared on two clear passes) and their record."""

from __future__ import annotations

import json

import pytest

from moxi_services import alerts, silence
from moxi_services.alerts import Episode, Failing, Record

MINUTE = 60.0
DAY = 24 * 3600.0
T0 = 1_796_000_000.0  # a fixed clock


def failing(name="notes snapshot", detail="origin did not answer", module="notes"):
    return Failing(module, name, detail, fix="moxi notes push")


def run(episodes, rows, now, gap_s, *, told=True):
    """One pass's fold; with `told`, the owed lines are marked told as a send took them."""
    after, owed = alerts.fold(episodes, rows, now=now, gap_s=gap_s)
    if told:
        after = alerts.mark_told(after, owed, now=now)
    return after, owed


# --- episodes ----------------------------------------------------------------------------

def test_a_row_is_told_on_its_second_failing_pass_and_then_not_again():
    episodes, owed = run({}, [failing()], T0, None)
    assert owed == []
    episodes, owed = run(episodes, [failing()], T0 + 15 * MINUTE, 15 * MINUTE)
    assert [(o.section, o.row, o.detail, o.fix) for o in owed] == [
        ("new", ("notes", "notes snapshot"), "origin did not answer", "moxi notes push")]
    assert episodes[("notes", "notes snapshot")].told == alerts.iso(T0 + 15 * MINUTE)
    episodes, owed = run(episodes, [failing(detail="other words")], T0 + 30 * MINUTE,
                         15 * MINUTE)
    assert owed == []


def test_two_failing_passes_across_a_sleep_are_no_confirmation():
    episodes, _ = run({}, [failing()], T0, None)
    episodes, owed = run(episodes, [failing()], T0 + 45 * MINUTE, 45 * MINUTE)
    assert owed == []
    assert episodes[("notes", "notes snapshot")].since == alerts.iso(T0 + 45 * MINUTE)
    _, owed = run(episodes, [failing()], T0 + 60 * MINUTE, 15 * MINUTE)
    assert [o.section for o in owed] == ["new"]


def test_a_row_seen_as_a_fact_is_told_on_sight():
    _, owed = run({}, [Failing("services", "alerts pass", "exit 1", on_sight=True)], T0,
                  None)
    assert [(o.section, o.row) for o in owed] == [("new", ("services", "alerts pass"))]


def test_a_told_row_still_failing_is_reminded_once_a_day_in_one_message():
    rows = [failing(), failing("loadout hook", module="loadout")]
    episodes, _ = run({}, rows, T0, None)
    episodes, owed = run(episodes, rows, T0 + 15 * MINUTE, 15 * MINUTE)
    assert len(owed) == 2
    now = T0 + 15 * MINUTE
    for _ in range(95):
        now += 15 * MINUTE
        episodes, owed = run(episodes, rows, now, 15 * MINUTE)
        assert owed == []
    now += 15 * MINUTE
    episodes, owed = run(episodes, rows, now, 15 * MINUTE)
    assert [(o.section, o.due) for o in owed] == [("reminder", 1), ("reminder", 1)]
    _, owed = run(episodes, rows, now + DAY, 15 * MINUTE)
    assert [(o.section, o.due) for o in owed] == [("reminder", 2), ("reminder", 2)]


def test_a_told_row_clear_in_two_passes_gets_one_cleared_line():
    episodes, _ = run({}, [failing()], T0, None)
    episodes, _ = run(episodes, [failing()], T0 + 15 * MINUTE, 15 * MINUTE)
    episodes, owed = run(episodes, [], T0 + 30 * MINUTE, 15 * MINUTE)
    assert owed == []
    episodes, owed = run(episodes, [], T0 + 45 * MINUTE, 15 * MINUTE)
    assert [(o.section, o.row) for o in owed] == [("cleared", ("notes", "notes snapshot"))]
    assert episodes == {}
    _, owed = run(episodes, [], T0 + 60 * MINUTE, 15 * MINUTE)
    assert owed == []


def test_a_flapping_told_row_stays_in_one_episode_with_no_line():
    episodes, _ = run({}, [failing()], T0, None)
    episodes, _ = run(episodes, [failing()], T0 + 15 * MINUTE, 15 * MINUTE)
    since = episodes[("notes", "notes snapshot")].since
    now = T0 + 15 * MINUTE
    for rows in ([], [failing()], [], [failing()]):
        now += 15 * MINUTE
        episodes, owed = run(episodes, rows, now, 15 * MINUTE)
        assert owed == []
    assert episodes[("notes", "notes snapshot")].since == since


def test_a_row_that_stops_failing_before_it_was_told_is_dropped_with_no_line():
    episodes, _ = run({}, [failing()], T0, None)
    episodes, owed = run(episodes, [], T0 + 15 * MINUTE, 15 * MINUTE)
    assert owed == [] and episodes == {}


def test_lines_not_marked_told_are_owed_again_with_the_same_entries():
    episodes, _ = run({}, [failing()], T0, None)
    episodes, first = run(episodes, [failing()], T0 + 15 * MINUTE, 15 * MINUTE, told=False)
    _, again = run(episodes, [failing()], T0 + 30 * MINUTE, 15 * MINUTE, told=False)
    assert [o.entry for o in again] == [o.entry for o in first]


# --- the record --------------------------------------------------------------------------

def test_the_record_round_trips_and_a_missing_one_is_empty():
    assert alerts.read_record() == Record()
    episode = Episode("notes", "notes snapshot", since=alerts.iso(T0), streak=3,
                      told=alerts.iso(T0 + 900), reminded=1, detail="d", fix="f")
    record = Record(at=alerts.iso(T0 + 1800), episodes={episode.row: episode},
                    silent={"notes/snapshot": silence.Count("2026-12-08T10:00:00Z", 60.0)},
                    tries={"abc": 2})
    alerts.write_record(record)
    assert alerts.read_record() == record
    assert alerts.gap_s(record, T0 + 2700) == 900


@pytest.mark.parametrize("body", ["[]", '{"v": 99, "episodes": []}', "not json",
                                  '{"v": 1, "episodes": [{"module": "m"}]}'])
def test_a_record_that_does_not_read_raises(body):
    alerts.path().parent.mkdir(parents=True, exist_ok=True)
    alerts.path().write_text(body, encoding="utf-8")
    with pytest.raises((ValueError, KeyError, TypeError)):
        alerts.read_record()


def test_the_record_is_alerts_json_beside_its_lock():
    assert alerts.path().name == "alerts.json"
    assert alerts.lock_path().parent == alerts.path().parent
    alerts.write_record(Record(at=alerts.iso(T0)))
    assert json.loads(alerts.path().read_text(encoding="utf-8"))["v"] == alerts.VERSION
