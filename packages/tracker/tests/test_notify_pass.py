"""The pass ends an ask once, at a change later than the ask or when its hours run out,
and then tells it once through comms' teller."""

import http.client
import json
import threading
from types import SimpleNamespace

import pytest

from moxi import modules
from moxi_tracker import cli, door, keys, notify, store

HOUR_S = 3600


class Clock:
    def __init__(self, now):
        self.now = now

    def __call__(self):
        return self.now


@pytest.fixture
def clock(monkeypatch):
    held = Clock(1000.0)
    monkeypatch.setattr(cli.time, "time", held)
    return held


def report(clock, capsys, *argv, arrived=None):
    """Add one report by the command, arriving at `arrived` (the clock's time by default)."""
    before = clock.now
    if arrived is not None:
        clock.now = arrived
    assert cli.main(["add", *argv]) == 0
    clock.now = before
    return capsys.readouterr()


def ask(capsys, *argv):
    assert cli.main(["notify", "add", *argv]) == 0
    capsys.readouterr()


def ended(capsys):
    assert cli.main(["notify", "list", "--ended", "--json"]) == 0
    return json.loads(capsys.readouterr().out)


def test_a_leaving_after_the_ask_ends_it_and_tells_the_agent_once(comms, agent, clock, capsys):
    report(clock, capsys, "--at", "900", "--place", "work")
    ask(capsys, "leaves:work")
    report(clock, capsys, "--at", "1100", "--event", "leave", "--place", "work", arrived=1110)
    tell, = comms.tells
    assert tell["module"] == tell["name"] == "tracker"
    assert tell["to"] == "sample-agent"
    assert tell["key"] == ("ask", "1", "1000.0")
    assert (tell["bound_s"], tell["retry_reserved"]) == (24 * HOUR_S, True)
    assert tell["text"].startswith("tracker, ask 1: the person left work at ")
    assert "arrived" not in tell["text"]
    assert set(comms.retried) == {"tracker"}
    row, = ended(capsys)
    assert (row["ended_by"], row["change_at"], row["change_arrived"]) == ("change", 1100, 1110)
    assert row["told"] == {"state": "sent", "words": "told"}
    report(clock, capsys, "--at", "1200", "--place", "work")
    report(clock, capsys, "--at", "1300", "--event", "leave", "--place", "work")
    assert notify.run_pass() == []
    assert len(comms.tells) == 1
    assert cli.main(["notify", "list"]) == 0
    assert capsys.readouterr().out == "No asks waiting\n"


def test_a_change_from_before_the_ask_never_ends_it_however_late_it_arrives(
        comms, agent, clock, capsys):
    report(clock, capsys, "--at", "800", "--place", "work")
    ask(capsys, "leaves:work")
    report(clock, capsys, "--at", "950", "--event", "leave", "--place", "work", arrived=5000)
    assert comms.tells == []
    assert ended(capsys) == []
    assert cli.main(["notify", "list", "--json"]) == 0
    assert [row["id"] for row in json.loads(capsys.readouterr().out)] == [1]


def test_a_leaving_whose_second_fix_came_after_the_ask_ends_it(comms, agent, clock, capsys):
    assert cli.main(["place", "add", "work", "--lat", "10", "--lon", "20"]) == 0
    report(clock, capsys, "--at", "800", "--lat", "10", "--lon", "20", "--accuracy-m", "10")
    report(clock, capsys, "--at", "850", "--lat", "10", "--lon", "20", "--accuracy-m", "10")
    report(clock, capsys, "--at", "950", "--lat", "10.1", "--lon", "20", "--accuracy-m", "10")
    ask(capsys, "leaves:work")
    assert comms.tells == []
    report(clock, capsys, "--at", "1050", "--lat", "10.1", "--lon", "20", "--accuracy-m", "10")
    tell, = comms.tells
    row, = ended(capsys)
    assert (row["ended_by"], row["change_at"]) == ("change", 1050)


def test_a_change_that_arrives_late_says_so(comms, agent, clock, capsys):
    ask(capsys, "driving", "--within-hours", "6")
    report(clock, capsys, "--at", "1100", "--driving", "yes", arrived=1100 + 2 * HOUR_S)
    tell, = comms.tells
    assert tell["text"].startswith("tracker, ask 1: the person started driving at ")
    assert tell["text"].endswith("; this arrived 2h later.")


def test_hours_run_out_end_an_ask_the_timer_tells_it(comms, agent, clock, capsys):
    ask(capsys, "awake", "--within-hours", "1")
    assert notify.run_pass(now=1000 + HOUR_S - 1) == []
    told, = notify.run_pass(now=1000 + HOUR_S + 60)
    assert told.ended_by == "hours"
    tell, = comms.tells
    assert tell["text"].startswith("tracker, ask 1: no report that the person woke up had "
                                   "arrived by ")
    assert tell["text"].endswith(", when the ask ran out.")


def test_a_change_in_the_hours_that_arrives_after_they_ran_out_is_not_told(
        comms, agent, clock, capsys):
    ask(capsys, "arrives:home", "--within-hours", "1")
    report(clock, capsys, "--at", "2000", "--place", "home", arrived=1000 + HOUR_S + 10)
    tell, = comms.tells
    assert tell["text"].endswith(", when the ask ran out.")
    report(clock, capsys, "--at", "2100", "--place", "home")
    assert len(comms.tells) == 1
    row, = ended(capsys)
    assert row["ended_by"] == "hours"


def test_passes_side_by_side_end_an_ask_once(comms, agent, clock, capsys):
    ask(capsys, "driving")
    report(clock, capsys, "--at", "900", "--driving", "no")
    comms.tells.clear()
    with store.changing() as conn:
        conn.execute("INSERT INTO reports (at, arrived, sender, fields) VALUES (1100, 1100, "
                     "'by hand', '{\"driving\": true}')")
    start = threading.Barrier(4)
    results = []

    def one_pass():
        start.wait()
        results.append(notify.run_pass(now=1200))

    threads = [threading.Thread(target=one_pass) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert {tell["key"] for tell in comms.tells} == {("ask", "1", "1000.0")}
    with store.reading() as conn:
        assert conn.execute("SELECT COUNT(*) FROM asks WHERE ended IS NOT NULL").fetchone() == (1,)
    assert sum(len(told) for told in results) >= 1


def test_with_notifications_off_the_pass_does_nothing(comms, agent, settle, clock, capsys):
    ask(capsys, "driving")
    settle("notify.enabled", "false")
    report(clock, capsys, "--at", "1100", "--driving", "yes")
    assert notify.run_pass(now=1000 + 30 * HOUR_S) == []
    assert comms.tells == comms.retried == []
    with store.reading() as conn:
        assert [item.ask_id for item in notify.read(conn)] == [1]


def test_a_failed_telling_keeps_the_report_and_the_next_pass_tells(comms, agent, clock,
                                                                    monkeypatch, capsys):
    ask(capsys, "driving")
    real_tell = comms.tell

    def offline(*args, **kwargs):
        raise OSError("the record can't be written")

    monkeypatch.setattr(comms, "tell", offline)
    out = report(clock, capsys, "--at", "1100", "--driving", "yes")
    assert out.out == "Added reports 1\n"
    assert out.err == ("moxi tracker add: the report is kept, but asks were not checked: "
                       "the record can't be written\n")
    assert ended(capsys)[0]["told"] == {"state": "untold", "words": "not told yet"}
    monkeypatch.setattr(comms, "tell", real_tell)
    told, = notify.run_pass()
    assert told.ask_id == 1
    assert len(comms.tells) == 1


def test_without_comms_the_report_is_kept_and_no_ask_ends(comms, agent, clock, monkeypatch,
                                                          capsys):
    ask(capsys, "driving")
    monkeypatch.setattr(notify.modules, "load", lambda name, **kwargs: SimpleNamespace(
        state="absent", ok=False, api=None, reason=""))
    out = report(clock, capsys, "--at", "1100", "--driving", "yes")
    assert (out.out, out.err) == ("Added reports 1\n", "")
    with store.reading() as conn:
        assert [item.ask_id for item in notify.read(conn)] == [1]


@pytest.mark.parametrize("record, state, words", [
    (SimpleNamespace(state="trying", sends=(), why=""), "trying", "being told"),
    (SimpleNamespace(state="nobody", sends=(), why=""), "nobody",
     "not told: comms knows nobody named sample-agent"),
    (SimpleNamespace(state="incomplete", why="",
                     sends=(SimpleNamespace(state="refused", why="not allowed"),)),
     "refused", "not told: comms refused it: not allowed"),
    (SimpleNamespace(state="incomplete", why="",
                     sends=(SimpleNamespace(state="unsent", why="past its bound"),)),
     "unsent", "not told within 24 hours: past its bound"),
])
def test_the_ended_list_shows_how_each_telling_came_out(comms, agent, clock, capsys,
                                                        record, state, words):
    ask(capsys, "awake", "--within-hours", "1")
    comms.records[("ask", "1", "1000.0")] = record
    notify.run_pass(now=1000 + HOUR_S)
    row, = ended(capsys)
    assert row["told"] == {"state": state, "words": words}
    assert cli.main(["notify", "list", "--ended"]) == 0
    line = capsys.readouterr().out
    assert line.startswith("1  sample-agent: when the person wakes up; ran out at ")
    assert line.endswith(f"; {words}\n")


def test_an_ended_ask_is_listed_for_30_days(comms, agent, clock, capsys):
    ask(capsys, "awake", "--within-hours", "1")
    notify.run_pass(now=2 * HOUR_S)
    clock.now = 2 * HOUR_S + 30 * 86400
    assert len(ended(capsys)) == 1
    clock.now += 1
    assert ended(capsys) == []


def test_a_report_through_the_door_runs_the_pass(comms, agent, clock, capsys):
    change = keys.KeyAdd("phone", keys.facts(None), take=False)
    with store.changing() as conn:
        change.apply(conn)
    ask(capsys, "arrives:home")
    listener = door.Door(0, keys_fresh_s=0, clock=clock)
    try:
        assert listener.take_in({"at": 1100, "event": "enter", "place": "home"},
                                keys.digest(change.key)) is True
    finally:
        listener.server_close()
    tell, = comms.tells
    assert tell["text"].startswith("tracker, ask 1: the person arrived at home at ")


def test_the_door_answers_the_phone_at_once_while_a_telling_waits(comms, agent, clock, capsys):
    change = keys.KeyAdd("phone", keys.facts(None), take=False)
    with store.changing() as conn:
        change.apply(conn)
    ask(capsys, "arrives:home")
    ask(capsys, "driving")
    held, release = threading.Event(), threading.Event()
    real_tell = comms.tell

    def blocking(*args, **kwargs):
        held.set()
        assert release.wait(30)
        return real_tell(*args, **kwargs)

    comms.tell = blocking
    listener = door.Door(0, keys_fresh_s=0, clock=clock)
    serving = threading.Thread(target=listener.serve_forever, kwargs={"poll_interval": 0.01})
    serving.start()

    def call(body):
        conn = http.client.HTTPConnection("127.0.0.1", listener.port, timeout=5)
        try:
            conn.request("POST", "/", body=json.dumps(body).encode(),
                         headers={"Authorization": f"Bearer {change.key}"})
            answer = conn.getresponse()
            return answer.status, answer.read()
        finally:
            conn.close()

    try:
        assert call({"at": 1100, "event": "enter", "place": "home"}) == (200, b"[]")
        assert held.wait(10)
        assert call({"at": 1200, "driving": True}) == (200, b"[]")
        assert comms.tells == []
        with store.reading() as conn:
            assert len(store.read_reports(conn)) == 2
    finally:
        release.set()
        listener.shutdown()
        serving.join()
        listener.server_close()
    first, second = (tell["text"] for tell in comms.tells)
    assert first.startswith("tracker, ask 1: the person arrived at home at ")
    assert second.startswith("tracker, ask 2: the person started driving at ")


def test_the_timer_is_declared_behind_the_switch():
    found = modules.load("tracker")
    timer = found.timers["notify"]
    assert (timer["command"], timer["every"], timer["switch"]) == (
        "moxi-tracker-notify", "5m", "notify.enabled")


def test_the_timer_ends_and_tells_an_ask_while_no_report_comes(comms, agent, clock, capsys):
    ask(capsys, "awake", "--within-hours", "1")
    assert notify.main([]) == 0
    assert capsys.readouterr().out == ""
    clock.now = 1000 + HOUR_S
    assert notify.main([]) == 0
    assert capsys.readouterr().out == "told sample-agent of ask 1\n"
    assert len(comms.tells) == 1
    assert notify.main([]) == 0
    assert capsys.readouterr().out == ""
    assert len(comms.tells) == 1


def test_the_timer_with_notifications_off_or_no_comms_says_so(settle, monkeypatch, capsys):
    assert notify.main([]) == 0
    assert capsys.readouterr().out == ("moxi-tracker-notify: notifications are off. Turn them "
                                       f"on with {notify.ENABLE_COMMAND}\n")
    settle("notify.enabled", "true")
    monkeypatch.setattr(notify.modules, "load", lambda name, **kwargs: SimpleNamespace(
        state="absent", ok=False, api=None, reason=""))
    assert notify.main([]) == 0
    assert "comms isn't installed" in capsys.readouterr().out


def off_while_hours_pass(settle, clock, capsys, *argv, report_argv=()):
    """Ask, turn notifications off, maybe report, and turn them on again."""
    ask(capsys, *argv)
    settle("notify.enabled", "false")
    if report_argv:
        report(clock, capsys, *report_argv)
    settle("notify.enabled", "true")


def test_an_ask_more_than_a_day_past_its_hours_is_ended_and_not_told(
        comms, agent, settle, clock, capsys):
    off_while_hours_pass(settle, clock, capsys, "awake", "--within-hours", "1")
    clock.now = 1000 + HOUR_S + 25 * HOUR_S
    assert notify.run_pass(now=clock.now) == []
    assert notify.run_pass(now=clock.now + 60) == []
    assert comms.tells == []
    words = "not told: it ran out more than 24 hours before it could be told"
    row, = ended(capsys)
    assert row["ended_by"] == "hours"
    assert row["told"] == {"state": "too-old", "words": words}
    assert cli.main(["notify", "list", "--ended"]) == 0
    assert capsys.readouterr().out.endswith(f"; {words}\n")


def test_a_change_more_than_a_day_past_the_hours_is_ended_and_not_told(
        comms, agent, settle, clock, capsys):
    off_while_hours_pass(settle, clock, capsys, "driving", "--within-hours", "1",
                         report_argv=("--at", "1100", "--driving", "yes"))
    clock.now = 1000 + HOUR_S + 25 * HOUR_S
    assert notify.run_pass(now=clock.now) == []
    assert comms.tells == []
    row, = ended(capsys)
    assert (row["ended_by"], row["told"]["state"]) == ("change", "too-old")


def test_an_ask_less_than_a_day_past_its_hours_is_told_once(comms, agent, settle, clock,
                                                           capsys):
    off_while_hours_pass(settle, clock, capsys, "awake", "--within-hours", "1")
    told, = notify.run_pass(now=1000 + HOUR_S + 23 * HOUR_S)
    assert told.ended_by == "hours"
    assert notify.run_pass(now=1000 + HOUR_S + 23 * HOUR_S + 60) == []
    assert len(comms.tells) == 1


def test_a_change_while_off_is_told_when_the_switch_comes_on_in_the_hours(
        comms, agent, settle, clock, capsys):
    off_while_hours_pass(settle, clock, capsys, "driving", "--within-hours", "6",
                         report_argv=("--at", "1100", "--driving", "yes"))
    told, = notify.run_pass(now=1000 + HOUR_S)
    assert told.ended_by == "change"
    tell, = comms.tells
    assert tell["text"].startswith("tracker, ask 1: the person started driving at ")
