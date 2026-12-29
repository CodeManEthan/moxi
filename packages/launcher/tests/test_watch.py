"""The launcher's watch against a fake run record, tick stamp, teller, cache, turns and
usage: each queue-stop reading and their order, one tell per stop and one clear line, who
hears it, a broken config read through the settings copied last, the timer declared with
no switch, the cold-lead alert once per spell, only for a round's lead with work out, and
the unknown-model tell once per launch and model, with the watch on or off, and the
context-safety tell once per launch, session and rise to whoever leads the launch."""

from __future__ import annotations

import contextlib
import importlib
import json
import os
import re
import sqlite3
import subprocess
import sys
import time
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from moxi import config, files, modules, proc, units
from moxi.paths import Layout
from moxi.terminal import pasted_line

from moxi_launcher import (
    catalog,
    doctor,
    keepwarm,
    live,
    module,
    outside,
    queue_store,
    store,
    tick,
    tick_stamp,
    waits,
    watch,
)

#: The time every pass here runs at.
NOW = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc).timestamp()
SID = "5f6e7d8c-9b0a-4c1d-8e2f-3a4b5c6d7e8f"


def at(minutes_ago: float) -> str:
    return watch.iso(NOW - minutes_ago * 60)


def run_line(minutes_ago: float, result: str = "ran", exit_code: int = 0) -> dict:
    return {"unit": "launcher/queue", "at": at(minutes_ago), "seconds": 1.0,
            "result": result, "exit": exit_code}


def write_runs(*lines: dict) -> None:
    runs = Layout("launcher").state_dir() / "runs.jsonl"
    for line in lines:
        files.append_record(runs, line)


def write_stamp(minutes_ago: float) -> None:
    files.atomic_write(tick.stamp_path(), json.dumps(
        {"at": at(minutes_ago), "outcome": "ticked", "enabled": True}))


def every_minute(first: int, last: int = 0, result: str = "ran",
                 exit_code: int = 0) -> list[dict]:
    """A run line a minute, from `first` minutes ago to `last`."""
    return [run_line(m, result, exit_code) for m in range(first, last - 1, -1)]


@contextlib.contextmanager
def held_lock(path):
    """The lock at `path` held by another process for the block."""
    holder = subprocess.Popen(
        [sys.executable, "-c", "import sys; from moxi import files\n"
         "with files.lock(sys.argv[1], timeout_s=0):\n"
         "    print('held', flush=True); sys.stdin.read()", str(path)],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        assert holder.stdout.readline().strip() == "held"
        yield
    finally:
        holder.stdin.close()
        holder.wait(timeout=30)


def turn_on(**more) -> None:
    config.set_value("launcher", "watch.enabled", value=True, by="test")
    for key, value in more.items():
        config.set_value("launcher", f"watch.{key}", value, by="test")


class Said:
    def __init__(self, key, state="sent"):
        self.key, self.state = tuple(key), state

    def lines(self):
        return (f"told {' / '.join(self.key)}",)


class FakeTeller:
    def __init__(self):
        self.tells, self.operators, self.retried = [], [], []
        self._keys = set()

    def tell(self, module_name, name, key, to, text, **options):
        key = tuple(key)
        if key in self._keys:
            return Said(key)
        self._keys.add(key)
        self.tells.append(SimpleNamespace(module=module_name, name=name, key=tuple(key),
                                          to=list(to), text=text, options=options))
        return Said(key)

    def told_records(self, module_name, *, key=None, prefix=None):
        return tuple(Said(kept) for kept in self._keys if kept == tuple(key))

    def retry_told(self, module_name, prefix=None, recheck=None):
        self.retried.append(tuple(prefix or ()))
        return ()

    def tell_operator(self, module_name, name, key, text, ring_line, *, ring=True):
        key = tuple(key)
        if key in self._keys:
            return SimpleNamespace(copy_state="sent", ring_state="rung" if ring else "off")
        self._keys.add(key)
        self.operators.append(SimpleNamespace(
            module=module_name, name=name, key=tuple(key), text=text,
            ring_line=ring_line, ring=ring))
        return SimpleNamespace(copy_state="sent", ring_state="rung" if ring else "off")


def teller(level=watch.HEADS_UP_INTERFACE):
    return watch.Comms(FakeTeller(), level)


def queue_pass(comms, *, now=NOW, dry_run=False, **kw):
    return watch.run(dry_run=dry_run, now=now, comms=comms, rounds_api=None, **kw)


# -- the timer ---------------------------------------------------------------------------


def test_the_watch_timer_is_declared_at_run_time_with_no_switch():
    assert module.UNITS_FROM == "moxi_launcher.watch:declared"
    assert watch.declared()["timers"]["watch"] == {
        "command": "moxi-launcher-watch", "every": "5m",
        "doc": "tell when the queue stops, a round's lead goes cold with work out, "
               "keep-warm can't read a session's cache, or a launch runs on a model "
               "usage can't price",
        "title": "Launcher watch",
        "purpose": "Tells someone when the run queue stops, a round's lead goes cold "
                   "with work out, keep-warm can't read a session, or a launch's model "
                   "can't be priced."}
    found = units.declarations("launcher")
    assert dict(found.timers["watch"]) == watch.declared()["timers"]["watch"]
    assert "switch" not in found.timers["watch"] and not found.rejected
    assert found.timers["queue"]["switch"] == "queue.enabled"
    assert units.switched_timers("launcher", "watch.enabled") == []
    assert units.switched_timers("launcher", "queue.enabled") == ["queue"]


def test_each_help_of_the_watch_names_its_four_checks(capsys):
    from moxi_launcher import cli

    for call in (lambda: watch.main(["--help"]), lambda: cli.main(["watch", "--help"])):
        with pytest.raises(SystemExit) as ended:
            call()
        assert ended.value.code == 0
        said = " ".join(capsys.readouterr().out.split())
        assert "the queue has stopped" in said and "cold with work out" in said
        assert "keep-warm can't read" in said and "a model usage can't price" in said


def test_its_console_script_and_stores_are_declared():
    from importlib import metadata

    scripts = {e.name: e.value for e in metadata.entry_points(group="console_scripts")}
    assert scripts["moxi-launcher-watch"] == "moxi_launcher.watch:main"
    assert module.STORES["watch"]["path"] == "watch.json"
    assert module.STORES["queue-tick"]["path"] == "queue-tick.json"
    assert all(module.STORES[s]["private"] and module.STORES[s]["rebuildable"]
               for s in ("watch", "queue-tick"))


def test_it_declares_rounds_as_an_optional_link_with_its_words():
    assert module.OPTIONAL["rounds"].startswith("Round leads for the cold-lead alert")


def test_the_settings_ship_off_with_their_defaults():
    found = watch.read_settings()
    assert found == watch.Settings(enabled=False, queue_stop_minutes=10,
                                   queue_failed_runs=3, cold_notice_minutes=10,
                                   queue_stop_to=())


def test_restart_runs_the_outside_check_with_watch_enabled_off(monkeypatch):
    launch()
    config.set_value("launcher", "relaunch.stuck", value="restart", by="test")
    seen = []
    monkeypatch.setattr(outside, "watch_runs",
                        lambda conn, **options: seen.append(options) or ())
    found = watch.run(now=NOW, comms=None, cache=None, rounds_api=None)
    assert not found.leads_checked and len(seen) == 1
    assert seen[0]["current"]["relaunch.stuck"] == "restart"


@pytest.mark.parametrize("gone, word", [(True, "job-gone"), (False, "overdue")])
def test_the_restart_check_ends_and_tells_a_dead_or_overdue_outside_run(gone, word):
    launch()
    conn = store.connect()
    try:
        run = store.insert_run(
            conn, kind="relaunch", mode="outside", request_id="r1", session_id=SID,
            by=store.LAUNCHER, handoff_path="/work/h.md", slot="3", job="slots:outside",
            at=at(20))
        comms = teller(watch.OPERATOR_INTERFACE)
        slots_api = SimpleNamespace(job=lambda name: None if gone else object())
        changed = outside.watch_runs(
            conn, cache=None, comms=comms.api, slots_api=slots_api, sessions=None,
            current={"relaunch.stuck": "restart", "relaunch.fallback": ""}, now=NOW)
        ended = store.get_run(conn, run.run_id)
    finally:
        conn.close()
    assert changed == (run.run_id,)
    assert (ended.outcome, ended.word) == ("error", word)
    assert [item.key for item in comms.api.operators] == [("error", run.run_id)]


def test_the_job_and_watch_cannot_both_tell_one_outside_run():
    launch()
    conn = store.connect()
    try:
        run = store.insert_run(
            conn, kind="relaunch", mode="outside", request_id="r1", session_id=SID,
            by=store.LAUNCHER, slot="3", job="slots:outside", at=at(20))
        store.end_run(conn, run.run_id, "error", word="job-gone", at=at(19))
        comms = teller(watch.OPERATOR_INTERFACE)
        assert outside.watch_runs(
            conn, cache=None, comms=comms.api,
            slots_api=SimpleNamespace(job=lambda name: None), sessions=None,
            current={"relaunch.stuck": "restart", "relaunch.fallback": ""},
            now=NOW) == ()
    finally:
        conn.close()
    assert comms.api.operators == []


def test_the_watch_picks_up_an_outside_notice_interrupted_between_copies(monkeypatch):
    launch()
    comms = teller(watch.OPERATOR_INTERFACE).api
    tell_operator = comms.tell_operator

    def interrupted(*args, **kwargs):
        raise KeyboardInterrupt

    monkeypatch.setattr(comms, "tell_operator", interrupted)
    options = {"cache": None, "comms": comms, "sessions": None, "now": NOW,
               "slots_api": SimpleNamespace(job=lambda name: None),
               "current": {"relaunch.stuck": "restart", "relaunch.fallback": "lead"}}
    conn = store.connect()
    try:
        run = store.insert_run(
            conn, kind="relaunch", mode="outside", request_id="r1", session_id=SID,
            by=store.LAUNCHER, slot="3", job="slots:outside", at=at(20))
        with pytest.raises(KeyboardInterrupt):
            outside.watch_runs(conn, **options)
        assert store.get_run(conn, run.run_id).outcome == "error"
        monkeypatch.setattr(comms, "tell_operator", tell_operator)
        assert outside.watch_runs(conn, **options) == ()
        assert outside.watch_runs(conn, **options) == ()
    finally:
        conn.close()
    assert [item.key for item in comms.tells] == [("error", run.run_id, "agents")]
    assert [item.key for item in comms.operators] == [("error", run.run_id)]


def test_the_restart_check_evaluates_a_held_outside_run(monkeypatch):
    launch()
    conn = store.connect()
    try:
        run = store.insert_run(
            conn, kind="relaunch", mode="outside", request_id="r1", session_id=SID,
            by=store.LAUNCHER, slot="3", job="slots:outside", at=at(20))
        store.end_run(conn, run.run_id, "held", word="person", at=at(19))
        seen = []
        monkeypatch.setattr(outside, "restart",
                            lambda opened, row, session_id, **options:
                            seen.append((row.request_id, session_id)) or None)
        outside.watch_runs(
            conn, cache=None, comms=None,
            slots_api=SimpleNamespace(job=lambda name: object()), sessions=None,
            current={"relaunch.stuck": "restart", "relaunch.fallback": ""},
            now=NOW)
    finally:
        conn.close()
    assert seen == [("r1", SID)]


def test_a_number_outside_its_bounds_is_read_as_the_nearer_end():
    found = watch.settings_of({"watch.queue_stop_minutes": 1, "watch.queue_failed_runs": 99,
                               "watch.cold_notice_minutes": -5})
    assert (found.queue_stop_minutes, found.queue_failed_runs,
            found.cold_notice_minutes) == (3, 60, 0)


# -- the readings ------------------------------------------------------------------------


def read(lines, stamp_minutes_ago=0.5, *, seen_on=True, stop_minutes=10, failed_runs=3,
         config_broken=False):
    stamp = None if stamp_minutes_ago is None else {"at": at(stamp_minutes_ago)}
    return watch.stop_reading(lines, stamp, now=NOW, stop_minutes=stop_minutes,
                              failed_runs=failed_runs, seen_on=seen_on,
                              config_broken=config_broken)


def test_current_run_lines_and_stamp_read_no_stop():
    assert read(every_minute(30)) is None


def test_no_run_line_at_all_reads_no_stop():
    assert read([]) is None


def test_no_tick_finished_within_the_bound_reads_no_tick():
    found = read(every_minute(60, 15), stamp_minutes_ago=15)
    assert found.code == watch.NO_TICK
    assert "no tick has finished since" in found.words and "hung" in found.words
    assert found.anchor == at(15)


def test_failed_ticks_in_a_row_read_failing_with_the_newest_result():
    lines = every_minute(30, 3) + [run_line(2, "ran", 1), run_line(1, "not-started", 127),
                                   run_line(0, "ran", 1)]
    found = read(lines)
    assert found.code == watch.FAILING
    assert found.words == "the queue's last 3 ticks failed (ran, exit 1)"
    assert found.anchor == at(3) and found.at == at(2)


def test_fewer_failed_ticks_than_the_setting_read_no_stop():
    lines = every_minute(30, 2) + [run_line(1, "ran", 1), run_line(0, "ran", 1)]
    assert read(lines) is None


def test_unreadable_config_ticks_read_failing_with_the_config_words():
    lines = every_minute(30, 3) + [run_line(m, "unreadable", 3) for m in (2, 1, 0)]
    found = read(lines)
    assert found.code == watch.FAILING
    assert found.words == ("the queue's last 3 ticks couldn't read the launcher's config; "
                           "fix the file (moxi doctor launcher names the error)")


def test_ticks_that_run_while_the_config_fails_its_read_read_failing():
    lines = every_minute(30)
    found = read(lines, config_broken=True)
    assert found.code == watch.FAILING
    assert found.words == ("the queue's ticks can't read the launcher's config, so they "
                           "launch nothing; fix the file (moxi doctor launcher names the "
                           "error)")
    assert found.at == at(0) and found.anchor == at(1)
    assert read(lines) is None
    assert read(every_minute(30, 1) + [run_line(0, "off")], config_broken=True).code \
        == watch.SWITCHED_OFF


def test_ticks_that_run_but_never_take_the_lock_read_lock_held():
    found = read(every_minute(30), stamp_minutes_ago=25)
    assert found.code == watch.LOCK_HELD
    assert "none has taken its lock" in found.words and found.anchor == at(25)


def test_with_no_stamp_ticks_that_run_read_no_stop():
    assert read(every_minute(30), stamp_minutes_ago=None) is None


def test_switched_off_after_an_on_spell_reads_switched_off():
    lines = every_minute(30, 6) + every_minute(5, 0, "off")
    found = read(lines, stamp_minutes_ago=6)
    assert found.code == watch.SWITCHED_OFF
    assert found.at == at(5) and found.anchor == at(6)
    assert "switched off (queue.enabled)" in found.words


def test_off_with_no_ran_line_ever_seen_reads_no_stop():
    assert read(every_minute(30, 0, "off"), stamp_minutes_ago=None, seen_on=False) is None


def test_a_stale_stamp_under_off_lines_reads_switched_off_not_lock_held():
    """Reading 4 holds where 1 doesn't, even with the stamp past the bound: reading 3
    needs a newest line that ran."""
    lines = every_minute(60, 30) + every_minute(29, 0, "off")
    assert read(lines, stamp_minutes_ago=30).code == watch.SWITCHED_OFF


def test_a_stale_record_of_failed_lines_reads_no_tick_first():
    lines = [run_line(m, "unreadable", 3) for m in (40, 39, 38)]
    assert read(lines).code == watch.NO_TICK


# -- a pass: the queue stop --------------------------------------------------------------


def test_a_stop_is_told_once_and_its_end_once():
    turn_on()
    write_runs(*every_minute(60, 20))
    comms = teller()
    first = queue_pass(comms)
    assert first.reading.code == watch.NO_TICK and first.stop.told
    [told] = comms.api.tells
    assert told.module == "launcher" and told.name == "console"
    assert told.key == ("queue-stop", "no-tick", at(20))
    assert told.options["to_queue_owner"] is True and told.to == []
    assert told.text.startswith("launcher: the queue has stopped: no tick has finished")
    assert told.text.endswith("Jobs waiting: 0. Check: moxi launcher queue list")
    queue_pass(comms, now=NOW + 300)
    assert len(comms.api.tells) == 1
    write_runs(*[{**run_line(0), "at": watch.iso(NOW + 540)}])
    write_stamp(-9)
    cleared = queue_pass(comms, now=NOW + 600)
    assert cleared.reading is None and cleared.stop is None
    assert len(comms.api.tells) == 2
    clear = comms.api.tells[1]
    assert clear.key == ("queue-runs", "no-tick", at(20))
    assert clear.text.startswith("launcher: the queue runs again (stopped ")
    queue_pass(comms, now=NOW + 660)
    assert len(comms.api.tells) == 2


def test_a_stop_that_changes_reading_stays_the_one_told():
    turn_on()
    write_runs(*every_minute(30, 6))
    write_stamp(6)
    comms = teller()
    assert queue_pass(comms, now=NOW - 300).reading is None
    write_runs(*every_minute(5, 0, "off"))
    assert queue_pass(comms).reading.code == watch.SWITCHED_OFF
    write_runs(*[{**run_line(0), "at": watch.iso(NOW + 60 * m), "result": "unreadable",
                  "exit": 3} for m in (1, 2, 3)])
    found = queue_pass(comms, now=NOW + 200)
    assert found.reading.code == watch.FAILING
    assert [t.key[1] for t in comms.api.tells] == ["switched-off"]


def test_the_stop_goes_to_each_queue_stop_to_name_beside_the_owner():
    turn_on(queue_stop_to=["fleet-lead", "fleet-lead", "ops"])
    write_runs(*every_minute(60, 20))
    comms = teller()
    queue_pass(comms)
    [told] = comms.api.tells
    assert told.to == ["fleet-lead", "ops"] and told.options["to_queue_owner"] is True


@pytest.mark.skipif(not modules.available("comms"), reason="comms is not installed")
def test_comms_tells_a_name_that_is_both_owner_and_named_once():
    config.set_value("comms", "policy.queue_owner", "fleet-helper", by="test")
    turn_on(queue_stop_to=["fleet-lead", "fleet-helper"])
    write_runs(*every_minute(60, 20))
    said = []
    found = watch.run(dry_run=True, now=NOW, rounds_api=None, say=said.append)
    assert found.reading.code == watch.NO_TICK
    to = [line.split(":")[0].strip() for line in said if line.startswith("  to ")]
    assert sorted(to) == ["to fleet-helper", "to fleet-lead"]


def test_with_no_owner_route_the_stop_goes_to_the_named_alone():
    turn_on(queue_stop_to=["fleet-lead"])
    write_runs(*every_minute(60, 20))
    comms = teller(watch.TELLER_INTERFACE)
    queue_pass(comms)
    [told] = comms.api.tells
    assert told.to == ["fleet-lead"] and "to_queue_owner" not in told.options


def test_the_stop_names_the_jobs_waiting():
    turn_on()
    conn = store.connect()
    conn.close()
    assert watch.waiting_jobs() == 0
    assert watch.stop_text(watch.Reading("no-tick", "w", at(1), at(1)), None).endswith(
        "Jobs waiting: can't be read. Check: moxi launcher queue list")


def test_a_pass_with_both_checks_off_copies_its_settings_and_tells_nothing():
    config.set_value("launcher", "watch.queue_stop", value=False, by="test")
    write_runs(*every_minute(60, 20))
    comms = teller()
    found = queue_pass(comms)
    assert not found.enabled and comms.api.tells == []
    assert watch.read_record().settings == watch.Settings(queue_stop=False)


def test_a_pass_never_takes_the_queue_s_lock():
    turn_on()
    write_runs(*every_minute(60, 20))
    comms = teller()
    with held_lock(tick.lock_path()):
        found = queue_pass(comms)
    assert found.stop.told and len(comms.api.tells) == 1


def test_a_pass_while_another_holds_the_watch_lock_is_refused():
    turn_on()
    with held_lock(watch.lock_path()), pytest.raises(watch.WatchBusy):
        queue_pass(teller())


def test_a_dry_run_writes_and_sends_nothing():
    turn_on(queue_stop_to=["fleet-lead"])
    write_runs(*every_minute(60, 20))
    comms = teller(watch.TELLER_INTERFACE)
    said = []
    found = queue_pass(comms, dry_run=True, say=said.append)
    assert found.reading.code == watch.NO_TICK and comms.api.tells == []
    assert any(line.startswith("would tell") for line in said)
    assert not watch.path().exists()


def test_the_json_form_names_the_queue_and_cold_fields():
    turn_on()
    write_runs(*every_minute(60, 20))
    data = queue_pass(teller()).data()
    assert data["queue"] == {"reading": "no-tick", "at": watch.iso(NOW - 1199),
                             "told": True}
    assert data["cold"] == []
    assert data["cold_failed"] is None


def test_moxi_launcher_watch_json_prints_the_pass(capsys):
    from moxi_launcher import cli

    assert cli.main(["watch", "--dry-run", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["enabled"] is True and set(data) >= {"queue", "cold"}
    assert data["queue_checked"] is True and data["leads_checked"] is False
    assert set(data["queue"]) == {"reading", "at", "told"}


def test_without_comms_a_stop_is_said_and_kept_as_told():
    turn_on()
    write_runs(*every_minute(60, 20))
    said = []
    found = queue_pass(None, say=said.append)
    assert found.stop.told
    assert any("comms is not available" in line for line in said)


# -- the stamp's count, watch.queue_stop and who hears -----------------------------------


def failed_stamp(passes, *, minutes_ago=0.5, since=3.0, launched=0, step="marks",
                 words="the marks can't be swept"):
    return {"at": at(minutes_ago), "outcome": "raised", "enabled": True,
            "failed_passes": passes, "step": step, "words": words, "launched": 0,
            "launched_in_row": launched, "since": at(since)}


def write_failed_stamp(passes, **kw) -> None:
    files.atomic_write(tick.stamp_path(), json.dumps(failed_stamp(passes, **kw)))


def read_stamped(stamp, lines=None, **kw):
    return watch.stop_reading(every_minute(30) if lines is None else lines, stamp,
                              now=NOW, stop_minutes=10, failed_runs=3, seen_on=True, **kw)


def test_ticks_whose_stamp_counts_failed_passes_read_failing_at_the_step():
    found = read_stamped(failed_stamp(3))
    assert found.code == watch.FAILING and not found.going
    assert found.words == ("the queue's last 3 ticks failed at marks: the marks can't be "
                           "swept")
    assert found.at == found.anchor == at(3)
    assert watch.stop_text(found, 2).startswith(
        "launcher: the queue has stopped: the queue's last 3 ticks failed at marks: ")
    assert read_stamped(failed_stamp(2)) is None
    assert read_stamped({**failed_stamp(5), "outcome": "ticked"}) is None


def test_failed_ticks_that_still_launch_say_the_rest_goes_on():
    found = read_stamped(failed_stamp(4, launched=2))
    assert found.code == watch.FAILING and found.going
    assert found.words.endswith("; they still launched 2 job(s)")
    text = watch.stop_text(found, 0)
    assert text.startswith("launcher: the queue's ticks fail at one step, and the rest "
                           "goes on: the queue's last 4 ticks failed at marks: ")
    assert "has stopped" not in text
    stop = watch.Stop(found.code, found.anchor, found.at, found.words, going=True)
    assert watch.runs_text(stop, NOW).startswith(
        "launcher: the queue's ticks get through again (they failed for ")


def test_a_stale_failed_stamp_reads_lock_held_and_off_lines_switched_off():
    assert read_stamped(failed_stamp(9, minutes_ago=25)).code == watch.LOCK_HELD
    lines = every_minute(30, 6) + every_minute(5, 0, "off")
    assert read_stamped(failed_stamp(9), lines).code == watch.SWITCHED_OFF


def test_failed_run_lines_name_the_stamp_s_step():
    lines = every_minute(30, 3) + [run_line(m, "ran", 1) for m in (2, 1, 0)]
    found = read_stamped(failed_stamp(3, step="tick", words="boom"), lines)
    assert found.words == "the queue's last 3 ticks failed (ran, exit 1) at tick: boom"


def test_watch_queue_stop_ships_on_and_a_copy_without_it_reads_on():
    assert watch.read_settings().queue_stop is True
    assert watch.settings_of({}).queue_stop is True
    assert watch.settings_of({"enabled": False}).queue_stop is True
    assert watch.settings_of({"watch.queue_stop": False}).queue_stop is False
    assert watch.Settings().as_dict()["queue_stop"] is True


def test_a_stop_is_told_with_watch_enabled_off():
    write_runs(*every_minute(30))
    write_failed_stamp(3)
    comms = teller()
    found = queue_pass(comms)
    assert found.enabled and found.queue_checked and not found.leads_checked
    [told] = comms.api.tells
    assert told.key == ("queue-stop", "failing", at(3))
    assert "failed at marks: the marks can't be swept" in told.text
    assert watch.lines(found)[-1] == "leads: not checked (watch.enabled is off)"


def test_watch_queue_stop_off_tells_no_stop():
    config.set_value("launcher", "watch.queue_stop", value=False, by="test")
    write_runs(*every_minute(60, 20))
    comms = teller()
    found = queue_pass(comms)
    assert not found.enabled and comms.api.tells == []
    assert ("queue-stop",) not in comms.api.retried
    turn_on()
    found = queue_pass(comms)
    assert found.enabled and not found.queue_checked and found.reading is None
    assert comms.api.tells == [] and ("queue-stop",) not in comms.api.retried
    assert watch.lines(found)[0] == "queue: not checked (watch.queue_stop is off)"


class OwnerTeller(FakeTeller):
    def __init__(self, owner=""):
        super().__init__()
        self.owner = owner

    def queue_owner(self):
        return self.owner


def job(job_id, notify, state="waiting"):
    conn = store.connect()
    try:
        made = queue_store.add(conn, job_id=job_id, by="ann", work="build",
                               harness="any", chain=job_id, notify=notify, cwd="/work",
                               brief="b", settings={})
        if state != "waiting":
            queue_store.update(conn, made.seq, state=state)
    finally:
        conn.close()


def test_with_nobody_named_the_stop_goes_to_the_leads_of_the_jobs_that_wait_or_run():
    job("a", "lead-a")
    job("b", "lead-b", "running")
    job("c", "lead-a", "continuing")
    job("d", "lead-d", "held")
    job("e", "lead-e", "done")
    job("f", None)
    write_runs(*every_minute(60, 20))
    comms = watch.Comms(OwnerTeller(), watch.HEADS_UP_INTERFACE)
    found = queue_pass(comms)
    [told] = comms.api.tells
    assert told.to == ["lead-a", "lead-b"] and "to_queue_owner" not in told.options
    assert found.stop.to == ("lead-a", "lead-b") and found.stop.owner is False
    assert watch.read_record().stop.to == ("lead-a", "lead-b")
    job("g", "lead-g")
    write_runs({**run_line(0), "at": watch.iso(NOW + 540)})
    write_stamp(-9)
    queue_pass(comms, now=NOW + 600)
    clear = comms.api.tells[1]
    assert clear.key[0] == "queue-runs" and clear.to == ["lead-a", "lead-b"]
    assert "to_queue_owner" not in clear.options


def test_with_an_owner_named_the_leads_of_the_jobs_are_not_told():
    job("a", "lead-a")
    write_runs(*every_minute(60, 20))
    comms = watch.Comms(OwnerTeller("fleet-helper"), watch.HEADS_UP_INTERFACE)
    queue_pass(comms)
    [told] = comms.api.tells
    assert told.to == [] and told.options["to_queue_owner"] is True


def test_with_nobody_at_all_nothing_is_sent():
    write_runs(*every_minute(60, 20))
    comms = watch.Comms(OwnerTeller(), watch.HEADS_UP_INTERFACE)
    said = []
    found = queue_pass(comms, say=said.append)
    assert comms.api.tells == [] and [t.state for t in found.told] == ["nobody"]
    assert any(line.startswith("nobody to tell") for line in said)


def test_a_stop_an_older_watch_kept_ends_to_the_names_set_now():
    turn_on(queue_stop_to=["ops"])
    old = {"v": 1, "settings": None, "queue_seen_on": True, "cold": [], "holder": None,
           "stop": {"code": "no-tick", "anchor": at(20), "at": at(20), "words": "w",
                    "told": True}}
    files.atomic_write(watch.path(), json.dumps(old))
    assert watch.read_record().stop.to is None
    write_runs(*every_minute(5))
    comms = teller()
    queue_pass(comms)
    [clear] = comms.api.tells
    assert clear.key == ("queue-runs", "no-tick", at(20)) and clear.to == ["ops"]
    assert clear.options["to_queue_owner"] is True


# -- a broken config ---------------------------------------------------------------------


def break_config():
    found = Layout("launcher").config_file()
    found.parent.mkdir(parents=True, exist_ok=True)
    found.write_text("watch = [unclosed\n", encoding="utf-8")


def test_a_broken_config_after_a_good_read_with_the_watch_on_tells_reading_two():
    turn_on()
    write_runs(*every_minute(30, 4))
    comms = teller()
    assert queue_pass(comms).reading is None
    break_config()
    write_runs(*[{**run_line(0), "at": watch.iso(NOW + 60 * m), "result": "unreadable",
                  "exit": 3} for m in (1, 2, 3)])
    found = queue_pass(comms, now=NOW + 200)
    assert found.source == "copied" and found.reading.code == watch.FAILING
    [told] = comms.api.tells
    assert "couldn't read the launcher's config" in told.text


def test_a_broken_config_with_no_good_read_before_tells_nothing():
    break_config()
    write_runs(*[run_line(m, "unreadable", 3) for m in (3, 2, 1)])
    comms = teller()
    found = queue_pass(comms)
    assert not found.enabled and found.source is None and comms.api.tells == []


def test_a_broken_config_after_a_read_with_both_checks_off_tells_nothing():
    config.set_value("launcher", "watch.queue_stop", value=False, by="test")
    assert not queue_pass(teller()).enabled
    break_config()
    write_runs(*[run_line(m, "unreadable", 3) for m in (3, 2, 1)])
    comms = teller()
    assert not queue_pass(comms).enabled and comms.api.tells == []


def test_a_broken_config_still_tells_an_unread_keep_warm_cache():
    break_config()
    launch()
    cache = FakeCache(kind="unknown")
    cache.code, cache.reason = "read-failed", "the transcript is unreadable"
    comms = teller(watch.OPERATOR_INTERFACE)
    found = watch.run(now=NOW, comms=comms, rounds_api=None, cache=cache)
    assert not found.enabled and found.source is None
    assert spells() == ["keep-warm-unread"] and comms.api.tells == []
    watch.run(now=NOW + 300, comms=comms, rounds_api=None, cache=cache)
    assert len(comms.api.tells) == len(comms.api.operators) == 1


def test_a_watch_value_of_the_wrong_type_reads_as_a_broken_config():
    turn_on()
    queue_pass(teller())
    Layout("launcher").config_file().write_text(
        "[watch]\nenabled = true\nqueue_stop_minutes = \"ten\"\n", encoding="utf-8")
    assert queue_pass(teller(), now=NOW + 60).source == "copied"


def wrong_typed_config():
    """A config that parses, with the queue and the watch on, and one value of the wrong
    type: the gate reads the switch as on, the schema read fails."""
    Layout("launcher").config_file().write_text(
        "[queue]\nenabled = true\nkeep_days = \"ten\"\n\n[watch]\nenabled = true\n",
        encoding="utf-8")


def test_ticks_that_run_on_a_wrong_typed_config_launch_nothing_and_are_told():
    turn_on()
    config.set_value("launcher", "queue.enabled", value=True, by="test")
    write_runs(*every_minute(30, 1))
    comms = teller()
    assert queue_pass(comms, now=NOW - 60).reading is None
    wrong_typed_config()
    with pytest.raises(config.ConfigError):
        watch.read_settings()
    ticked = tick.tick(teller=None, room_api=None)
    assert ticked.lines == ("the queue is off (queue.enabled): nothing launched",)
    assert tick.read_stamp()["enabled"] is False
    write_runs(run_line(0))
    found = queue_pass(comms)
    assert found.source == "copied" and found.reading.code == watch.FAILING
    [told] = comms.api.tells
    assert told.key == ("queue-stop", "failing", at(1))
    assert "can't read the launcher's config, so they launch nothing" in told.text
    assert watch.read_record().stop.told
    queue_pass(comms, now=NOW + 60)
    assert len(comms.api.tells) == 1


def test_an_open_stop_gets_no_runs_again_line_while_the_config_is_wrong_typed():
    turn_on()
    config.set_value("launcher", "queue.enabled", value=True, by="test")
    write_runs(*every_minute(60, 20))
    comms = teller()
    assert queue_pass(comms).reading.code == watch.NO_TICK
    wrong_typed_config()
    write_runs(*[{**run_line(0), "at": watch.iso(NOW + 60 * m)} for m in (1, 2, 3)])
    write_stamp(-3)
    found = queue_pass(comms, now=NOW + 200)
    assert found.reading.code == watch.FAILING and found.stop.code == watch.NO_TICK
    assert [t.key[0] for t in comms.api.tells] == ["queue-stop"]


def test_a_told_stop_stays_open_while_paused_lines_come():
    turn_on()
    write_runs(*every_minute(30, 3), *[run_line(m, "not-started", 127) for m in (2, 1, 0)])
    write_stamp(3)
    comms = teller()
    assert queue_pass(comms).reading.code == watch.FAILING
    write_runs(*[run_line(-m, "paused") for m in (1, 2)])
    found = queue_pass(comms, now=NOW + 150)
    assert found.reading is None and found.stop is not None and found.stop.told
    assert [t.key[0] for t in comms.api.tells] == ["queue-stop"]
    write_runs(run_line(-3))
    queue_pass(comms, now=NOW + 200)
    assert [t.key[0] for t in comms.api.tells] == ["queue-stop", "queue-runs"]


def test_paused_lines_with_no_stop_open_read_as_no_stop():
    turn_on()
    write_runs(*every_minute(30, 1), *[run_line(0, "paused")])
    write_stamp(1)
    comms = teller()
    assert queue_pass(comms).reading is None and comms.api.tells == []


def test_unreadable_pause_records_name_the_file_and_the_operators_resume():
    lines = [{**run_line(m, "unreadable", 3), "pause_file": "/s/pauses/launcher-queue.json"}
             for m in (2, 1, 0)]
    found = watch.stop_reading(lines, None, now=NOW, stop_minutes=10, failed_runs=3,
                               seen_on=True)
    assert found.code == watch.FAILING
    assert "/s/pauses/launcher-queue.json" in found.words
    assert "moxi services resume launcher/queue" in found.words


# -- a tick module that won't import -----------------------------------------------------


def break_import(monkeypatch, name):
    """`moxi_launcher.<name>` fails to import for the test, as a fault in it would."""
    import moxi_launcher

    monkeypatch.delattr(moxi_launcher, name)
    monkeypatch.setitem(sys.modules, f"moxi_launcher.{name}", None)
    with pytest.raises(ImportError):
        importlib.import_module(f"moxi_launcher.{name}")


def test_a_tick_module_that_won_t_import_still_has_its_failing_ticks_told(monkeypatch):
    turn_on()
    write_runs(*every_minute(30, 3), *[run_line(m, "ran", 1) for m in (2, 1, 0)])
    write_stamp(3)
    break_import(monkeypatch, "tick")
    comms = teller()
    found = queue_pass(comms)
    assert found.reading.code == watch.FAILING
    [told] = comms.api.tells
    assert told.key == ("queue-stop", "failing", at(3))
    assert watch.read_record().stop.told


def test_a_cold_half_that_won_t_import_leaves_the_queue_s_tell_kept(monkeypatch):
    turn_on()
    write_runs(*every_minute(30, 3), *[run_line(m, "ran", 1) for m in (2, 1, 0)])
    break_import(monkeypatch, "api")
    comms, said = teller(), []
    found = watch.run(now=NOW, comms=comms, rounds_api=FakeRounds("rounds-lead"),
                      say=said.append)
    assert found.reading.code == watch.FAILING and len(comms.api.tells) == 1
    assert watch.read_record().stop.told
    assert [line for line in said if "the cold leads can't be read" in line] == [
        "launcher watch: the cold leads can't be read (import of moxi_launcher.api halted; "
        "None in sys.modules)"]
    assert found.exit_code == 1


def test_a_pass_with_both_halves_read_exits_0():
    turn_on()
    write_runs(*every_minute(30, 0))
    found = watch.run(now=NOW, comms=teller(), rounds_api=FakeRounds("rounds-lead"),
                      running=lambda: [], say=lambda line: None)
    assert not found.cold_failed and found.exit_code == 0


def fail_the_cold_half(monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("a fault in the cold half")

    monkeypatch.setattr(watch, "_cold", broken)
    monkeypatch.setattr(watch, "comms_of", teller)
    turn_on()
    write_runs(*every_minute(30, 3), *[run_line(m, "ran", 1) for m in (2, 1, 0)])


def test_moxi_launcher_watch_writes_its_record_then_exits_1_when_the_cold_half_fails(
        monkeypatch, capsys):
    fail_the_cold_half(monkeypatch)
    assert watch.main([]) == 1
    assert watch.read_record().stop.told
    out = capsys.readouterr().out
    assert out.count("the cold leads can't be read (a fault in the cold half)") == 1
    assert "queue: stopped (" in out


def test_moxi_launcher_watch_by_hand_exits_1_when_the_cold_half_fails(monkeypatch):
    from moxi_launcher import cli

    fail_the_cold_half(monkeypatch)
    assert cli.main(["watch"]) == 1
    assert watch.read_record().stop.told


def test_moxi_launcher_watch_json_keeps_stdout_one_object_and_names_the_failed_cold_half(
        monkeypatch, capsys):
    from moxi_launcher import cli

    fail_the_cold_half(monkeypatch)
    assert cli.main(["watch", "--json"]) == 1
    out, err = capsys.readouterr()
    data = json.loads(out)
    assert data["cold_failed"] == "a fault in the cold half"
    assert data["queue"]["told"] is True
    assert "told queue-stop / " in err
    assert err.count("the cold leads can't be read (a fault in the cold half)") == 1


def test_moxi_launcher_watch_json_dry_run_says_what_it_would_tell_on_stderr(
        monkeypatch, capsys):
    from moxi_launcher import cli

    monkeypatch.setattr(watch, "comms_of", lambda *a, **k: None)
    turn_on()
    write_runs(*every_minute(60, 20))
    assert cli.main(["watch", "--dry-run", "--json"]) == 0
    out, err = capsys.readouterr()
    data = json.loads(out)
    assert data["queue"]["reading"] == "no-tick" and data["cold_failed"] is None
    assert "would tell the queue owner, but comms is not available" in err


# -- the tick's stamp and the doctor -----------------------------------------------------


def test_a_tick_that_took_the_lock_writes_its_stamp(monkeypatch):
    monkeypatch.setattr(tick, "_settings", lambda: {"queue.enabled": False})
    tick.tick(teller=None, room_api=None)
    stamp = tick.read_stamp()
    assert stamp["outcome"] == "ticked" and stamp["enabled"] is False
    assert watch.epoch(stamp["at"]) is not None


def test_a_tick_finding_the_lock_held_writes_no_stamp():
    with held_lock(tick.lock_path()):
        assert tick.tick(teller=None, room_api=None).data["outcome"] == "busy"
    assert tick.read_stamp() is None


def test_the_doctor_s_queue_row_names_who_hears_of_a_stop():
    assert doctor.queue_row().state == "off"
    config.set_value("launcher", "queue.enabled", value=True, by="test")
    row = doctor.queue_row()
    assert (row.state, row.detail) == (
        "warn", "on; nobody is named to hear if it stops: set policy.queue_owner (comms) "
                "or watch.queue_stop_to")
    assert row.problem == "Nobody is named to hear if the run queue stops"
    assert row.fix_words == ("Name the queue's owner with moxi config set comms "
                             "policy.queue_owner NAME, or add a name to the launcher's "
                             "watch.queue_stop_to")
    # NAME is the person's to fill in, so no command stands beside the words.
    assert row.fix == row.fix_words and row.fix_command is None
    config.set_value("launcher", "watch.queue_stop_to", ["ops"], by="test")
    assert doctor.queue_row().detail == "on; the watch tells ops if it stops"
    config.set_value("comms", "policy.queue_owner", "fleet-helper", by="test")
    row = doctor.queue_row()
    assert (row.state, row.detail) == (
        "ok", "on; the watch tells the queue owner, ops if it stops")
    config.set_value("launcher", "watch.queue_stop", value=False, by="test")
    row = doctor.queue_row()
    assert (row.state, row.detail) == (
        "warn", "on; nobody is told if it stops (watch.queue_stop is off)")
    assert row.problem == ("Nobody is told if the run queue stops, because that notice "
                           "is switched off")
    assert row.fix_words == "Turn the notice of a stopped queue back on"
    assert row.fix_command == pasted_line(
        ["moxi", "config", "set", "launcher", "watch.queue_stop", "true"])


def test_with_no_owner_the_doctor_s_queue_row_names_the_jobs_leads():
    config.set_value("launcher", "queue.enabled", value=True, by="test")
    job("a", "lead-a")
    job("b", "lead-b", "held")
    row = doctor.queue_row()
    assert (row.state, row.detail) == (
        "ok", "on; no queue owner is named, so the watch tells the leads of the jobs that "
              "wait or run (lead-a) if it stops")


def raised_stamp(minutes_ago, *, failed_passes, step="walk", words="boom", launched=0):
    files.atomic_write(tick.stamp_path(), json.dumps(
        {"at": at(minutes_ago), "outcome": "raised", "enabled": True,
         "failed_passes": failed_passes, "step": step, "words": words,
         "launched": launched, "launched_in_row": launched,
         "since": at(minutes_ago + failed_passes - 1)}))


def test_the_doctor_s_queue_row_warns_from_the_first_failed_tick_by_the_stamp():
    config.set_value("launcher", "queue.enabled", value=True, by="test")
    config.set_value("comms", "policy.queue_owner", "fleet-helper", by="test")
    write_runs(run_line(0))
    raised_stamp(0, failed_passes=1, launched=2)
    row = doctor.queue_row()
    assert row.state == "warn"
    assert row.detail.startswith("on; the last tick failed at walk: boom since ")
    assert row.detail.endswith("; they still launched 2 job(s); the watch tells the "
                               "queue owner if it stops")
    assert row.problem == "The run queue's last tick failed"
    assert row.fix is None and row.fix_words is None and row.fix_command is None
    raised_stamp(0, failed_passes=4)
    row = doctor.queue_row()
    assert row.detail.startswith(
        "on; the last 4 ticks in a row failed at walk: boom since ")
    assert row.problem == "The run queue's newest ticks failed, one after another"
    config.set_value("launcher", "watch.queue_stop", value=False, by="test")
    row = doctor.queue_row()
    assert row.problem == ("The run queue's newest ticks failed, one after another, and "
                           "nobody is told if the queue stops")
    assert row.fix_words == "Turn the notice of a stopped queue back on"
    assert row.fix_command == pasted_line(
        ["moxi", "config", "set", "launcher", "watch.queue_stop", "true"])
    config.set_value("launcher", "watch.queue_stop", value=True, by="test")
    write_stamp(0)
    assert doctor.queue_row().state == "ok"


def test_the_doctor_s_queue_row_warns_from_the_first_failed_tick_by_the_run_lines():
    config.set_value("launcher", "queue.enabled", value=True, by="test")
    config.set_value("comms", "policy.queue_owner", "fleet-helper", by="test")
    write_runs(run_line(3), run_line(2, exit_code=1))
    row = doctor.queue_row()
    assert row.state == "warn"
    assert row.detail.startswith("on; the last tick failed (ran, exit 1) since ")
    assert row.problem == "The run queue's last tick failed"
    assert row.fix is None and row.fix_words is None and row.fix_command is None
    write_runs(run_line(1, exit_code=1))
    assert doctor.queue_row().detail.startswith(
        "on; the last 2 ticks in a row failed (ran, exit 1) since ")
    write_runs(run_line(0))
    assert doctor.queue_row().state == "ok"


def test_failed_ticks_counts_the_larger_of_the_lines_and_the_stamp():
    lines = [run_line(3), run_line(2, exit_code=1), run_line(1, exit_code=1)]
    stamp = {"at": at(1), "outcome": "raised", "failed_passes": 1, "step": "pick",
             "words": "w", "launched": 0}
    found = watch.failed_ticks(lines, stamp)
    assert (found["count"], found["step"], found["words"]) == (2, "pick", "w")
    assert watch.failed_ticks([run_line(1)], {"at": at(1), "outcome": "ticked"}) is None
    assert watch.failed_ticks([], None) is None


def test_the_doctor_lists_the_jobs_the_tick_put_aside_with_the_release_command():
    assert doctor.queue_aside_row() is None
    job("a", "lead-a")
    job("b", "lead-b")
    job("c", "lead-c")
    conn = store.connect()
    try:
        for found in queue_store.jobs(conn):
            reason = {"a": "put aside: walk: boom", "b": "by hand"}.get(found.job_id)
            if reason is not None:
                queue_store.update(conn, found.seq, state="held", reason=reason)
    finally:
        conn.close()
    row = doctor.queue_aside_row()
    assert (row.name, row.state) == ("queue.put-aside", "warn")
    assert row.detail == ("a job is put aside after faulting three ticks in a row: "
                          "a (walk: boom)")
    assert row.problem == ("The queue put a job aside after it faulted three ticks in a "
                           "row, and it won't run until released")
    assert row.fix_words == "Release the job so the queue tries it again"
    release = pasted_line(["moxi", "launcher", "queue", "release", "a"])
    assert row.fix_command == release
    conn = store.connect()
    try:
        [third] = [found for found in queue_store.jobs(conn) if found.job_id == "c"]
        queue_store.update(conn, third.seq, state="held", reason="put aside: pick: bang")
    finally:
        conn.close()
    row = doctor.queue_aside_row()
    assert row.detail == ("2 jobs are put aside after faulting three ticks in a row: "
                          "a (walk: boom); c (pick: bang)")
    assert row.problem == ("The queue put jobs aside after each faulted three ticks in a "
                           "row, and they won't run until released")
    assert row.fix_words == ("Release the first job so the queue tries it again, then each "
                             "other one the same way with its own id")
    assert row.fix_command == release


def test_the_doctor_says_when_the_jobs_put_aside_cannot_be_listed(monkeypatch):
    def unread(*args, **kwargs):
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(queue_store, "jobs", unread)
    job("a", "lead-a")
    row = doctor.queue_aside_row()
    assert (row.name, row.state) == ("queue.put-aside", "warn")
    assert row.detail == ("the launch log can't be read, so jobs put aside can't be "
                          "listed: disk I/O error")
    assert row.problem == ("The launch log can't be read, so jobs the queue put aside "
                           "can't be listed")
    assert row.fix is None and row.fix_words is None and row.fix_command is None


def test_queue_enabled_s_doc_names_watch_queue_stop():
    from moxi_launcher import settings

    assert "watch.queue_stop" in settings.schema().keys["queue.enabled"].doc


# -- the cold lead -----------------------------------------------------------------------


def me() -> str:
    ident = proc.identity(os.getpid())
    return f"{ident.pid}@{ident.started:.6f}"


def agent(agent_id, description=None):
    return SimpleNamespace(id=agent_id, kind="subagent", state="running", final=False,
                           description=description)


class FakeSession:
    def __init__(self, agents=()):
        self.session_id, self.endpoint_pid, self.pid = SID, os.getpid(), os.getppid()
        self.capabilities = frozenset({"deliver"})
        self.entries = list(agents)

    def facts(self):
        return SimpleNamespace(turn_open=False, turn_number=4, draft=False,
                               session_id=SID)

    def agents(self):
        return SimpleNamespace(complete=True, entries=self.entries)

    def close(self):
        pass


class FakeTurns:
    def __init__(self, session):
        self.session = session

    def find(self, *, session_id=None, pid=None):
        return self.session


class FakeCache:
    """A cache whose clock went cold `cold_minutes` ago on a one-hour lifetime."""

    def __init__(self, cold_minutes=20.0, kind="cold"):
        self.kind, self.age, self.reads = kind, 3600.0 + cold_minutes * 60, 0
        self.code, self.reason = None, None

    def read(self, harness, session_id, **options):
        self.reads += 1
        return SimpleNamespace(kind=self.kind, age_s=self.age, ttl_s=3600.0,
                               code=self.code, reason=self.reason)


class FakeRounds:
    def __init__(self, *leads):
        self.leads = leads

    def rounds(self):
        return {"rounds": [{"name": f"p/r{i}", "lead": {"name": name, "from": "round"}}
                           for i, name in enumerate(self.leads)]}


def launch(*, identity="rounds-lead", harness="claude", keep_warm="on",
           directors=("director",), request_id="r1", session_id=SID, env=None):
    conn = store.connect()
    try:
        store.insert(conn, request_id=request_id, by="ann", harness=harness,
                     target="slot", cwd="/work",
                     values={"keep_warm": keep_warm, "director": list(directors)},
                     argv=[harness], env=env or {}, posture="operator",
                     session_id=session_id, slot="3", identity=identity)
        conn.execute("UPDATE launches SET endpoint = ? WHERE request_id = ?",
                     (me(), request_id))
        conn.commit()
    finally:
        conn.close()
    return SimpleNamespace(request_id=request_id, session_id=session_id,
                           identity=identity)


def hold(name):
    conn = store.connect()
    try:
        store.open_hold(conn, "r1", name)
    finally:
        conn.close()


def cold_pass(comms, *, session=None, cache=None, leads=("rounds-lead",), now=NOW,
              running=None, directing=None, **launched):
    item = running if running is not None else launch(**launched)
    return watch.run(now=now, comms=comms, rounds_api=FakeRounds(*leads),
                     cache=cache or FakeCache(), turns=FakeTurns(session or FakeSession()),
                     directing=directing, running=lambda: [item])


def test_the_watch_tells_an_unread_keep_warm_cache_once_a_spell_on_its_second_pass():
    comms = teller(watch.OPERATOR_INTERFACE)
    cache = FakeCache(kind="unknown")
    cache.code, cache.reason = "read-failed", "the transcript is unreadable"
    launch()

    first = watch.run(now=NOW, comms=comms, rounds_api=None, cache=cache)
    assert not first.leads_checked
    conn = store.connect()
    try:
        [opened] = store.events(conn, "r1")
        assert opened.kind == "keep-warm-unread"
        assert opened.detail["reason"] == "the transcript is unreadable"
    finally:
        conn.close()
    assert comms.api.tells == [] and comms.api.operators == []

    watch.run(now=NOW + 300, comms=comms, rounds_api=None, cache=cache)
    assert len(comms.api.tells) == len(comms.api.operators) == 1
    watch.run(now=NOW + 600, comms=comms, rounds_api=None, cache=cache)
    assert len(comms.api.tells) == len(comms.api.operators) == 1
    cache.kind, cache.code, cache.reason = "warm", None, None
    watch.run(now=NOW + 900, comms=comms, rounds_api=None, cache=cache)
    cache.kind, cache.code, cache.reason = "unknown", "read-failed", "unread again"
    watch.run(now=NOW + 1200, comms=comms, rounds_api=None, cache=cache)
    conn = store.connect()
    try:
        assert [event.kind for event in store.events(conn, "r1")] == [
            "keep-warm-unread", "keep-warm-read", "keep-warm-unread"]
    finally:
        conn.close()
    assert len(comms.api.tells) == len(comms.api.operators) == 1
    watch.run(now=NOW + 1500, comms=comms, rounds_api=None, cache=cache)
    assert len(comms.api.tells) == len(comms.api.operators) == 2
    assert cache.reads == 6


def test_the_watch_does_not_read_a_launch_keep_warm_is_off_for():
    cache = FakeCache(kind="unknown")
    launch(keep_warm="off")
    watch.run(now=NOW, comms=teller(watch.OPERATOR_INTERFACE), rounds_api=None,
              cache=cache)
    assert cache.reads == 0


class DriftOnlyCache(FakeCache):
    """A cache that reads a session warm only through a drift store, else unknown."""

    def __init__(self):
        super().__init__(kind="warm")
        self.opened, self.stores = [], []

    def open_store(self, *, learn):
        made = SimpleNamespace(learn=learn)
        self.opened.append(made)
        return made

    def read(self, harness, session_id, **options):
        self.stores.append(options.get("store"))
        clock = super().read(harness, session_id, **options)
        if options.get("store") is None:
            clock.kind, clock.code = "unknown", "no-store"
        return clock


def test_the_watch_reads_a_codex_cache_with_a_read_only_drift_store():
    comms = teller(watch.OPERATOR_INTERFACE)
    cache = DriftOnlyCache()
    launch(harness="codex")
    watch.run(now=NOW, comms=comms, rounds_api=None, cache=cache)
    assert [made.learn for made in cache.opened] == [False]
    assert cache.stores == cache.opened
    assert spells() == [] and comms.api.tells == [] and comms.api.operators == []


def unread_cache():
    cache = FakeCache(kind="unknown")
    cache.code, cache.reason = "read-failed", "the transcript is unreadable"
    return cache


def _events():
    conn = store.connect()
    try:
        return list(store.events(conn, "r1"))
    finally:
        conn.close()


def spells():
    return [event.kind for event in _events()]


def install(monkeypatch, **apis):
    """Each module in `apis` as installed, with its API; the interfaces asked of each."""
    asked = []
    available, load = modules.available, modules.load

    def loaded(name, *, interface=None):
        if name not in apis:
            return load(name, interface=interface)
        asked.append((name, interface))
        return SimpleNamespace(ok=True, api=apis[name], reason=None)

    monkeypatch.setattr(modules, "available",
                        lambda name: name in apis or available(name))
    monkeypatch.setattr(modules, "load", loaded)
    return asked


def test_a_pass_left_to_look_cache_up_reads_the_installed_one(monkeypatch):
    launch()
    cache, comms = unread_cache(), teller(watch.OPERATOR_INTERFACE)
    asked = install(monkeypatch, cache=cache)
    said = []
    watch.run(now=NOW, comms=comms, rounds_api=None, say=said.append)
    assert asked == [("cache", 1)] and cache.reads == 1 and said == []
    assert spells() == ["keep-warm-unread"]
    assert comms.api.tells == [] and comms.api.operators == []


def test_a_pass_with_the_watch_and_restart_off_looks_comms_up_to_tell_an_unread_cache(
        monkeypatch):
    launch()
    api = FakeTeller()
    asked = install(monkeypatch, comms=api)
    current = watch.read_settings()
    assert not current.enabled and current.relaunch_stuck == "off"
    watch.run(now=NOW, rounds_api=None, cache=unread_cache())
    assert asked == [("comms", watch.OPERATOR_INTERFACE)]
    assert api.tells == [] and api.operators == []
    watch.run(now=NOW + 300, rounds_api=None, cache=unread_cache())
    assert asked == [("comms", watch.OPERATOR_INTERFACE)] * 2
    assert [told.to for told in api.tells] == [["director"]]
    assert len(api.operators) == 1


def test_an_unread_keep_warm_cache_dry_run_says_its_tells_and_sends_nothing():
    comms, said = teller(watch.OPERATOR_INTERFACE), []
    launch()
    quiet = watch.run(dry_run=True, now=NOW, comms=comms, rounds_api=None,
                      cache=unread_cache(), say=said.append)
    assert quiet.told == () and said == [] and spells() == []
    watch.run(now=NOW + 300, comms=comms, rounds_api=None, cache=unread_cache())
    assert spells() == ["keep-warm-unread"] and comms.api.tells == []
    found = watch.run(dry_run=True, now=NOW + 600, comms=comms, rounds_api=None,
                      cache=unread_cache(), say=said.append)
    assert spells() == ["keep-warm-unread"]
    assert comms.api.tells == comms.api.operators == []
    [directors, operator] = said
    assert directors.startswith("would tell director: Moxi launcher: keep-warm can't read ")
    assert operator.startswith("would tell the operator: Moxi launcher: keep-warm can't ")
    assert all("(read-failed: the transcript is unreadable)" in line for line in said)
    assert [(told.to, told.state) for told in found.told] == [
        (("director",), "would-tell"), ((), "would-tell")]
    [spell_id] = [str(event.id) for event in _events()]
    assert [told["key"] for told in found.data()["tells"]] == [
        ["keep-warm-unread", "r1", SID, spell_id],
        ["keep-warm-unread", "r1", SID, spell_id, "operator"]]


def test_a_dry_run_says_nothing_of_an_unread_spell_already_told():
    comms, said = teller(watch.OPERATOR_INTERFACE), []
    launch()
    watch.run(now=NOW, comms=comms, rounds_api=None, cache=unread_cache())
    watch.run(now=NOW + 300, comms=comms, rounds_api=None, cache=unread_cache())
    options = {"dry_run": True, "now": NOW + 600, "rounds_api": None,
               "cache": unread_cache(), "say": said.append}
    assert watch.run(comms=comms, **options).told == () and said == []
    # A spell whose tells this comms does not hold is still owed them.
    assert len(watch.run(comms=teller(watch.OPERATOR_INTERFACE), **options).told) == 2


def cache_clock():
    """Cache's clock module, loaded where an optional module is reached by name."""
    pytest.importorskip("moxi_cache.clock")
    return importlib.import_module("moxi_cache.clock")


class StampCache:
    """A cache that applies cache's skew rule to one last-request stamp."""

    def __init__(self, stamp, *, ttl_s=3600.0):
        self.stamp, self.ttl_s = stamp, ttl_s
        self.nows, self.clock = [], None

    def read(self, harness, session_id, **options):
        clock = cache_clock()
        now = options["now"]
        self.nows.append(now)
        reason = clock.future_stamp(self.stamp, now)
        if reason is None:
            self.clock = SimpleNamespace(kind="warm", age_s=max(0.0, now - self.stamp),
                                         ttl_s=self.ttl_s, code=None, reason=None)
        else:
            self.clock = SimpleNamespace(kind="unknown", age_s=None, ttl_s=None,
                                         code=clock.FUTURE_STAMP, reason=reason)
        return self.clock


def test_a_slow_pass_does_not_read_a_request_stamped_during_it_as_a_future_stamp():
    clock = cache_clock()
    real = time.time()
    pass_now = real - (clock.SKEW_LIMIT + 30.0)
    stamp = real - 1.0
    cache = StampCache(stamp)
    comms = teller(watch.OPERATOR_INTERFACE)
    launch()
    watch.run(now=pass_now, comms=comms, rounds_api=None, cache=cache)
    [read_at] = cache.nows
    assert read_at > pass_now + clock.SKEW_LIMIT
    assert stamp - read_at <= clock.SKEW_LIMIT
    assert cache.clock.kind == "warm" and cache.clock.code is None
    assert 0.0 <= cache.clock.age_s < 60.0
    assert keepwarm.window(cache.clock).word == "outside"
    assert keepwarm.asked_before_shut(cache.clock.ttl_s, cache.clock.age_s, 10.0)
    assert spells() == [] and comms.api.tells == [] and comms.api.operators == []


def test_a_clock_that_stepped_back_is_still_a_future_stamp():
    clock = cache_clock()
    real = time.time()
    cache = StampCache(real + clock.SKEW_LIMIT + 20.0)
    comms = teller(watch.OPERATOR_INTERFACE)
    launch()
    watch.run(now=real - 30.0, comms=comms, rounds_api=None, cache=cache)
    assert cache.clock.code == clock.FUTURE_STAMP and cache.clock.age_s is None
    assert not keepwarm.asked_before_shut(cache.clock.ttl_s, cache.clock.age_s, 10.0)
    assert spells() == ["keep-warm-unread"]
    assert comms.api.tells == [] and comms.api.operators == []
    watch.run(now=real - 20.0, comms=comms, rounds_api=None, cache=cache)
    assert spells() == ["keep-warm-unread"]
    assert len(comms.api.tells) == len(comms.api.operators) == 1
    assert clock.FUTURE_STAMP in comms.api.tells[0].text
    assert clock.FUTURE_STAMP in comms.api.operators[0].text


def test_a_dry_run_without_comms_says_an_unread_cache_s_tells_can_t_be_sent():
    said = []
    launch()
    watch.run(now=NOW, comms=None, rounds_api=None, cache=unread_cache())
    assert spells() == ["keep-warm-unread"]
    found = watch.run(dry_run=True, now=NOW + 300, comms=None, rounds_api=None,
                      cache=unread_cache(), say=said.append)
    assert [told.state for told in found.told] == ["not-sent", "not-sent"]
    assert said[0].startswith("would tell director, but comms is not available: ")


def test_a_lead_cold_with_subagents_at_work_is_told_once_a_spell():
    turn_on()
    comms = teller()
    session = FakeSession([agent("a1", "b2-builder"), agent("a2", "b2-checker")])
    found = cold_pass(comms, session=session)
    [spell] = found.cold
    assert spell.lead == "rounds-lead" and spell.told
    [told] = comms.api.tells
    assert told.to == ["director"] and "to_queue_owner" not in told.options
    assert told.options["heads_up"] == "session went cold with work out"
    assert told.key[0] == "cold-lead" and told.key[1:3] == ("r1", SID)
    assert told.text.startswith(f"launcher: rounds-lead's session {SID} went cold at ")
    assert told.text.endswith(f"with work out: subagents b2-builder, b2-checker. It can't "
                              f"take this in. Relaunch it from outside: moxi launcher "
                              f"relaunch {SID}.")
    item = SimpleNamespace(request_id="r1", session_id=SID, identity="rounds-lead")
    watch.run(now=NOW + 300, comms=comms, rounds_api=FakeRounds("rounds-lead"),
              cache=FakeCache(25.0), turns=FakeTurns(session), directing=None,
              running=lambda: [item])
    assert len(comms.api.tells) == 1


def test_a_new_cold_spell_is_told_again():
    turn_on()
    comms = teller()
    session = FakeSession([agent("a1", "b2-builder")])
    cold_pass(comms, session=session)
    item = SimpleNamespace(request_id="r1", session_id=SID, identity="rounds-lead")
    watch.run(now=NOW + 7200, comms=comms, rounds_api=FakeRounds("rounds-lead"),
              cache=FakeCache(20.0), turns=FakeTurns(session), directing=None,
              running=lambda: [item])
    assert len(comms.api.tells) == 2
    assert comms.api.tells[0].key != comms.api.tells[1].key


def test_a_lead_cold_with_directed_agents_at_work_is_told(monkeypatch):
    turn_on()
    monkeypatch.setattr(waits, "directed",
                        lambda reads, sid: waits.Directed(names=("ui-worker-1",)))
    comms = teller()
    cold_pass(comms, directing=object())
    [told] = comms.api.tells
    assert "with work out: directs ui-worker-1." in told.text


def test_a_lead_cold_with_open_holds_is_told():
    turn_on()
    comms = teller()
    item = launch()
    hold("port-cache")
    cold_pass(comms, running=item)
    [told] = comms.api.tells
    assert "with work out: holds port-cache." in told.text


def test_a_warm_lead_is_not_told():
    turn_on()
    comms = teller()
    cold_pass(comms, session=FakeSession([agent("a1")]), cache=FakeCache(kind="warm"))
    assert comms.api.tells == []


def test_a_cold_lead_with_no_work_out_is_not_told():
    turn_on()
    comms = teller()
    found = cold_pass(comms, session=FakeSession())
    assert comms.api.tells == [] and found.cold == ()


def test_a_cold_session_that_leads_no_round_is_not_told():
    turn_on()
    comms = teller()
    cold_pass(comms, session=FakeSession([agent("a1")]), leads=("another-lead",))
    assert comms.api.tells == []


def test_a_plain_harness_s_session_is_never_read():
    plain = next(h for h in catalog.HARNESSES if catalog.plain(h))
    turn_on()
    comms = teller()
    cache = FakeCache()
    cold_pass(comms, session=FakeSession([agent("a1")]), cache=cache, harness=plain)
    assert comms.api.tells == []
    assert cache.reads == 0


def test_a_lead_cold_for_less_than_the_bound_is_not_told():
    turn_on(cold_notice_minutes=30)
    comms = teller()
    cold_pass(comms, session=FakeSession([agent("a1")]), cache=FakeCache(20.0))
    assert comms.api.tells == []


def test_without_rounds_no_lead_is_read():
    turn_on()
    comms = teller()
    found = watch.run(now=NOW, comms=comms, rounds_api=None, cache=FakeCache(),
                      turns=FakeTurns(FakeSession([agent("a1")])), directing=None,
                      running=lambda: [launch()])
    assert found.cold == () and comms.api.tells == []


def test_a_comms_without_the_heads_up_gets_none():
    turn_on()
    comms = teller(watch.OWNER_INTERFACE)
    cold_pass(comms, session=FakeSession([agent("a1")]))
    [told] = comms.api.tells
    assert "heads_up" not in told.options


def test_a_cold_lead_goes_to_the_fallback_but_never_to_itself():
    turn_on()
    config.set_value("launcher", "relaunch.fallback", value="queue-owner", by="test")
    comms = teller(watch.OPERATOR_INTERFACE)
    cold_pass(comms, session=FakeSession([agent("a1")]), directors=("rounds-lead",))
    [told] = comms.api.tells
    assert told.to == ["queue-owner"]
    assert "rounds-lead" not in told.to


def test_a_cold_lead_with_no_agent_recipient_copies_the_operator_without_a_ring_at_off():
    turn_on()
    comms = teller(watch.OPERATOR_INTERFACE)
    cold_pass(comms, session=FakeSession([agent("a1")]), directors=())
    assert comms.api.tells == []
    [told] = comms.api.operators
    assert told.key[0] == "cold-lead" and told.ring is False


def test_a_lead_named_with_its_scope_answers_to_its_scoped_name():
    assert watch.is_lead("rounds-lead", "moxi", {"rounds-lead@moxi"}) == "rounds-lead@moxi"
    assert watch.is_lead("rounds-lead", None, {"rounds-lead"}) == "rounds-lead"
    assert watch.is_lead(None, None, {"rounds-lead"}) is None


def test_a_live_holder_reads_tick_running_then_hung_and_a_gone_one_is_said():
    """The watch names a running, hung, or gone holder of the queue lock."""
    turn_on()
    write_runs(*every_minute(60, 20))
    comms = teller()
    with held_lock(tick.lock_path()):
        pid = tick_stamp.lock_holder()
        assert pid is not None and pid != os.getpid()
        first = queue_pass(comms)
        assert first.reading.code == watch.TICK_RUNNING
        assert f"pid {pid}, alive" in first.reading.words
        assert watch.read_record().holder.pid == pid
        second = queue_pass(comms, now=NOW + 300)
    assert second.reading.code == watch.LOCK_HELD
    assert f"pid {pid} has held the queue's lock" in second.reading.words
    assert "looks hung" in second.reading.words
    assert [tell.key[:2] for tell in comms.api.tells] == [
        (watch.STOP_KEY, watch.TICK_RUNNING), (watch.STOP_KEY, watch.LOCK_HELD)]
    gone = subprocess.run([sys.executable, "-c", "import os; print(os.getpid())"],
                          capture_output=True, text=True, check=True)
    dead = int(gone.stdout)
    files.atomic_write(tick.lock_path(), f"{dead}\n")
    third = queue_pass(teller(), now=NOW + 600)
    assert third.reading.code == watch.NO_TICK
    assert f"the lock's last holder, pid {dead}, is gone" in third.reading.words
    assert watch.read_record().holder is None


def test_a_reused_pid_left_in_the_lock_file_does_not_read_tick_running():
    """A pid a dead holder left, reused by a process started after the lock file was
    written, reads as gone, not as a running tick."""
    turn_on()
    write_runs(*every_minute(60, 20))
    sleeper = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        started = proc.identity(sleeper.pid).started
        files.atomic_write(tick.lock_path(), f"{sleeper.pid}\n")
        written = started - 60
        os.utime(tick.lock_path(), (written, written))
        result = queue_pass(teller())
    finally:
        sleeper.kill()
        sleeper.wait(timeout=30)
    assert result.reading.code == watch.NO_TICK
    assert f"the lock's last holder, pid {sleeper.pid}, is gone" in result.reading.words
    assert watch.read_record().holder is None


# -- an unknown model --------------------------------------------------------------------


SID2 = "6a7b8c9d-0e1f-4a2b-8c3d-4e5f6a7b8c9d"
WORDS = "estimated from claude-opus-5-5; for the real numbers run moxi usage prices update"


class FakeUsage:
    """usage's interface 18: the models each session was told have estimated marks."""

    def __init__(self, told=None, raises=()):
        self.told, self.raises, self.asked = dict(told or {}), set(raises), []

    def session_estimates(self, session_id, *, harness=None, env=None):
        self.asked.append((session_id, harness, dict(env or {})))
        if session_id in self.raises:
            raise RuntimeError("the marks file is unreadable")
        return [SimpleNamespace(model=model, row="claude-opus-5-5", provider=None,
                                at=NOW, words=WORDS)
                for model in self.told.get(session_id, ())]


class PolicyTeller(FakeTeller):
    """A teller whose policy directs every launch with a comms name."""

    def policy_directors(self):
        return ["policy-lead"]


def unknown_pass(comms, usage, *, now=NOW, **kw):
    return watch.run(now=now, comms=comms, rounds_api=None, cache=None, usage=usage,
                     say=kw.pop("say", lambda line: None), **kw)


def unknown_tells(api):
    return [told for told in api.tells if told.key[0] == watch.UNKNOWN_KEY]


def test_an_unknown_model_is_told_once_per_launch_and_model_to_the_directors():
    config.set_value("launcher", "relaunch.fallback", value="queue-owner", by="test")
    launch(keep_warm="off", directors=("director", "rounds-lead"))
    comms = watch.Comms(PolicyTeller(), watch.OPERATOR_INTERFACE)
    usage = FakeUsage({SID: ["claude-opus-5-6"]})
    first = unknown_pass(comms, usage)
    unknown_pass(comms, usage, now=NOW + 300)
    [told] = unknown_tells(comms.api)
    assert told.key == ("unknown-model", "r1", "claude-opus-5-6")
    assert (told.module, told.name) == ("launcher", "console")
    assert told.to == ["director", "policy-lead", "queue-owner"]
    assert told.text == (f"Moxi launcher: launch r1 in slot 3 (session {SID}) runs on "
                         "claude-opus-5-6, which usage's price table lacks. Its context "
                         f"marks are {WORDS}.")
    assert comms.api.operators == []
    assert [t.key for t in first.told] == [told.key]
    assert first.data()["tells"][0]["state"] == "sent"

    usage.told[SID].append("claude-nobody-9")
    launch(keep_warm="off", request_id="r2", session_id=SID2)
    usage.told[SID2] = ["claude-opus-5-6"]
    unknown_pass(comms, usage, now=NOW + 600)
    unknown_pass(comms, usage, now=NOW + 900)
    assert sorted(t.key for t in unknown_tells(comms.api)) == [
        ("unknown-model", "r1", "claude-nobody-9"), ("unknown-model", "r1", "claude-opus-5-6"),
        ("unknown-model", "r2", "claude-opus-5-6")]


def test_with_no_recipient_the_operator_s_copy_goes_unrung_and_nothing_else():
    launch(keep_warm="off", directors=())
    comms = teller(watch.OPERATOR_INTERFACE)
    usage = FakeUsage({SID: ["claude-opus-5-6"]})
    unknown_pass(comms, usage)
    unknown_pass(comms, usage, now=NOW + 300)
    assert comms.api.tells == []
    [copy] = comms.api.operators
    assert copy.key == ("unknown-model", "r1", "claude-opus-5-6") and copy.ring is False
    assert copy.text.startswith("Moxi launcher: launch r1 in slot 3 ")
    assert len(copy.ring_line) <= 120 and "\n" not in copy.ring_line


def test_with_an_older_comms_and_no_recipient_nobody_is_told():
    launch(keep_warm="off", directors=())
    comms = teller(watch.HEADS_UP_INTERFACE)
    found = unknown_pass(comms, FakeUsage({SID: ["claude-opus-5-6"]}))
    assert comms.api.tells == comms.api.operators == []
    assert [t.state for t in found.told] == ["nobody"]


class KeptTeller(FakeTeller):
    """A teller that keeps its first try of each key unsent; `retry_told` sends it, or
    drops it for good when `recheck` says why it is no longer owed."""

    def __init__(self):
        super().__init__()
        self.kept = {}

    def tell(self, module_name, name, key, to, text, **options):
        key = tuple(key)
        if key not in self._keys:
            self._keys.add(key)
            self.kept[key] = (module_name, name, list(to), text, options)
        return Said(key, state="trying")

    def retry_told(self, module_name, prefix=None, recheck=None):
        self.retried.append(tuple(prefix or ()))
        for key in [k for k in self.kept if k[:len(prefix or ())] == tuple(prefix or ())]:
            module_name, name, to, text, options = self.kept.pop(key)
            if recheck is not None and recheck(SimpleNamespace(key=key, text=text), {}):
                continue
            self.tells.append(SimpleNamespace(module=module_name, name=name, key=key,
                                              to=to, text=text, options=options))
        return ()


def real_or_kept_teller(monkeypatch, unsent=1):
    """comms' own teller whose first `unsent` sends fail and whose later ones go, when
    comms is installed beside the launcher; else `KeptTeller`. Gives the `Comms` and a
    function that lists who each send went to."""
    if not modules.available("comms"):
        comms = watch.Comms(KeptTeller(), watch.OPERATOR_INTERFACE)
        return comms, lambda: [tuple(t.to) for t in comms.api.tells]
    # comms is reached only through its loaded API; its teller's send is the seam its
    # own tests fake, so no daemon is asked.
    loaded = modules.load("comms", interface=watch.OPERATOR_INTERFACE)
    assert loaded.ok
    sending = loaded.api._sending
    sends, outcomes = [], ["cache-unread"] * unsent + ["sent"]

    def send_as(module_name, name, to, text, *, expires, interrupt):
        word = outcomes.pop(0) if len(outcomes) > 1 else outcomes[0]
        sends.append((tuple(to), word))
        if word == "sent":
            return sending.SendResult("sent", message_id=f"m{len(sends)}", recipients=tuple(
                sending.Recipient(n, "live") for n in to))
        return sending.SendResult(word, refusal=sending.Refusal(word, f"{word} said"))

    monkeypatch.setattr(loaded.api._teller, "_send_as", send_as)
    found = watch.comms_of()
    assert found is not None and found.level == watch.OPERATOR_INTERFACE
    return found, lambda: [to for to, word in sends if word == "sent"]


@pytest.mark.parametrize("broken", [False, True], ids=["watch-off", "config-unread"])
def test_a_kept_unsent_tell_goes_out_on_a_later_pass(broken, monkeypatch):
    if broken:
        break_config()
    launch(keep_warm="off")
    comms, sent = real_or_kept_teller(monkeypatch)
    usage = FakeUsage({SID: ["claude-opus-5-6"]})
    first = unknown_pass(comms, usage)
    assert not first.leads_checked and first.source == (None if broken else "config")
    assert sent() == []
    unknown_pass(comms, usage, now=NOW + 300)
    assert sent() == [("director",)]
    unknown_pass(comms, usage, now=NOW + 600)
    assert sent() == [("director",)]
    assert len(usage.asked) == 3  # once a pass, the retry's look included


def test_a_kept_tell_is_never_sent_once_the_model_s_prices_came_in(monkeypatch):
    launch(keep_warm="off")
    comms, sent = real_or_kept_teller(monkeypatch)
    usage = FakeUsage({SID: ["claude-opus-5-6"]})
    unknown_pass(comms, usage)
    usage.told[SID] = []
    unknown_pass(comms, usage, now=NOW + 300)
    unknown_pass(comms, usage, now=NOW + 600)
    usage.told[SID] = ["claude-opus-5-6"]
    unknown_pass(comms, usage, now=NOW + 900)
    assert sent() == []
    assert len(usage.asked) == 4


def raising(words):
    def call(*args, **kw):
        raise OSError(words)
    return call


@pytest.mark.parametrize("unknown", ["no-usage", "older-usage", "read-raises", "ended",
                                     "other-session", "log-unread"])
def test_a_kept_tell_goes_out_when_its_prices_can_t_be_known(unknown, monkeypatch):
    launch(keep_warm="off")
    comms, sent = real_or_kept_teller(monkeypatch)
    usage = FakeUsage({SID: ["claude-opus-5-6"]})
    unknown_pass(comms, usage)
    assert sent() == []
    usage.told[SID] = []  # a read that did answer would end the tell
    with monkeypatch.context() as patched:
        if unknown == "no-usage":
            usage = None
        elif unknown == "older-usage":
            available, load, usage = modules.available, modules.load, watch.LOOK
            patched.setattr(modules, "available",
                            lambda name: name == "usage" or available(name))
            patched.setattr(modules, "load", lambda name, *, interface=None: (
                SimpleNamespace(ok=False, api=None, reason="older", state="older")
                if name == "usage" else load(name, interface=interface)))
        elif unknown == "read-raises":
            usage.raises.add(SID)
        elif unknown == "log-unread":
            patched.setattr(live, "live", raising("the launch log is locked"))
        else:
            conn = store.connect()
            try:
                if unknown == "ended":
                    conn.execute("UPDATE launches SET state = 'failed'")
                    conn.commit()
                else:
                    store.learn_session(conn, "r1", SID2, "clear")
            finally:
                conn.close()
        unknown_pass(comms, usage, now=NOW + 300)
    assert sent() == [("director",)]
    unknown_pass(comms, FakeUsage(), now=NOW + 600)
    assert sent() == [("director",)]


def test_a_launch_that_can_t_be_read_leaves_the_other_kept_tells_alone(monkeypatch):
    sid3 = "7b8c9d0e-1f2a-4b3c-8d4e-5f6a7b8c9d0e"
    launch(keep_warm="off", directors=("one",))
    launch(keep_warm="off", directors=("two",), request_id="r2", session_id=SID2)
    launch(keep_warm="off", directors=("three",), request_id="r3", session_id=sid3)
    comms, sent = real_or_kept_teller(monkeypatch, unsent=3)
    usage = FakeUsage({sid: ["claude-opus-5-6"] for sid in (SID, SID2, sid3)})
    unknown_pass(comms, usage)
    assert sent() == []
    usage.raises.add(SID)
    usage.told[SID2] = []
    unknown_pass(comms, usage, now=NOW + 300)
    assert sorted(sent()) == [("one",), ("three",)]


@pytest.mark.parametrize("broken", [False, True], ids=["watch-off", "config-unread"])
def test_every_pass_retries_the_kept_unknown_model_tells(broken):
    if broken:
        break_config()
    comms = teller()
    found = unknown_pass(comms, None)
    assert not found.leads_checked
    assert comms.api.retried.count(("unknown-model",)) == 1


def test_the_watch_on_keeps_retrying_its_own_prefixes_besides():
    turn_on()
    comms = teller()
    unknown_pass(comms, None)
    assert comms.api.retried == [("unknown-model",), ("context-safety",), ("queue-stop",),
                                 ("queue-runs",), ("cold-lead",)]


def test_a_session_usage_gives_no_estimate_for_is_not_told():
    launch(keep_warm="off", harness="muse")
    launch(keep_warm="off", request_id="r2", session_id=SID2)
    comms = teller(watch.OPERATOR_INTERFACE)
    usage = FakeUsage()
    found = unknown_pass(comms, usage)
    assert {(sid, harness) for sid, harness, _env in usage.asked} == {
        (SID, "muse"), (SID2, "claude")}
    assert found.told == () and comms.api.tells == comms.api.operators == []


@pytest.mark.skipif(not modules.available("usage"), reason="usage is not installed")
def test_usage_s_own_reading_tells_an_unpriced_model_from_the_launch_s_own_state_home(
        tmp_path):
    own = {**os.environ, "MOXI_USAGE_STATE_HOME": str(tmp_path / "own-usage")}
    launch(keep_warm="off", env=own)
    # The session's marks file as usage's listener writes it, with the models it told.
    path = Layout("usage").state_dir(own) / "marks" / f"claude-{SID}.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({
        "schema": 1, "harness": "claude", "session_id": SID, "readers": [],
        "told": [{"model": "claude-nobody-9", "from": None, "at": NOW},
                 {"model": "claude-opus-5-5", "from": None, "at": NOW}]}))
    assert not (Layout("usage").state_dir() / "marks" / path.name).exists()
    comms = teller(watch.OPERATOR_INTERFACE)
    unknown_pass(comms, watch.LOOK)
    [told] = unknown_tells(comms.api)
    assert told.key == ("unknown-model", "r1", "claude-nobody-9")
    assert "Its context marks are estimated from standing ratios; " in told.text


def test_a_model_the_table_prices_by_the_pass_is_not_told():
    launch(keep_warm="off")
    comms = teller(watch.OPERATOR_INTERFACE)
    usage = FakeUsage({SID: ["claude-opus-5-6"]})
    usage.told[SID] = []
    assert unknown_pass(comms, usage).told == () and comms.api.tells == []


def test_usage_is_read_under_the_launch_s_own_env():
    own = {"MOXI_USAGE_STATE_HOME": "/home/you/own-usage"}
    launch(keep_warm="off", env=own)
    usage = FakeUsage()
    unknown_pass(teller(), usage)
    [(_sid, harness, env)] = usage.asked
    assert harness == "claude" and env == own


@pytest.mark.parametrize("missing", ["older", "absent"])
def test_without_usage_at_interface_18_a_pass_ends_as_before(missing, monkeypatch):
    launch(keep_warm="off")
    available, load = modules.available, modules.load

    def loaded(name, *, interface=None):
        if name == "usage":
            return SimpleNamespace(ok=False, api=None, reason="older", state="older")
        return load(name, interface=interface)

    if missing == "absent":
        monkeypatch.setattr(modules, "available",
                            lambda name: name != "usage" and available(name))
    monkeypatch.setattr(modules, "load", loaded)
    comms, said = teller(watch.OPERATOR_INTERFACE), []
    found = unknown_pass(comms, watch.LOOK, say=said.append)
    assert found.told == () and comms.api.tells == comms.api.operators == []
    assert said == [] and found.exit_code == 0


def test_without_comms_nothing_is_told_and_a_later_pass_with_comms_tells():
    launch(keep_warm="off")
    usage, said = FakeUsage({SID: ["claude-opus-5-6"]}), []
    found = unknown_pass(None, usage, say=said.append)
    assert found.told == () and said == []
    comms = teller(watch.OPERATOR_INTERFACE)
    unknown_pass(comms, usage, now=NOW + 300)
    assert [t.key for t in unknown_tells(comms.api)] == [
        ("unknown-model", "r1", "claude-opus-5-6")]


def test_one_launch_that_can_t_be_read_leaves_the_other_told():
    turn_on()
    write_runs(*every_minute(30, 0))
    launch(keep_warm="off")
    launch(keep_warm="off", request_id="r2", session_id=SID2)
    comms, said = teller(watch.OPERATOR_INTERFACE), []
    usage = FakeUsage({SID2: ["claude-opus-5-6"]}, raises={SID})
    found = unknown_pass(comms, usage, say=said.append)
    assert [t.key for t in unknown_tells(comms.api)] == [
        ("unknown-model", "r2", "claude-opus-5-6")]
    assert [line for line in said if line.startswith("launcher watch:")] == [
        "launcher watch: launch r1's estimated models can't be read (the marks file is "
        "unreadable)"]
    assert found.exit_code == 0 and found.reading is None
    assert "unknown" not in json.dumps(watch.read_record().as_dict())


def test_a_dry_run_says_its_would_tell_and_writes_sends_and_retries_nothing():
    launch(keep_warm="off")
    comms, said = teller(watch.OPERATOR_INTERFACE), []
    usage = FakeUsage({SID: ["claude-opus-5-6"]})
    found = watch.run(dry_run=True, now=NOW, comms=comms, rounds_api=None, cache=None,
                      usage=usage, say=said.append)
    assert said == [f"would tell director: Moxi launcher: launch r1 in slot 3 (session "
                    f"{SID}) runs on claude-opus-5-6, which usage's price table lacks. Its "
                    f"context marks are {WORDS}."]
    assert [(t.key, t.to, t.state) for t in found.told] == [
        (("unknown-model", "r1", "claude-opus-5-6"), ("director",), "would-tell")]
    assert found.data()["tells"][0]["key"] == ["unknown-model", "r1", "claude-opus-5-6"]
    assert comms.api.tells == comms.api.operators == comms.api.retried == []
    assert not watch.path().exists()
    unknown_pass(comms, usage)
    said.clear()
    again = watch.run(dry_run=True, now=NOW + 300, comms=comms, rounds_api=None,
                      cache=None, usage=usage, say=said.append)
    assert again.told == () and said == []


def test_a_dry_run_without_comms_or_recipients_says_so():
    launch(keep_warm="off", directors=())
    said = []
    found = watch.run(dry_run=True, now=NOW, comms=None, rounds_api=None, cache=None,
                      usage=FakeUsage({SID: ["claude-opus-5-6"]}), say=said.append)
    [line] = said
    assert line.startswith("would tell the operator, but comms is not available: ")
    assert [t.state for t in found.told] == ["not-sent"]


# -- the real numbers --------------------------------------------------------------------


class FetchingUsage(FakeUsage):
    """usage's interfaces 18 and 22: the fetch records the models it was asked about, and
    whether the watch's lock was free when it was asked."""

    def __init__(self, told=None, state="fetched", raises=None):
        super().__init__(told)
        self.state, self.fetch_raises, self.fetches = state, raises, []

    def fetch_unknown_prices(self, model_ids, *, env=None):
        try:
            with files.lock(watch.lock_path(), timeout_s=0):
                free = True
        except files.LockTimeout:
            free = False
        self.fetches.append((list(model_ids), free))
        if self.fetch_raises:
            raise OSError(self.fetch_raises)
        state = self.state
        return SimpleNamespace(state=state, text=lambda: f"usage said {state}",
                               as_dict=lambda: {"state": state})


def test_a_pass_has_usage_fetch_the_models_it_found_once_its_lock_is_free():
    launch(keep_warm="off")
    launch(keep_warm="off", request_id="r2", session_id=SID2)
    usage = FetchingUsage({SID: ["claude-opus-5-6", "claude-nobody-9"],
                           SID2: ["claude-opus-5-6"]})
    said = []
    found = unknown_pass(teller(watch.OPERATOR_INTERFACE), usage, say=said.append)
    assert usage.fetches == [(["claude-opus-5-6", "claude-nobody-9"], True)]
    assert found.estimated == ("claude-opus-5-6", "claude-nobody-9")
    assert found.data()["fetched"] == {"state": "fetched"}
    assert said[-1] == "launcher watch: usage said fetched"
    # a model told before is still handed on, so usage decides when it is due again
    unknown_pass(teller(watch.OPERATOR_INTERFACE), usage, now=NOW + 300)
    assert len(usage.fetches) == 2


@pytest.mark.parametrize("state", ["off", "nothing", "not-due"])
def test_a_fetch_with_nothing_to_say_adds_no_line(state):
    launch(keep_warm="off")
    usage, said = FetchingUsage({SID: ["claude-opus-5-6"]}, state=state), []
    found = unknown_pass(teller(watch.OPERATOR_INTERFACE), usage, say=said.append)
    assert not any("usage said" in line for line in said)
    assert found.fetched == {"state": state}


def test_a_failed_fetch_is_one_line_and_changes_nothing_else():
    turn_on()
    write_runs(*every_minute(30, 0))
    launch(keep_warm="off")
    usage, said = FetchingUsage({SID: ["claude-opus-5-6"]}, raises="no network"), []
    comms = teller(watch.OPERATOR_INTERFACE)
    found = unknown_pass(comms, usage, say=said.append)
    assert [line for line in said if "price fetch" in line] == [
        "launcher watch: usage's price fetch failed (no network)"]
    assert found.exit_code == 0 and found.reading is None
    assert [t.key for t in unknown_tells(comms.api)] == [
        ("unknown-model", "r1", "claude-opus-5-6")]


def test_no_model_an_older_usage_or_a_dry_run_fetches_nothing():
    launch(keep_warm="off")
    usage = FetchingUsage()
    assert unknown_pass(teller(), usage).fetched is None and usage.fetches == []
    usage.told[SID] = ["claude-opus-5-6"]
    watch.run(dry_run=True, now=NOW, comms=teller(), rounds_api=None, cache=None,
              usage=usage, say=lambda line: None)
    assert usage.fetches == []
    older = FakeUsage({SID: ["claude-opus-5-6"]})
    assert unknown_pass(teller(), older).fetched is None


# -- the context safety limit -------------------------------------------------------------


STAMPED = {"MOXI_USAGE_SAFETY_AT": "60%"}
RISE = "2026-12-02T11:00:00.000000Z"


class FakeSafety:
    """usage's interface 21: `session_safety`, from a reading per session, None for a
    launch with no safety stamp; each reading a mapping over `reading`'s defaults."""

    def __init__(self, read=None, raises=()):
        self.read, self.raises, self.asked = dict(read or {}), set(raises), []

    def session_estimates(self, session_id, *, harness=None, env=None):
        return []

    def session_safety(self, session_id, *, harness=None, env=None):
        self.asked.append((session_id, harness, dict(env or {})))
        if "MOXI_USAGE_SAFETY_AT" not in (env or {}):
            return None
        if session_id in self.raises:
            raise RuntimeError("the marks file is unreadable")
        return reading(**self.read.get(session_id, {}))


def reading(*, percent=71.4, rise=RISE, told=True, told_percent=61, words=None,
            reason=None, limit=60):
    readable = reason is None
    return SimpleNamespace(
        limit_percent=limit, lead_percent=limit + 10,
        tokens=int(percent * 2000) if readable else None,
        window=200_000 if readable else None, percent=percent if readable else None,
        words=words, is_past_lead=readable and percent >= limit + 10, rise=rise,
        told=told, told_percent=told_percent, reason=reason)


class FormTeller(PolicyTeller):
    """A teller with comms' form of a name, whose policy directs every launch."""

    NAME_RE = re.compile(r"^[A-Za-z0-9._-]+$")

    @staticmethod
    def split_tag(tag):
        name, sep, scope = tag.partition("@")
        return name, scope if sep else None


def safety_tells(api):
    return [told for told in api.tells if told.key[0] == watch.SAFETY_KEY]


def queued(notify, *, request_id="r1", runs=None, settings=None):
    """A queued job whose current run is `request_id`, notifying `notify`."""
    conn = store.connect()
    try:
        job = queue_store.add(conn, job_id="csl", by="ann", work="build", harness="any",
                              chain="csl", notify=notify, cwd="/work", brief="b",
                              settings=settings or {})
        queue_store.update(conn, job.seq, request_id=request_id,
                           runs=runs or [{"n": 1, "request_id": request_id}])
    finally:
        conn.close()


TEXT = (f"Moxi launcher: launch r1 in slot 3 (session {SID}) is at 71% of its "
        "200,000-token context window, past this machine's safety limit of 60% plus 10. ")


def test_a_launch_past_its_limit_plus_10_is_told_once_per_rise_to_its_directors():
    launch(keep_warm="off", env=STAMPED)
    comms = teller(watch.OPERATOR_INTERFACE)
    usage = FakeSafety()
    first = unknown_pass(comms, usage)
    unknown_pass(comms, usage, now=NOW + 300)
    [told] = safety_tells(comms.api)
    assert told.key == ("context-safety", "r1", SID, RISE)
    assert (told.module, told.name, told.to) == ("launcher", "console", ["director"])
    assert told.text == TEXT + "The session itself was told at 61%."
    assert [t.key for t in first.told] == [told.key]
    assert usage.asked[0] == (SID, "claude", STAMPED)
    usage.read[SID] = {"rise": "2026-12-02T12:01:00.000000Z"}
    unknown_pass(comms, usage, now=NOW + 600)
    assert [t.key[3] for t in safety_tells(comms.api)] == [
        RISE, "2026-12-02T12:01:00.000000Z"]


def test_under_the_limit_plus_10_or_with_no_stamp_nothing_is_told():
    launch(keep_warm="off", env=STAMPED)
    launch(keep_warm="off", request_id="r2", session_id=SID2)
    comms = teller(watch.OPERATOR_INTERFACE)
    usage = FakeSafety({SID: {"percent": 69.9}, SID2: {}})
    assert unknown_pass(comms, usage).told == ()
    assert comms.api.tells == comms.api.operators == []


def test_the_lead_is_told_once_whether_the_session_is_told_before_or_after_the_pass():
    launch(keep_warm="off", env=STAMPED)
    comms = teller(watch.OPERATOR_INTERFACE)
    usage = FakeSafety({SID: {"told": False, "told_percent": None}})
    unknown_pass(comms, usage)
    usage.read[SID] = {"told": True}
    unknown_pass(comms, usage, now=NOW + 300)
    [told] = safety_tells(comms.api)
    assert told.text == TEXT + "The session itself has not been told yet."


@pytest.mark.parametrize("told, last", [
    (True, "The session itself was told at 61%."),
    (False, "The session itself has not been told yet."),
    (None, "Whether the session was told can't be read.")])
def test_the_last_sentence_says_whether_the_session_was_told(told, last):
    launch(keep_warm="off", env=STAMPED)
    comms = teller(watch.OPERATOR_INTERFACE)
    unknown_pass(comms, FakeSafety({SID: {"told": told}}))
    [found] = safety_tells(comms.api)
    assert found.text == TEXT + last


def test_an_assumed_window_s_words_follow_it():
    words = "estimated from an assumed 200,000-token window; for the real numbers run x"
    launch(keep_warm="off", env=STAMPED)
    comms = teller(watch.OPERATOR_INTERFACE)
    unknown_pass(comms, FakeSafety({SID: {"words": words}}))
    [found] = safety_tells(comms.api)
    assert f"context window ({words}), past this machine's" in found.text


def test_a_cycle_key_then_the_file_s_and_no_second_tell_after_a_watch_restart():
    launch(keep_warm="off", env=STAMPED)
    comms = teller(watch.OPERATOR_INTERFACE)
    usage = FakeSafety({SID: {"rise": "cycle-1", "told": None}})
    unknown_pass(comms, usage)
    usage.read[SID] = {}
    unknown_pass(comms, usage, now=NOW + 300)
    watch.path().unlink(missing_ok=True)
    unknown_pass(comms, usage, now=NOW + 600)
    assert [t.key[3] for t in safety_tells(comms.api)] == ["cycle-1", RISE]


@pytest.mark.parametrize("settings", [{}, {"notify_on": "failed"}],
                         ids=["notify", "notify-on-failed"])
def test_a_queued_run_tells_its_job_s_notify_name_alone(settings):
    config.set_value("launcher", "relaunch.fallback", value="queue-owner", by="test")
    launch(keep_warm="off", env=STAMPED, directors=("director",))
    queued("fleet-helper", settings=settings)
    comms = watch.Comms(FormTeller(), watch.OPERATOR_INTERFACE)
    unknown_pass(comms, FakeSafety())
    [told] = safety_tells(comms.api)
    assert told.to == ["fleet-helper"]


def test_an_earlier_run_of_a_job_tells_its_notify_name():
    launch(keep_warm="off", env=STAMPED)
    queued("fleet-helper", request_id="r9",
           runs=[{"n": 1, "request_id": "r1"}, {"n": 2, "request_id": "r9"}])
    comms = watch.Comms(FormTeller(), watch.OPERATOR_INTERFACE)
    unknown_pass(comms, FakeSafety())
    assert [t.to for t in safety_tells(comms.api)] == [["fleet-helper"]]


@pytest.mark.parametrize("notify, said", [
    ("rounds-lead", "notifies the run itself"),
    ("no such name!", "notifies 'no such name!', which is no comms name"),
    ("", None),
    (None, None)], ids=["the-run-itself", "malformed", "empty", "none"])
def test_a_job_with_no_usable_notify_name_falls_to_the_directors(notify, said):
    # An empty name is a job whose end goes to comms' queue owner: the queue owner
    # isn't told of its context, its directors are.
    config.set_value("launcher", "relaunch.fallback", value="queue-owner", by="test")
    launch(keep_warm="off", env=STAMPED)
    queued(notify)
    comms, lines = watch.Comms(FormTeller(), watch.OPERATOR_INTERFACE), []
    unknown_pass(comms, FakeSafety(), say=lines.append)
    [told] = safety_tells(comms.api)
    assert told.to == ["director", "policy-lead", "queue-owner"]
    mine = [line for line in lines if line.startswith("launcher watch:")]
    assert mine == ([] if said is None else [
        f"launcher watch: launch r1's job csl {said}; its directors are told of its "
        "context"])


def test_a_run_its_job_s_runs_don_t_hold_is_told_of_as_any_other_launch():
    # A run that relaunched itself inside a queued run has a request id of its own.
    launch(keep_warm="off", env=STAMPED, request_id="r2", session_id=SID2)
    queued("fleet-helper", request_id="r1")
    comms = teller(watch.OPERATOR_INTERFACE)
    unknown_pass(comms, FakeSafety({SID2: {}}))
    [told] = safety_tells(comms.api)
    assert told.key[1] == "r2" and told.to == ["director"]


def test_with_no_lead_the_operator_s_copy_goes_unrung():
    launch(keep_warm="off", env=STAMPED, directors=())
    comms = teller(watch.OPERATOR_INTERFACE)
    unknown_pass(comms, FakeSafety())
    assert safety_tells(comms.api) == []
    [copy] = comms.api.operators
    assert copy.key == ("context-safety", "r1", SID, RISE) and copy.ring is False
    assert copy.text == TEXT + "The session itself was told at 61%."
    assert copy.ring_line == ("Moxi launcher: launch r1 is past its context safety "
                              "limit; details in comms")


def test_a_policy_director_hears_beside_the_launch_s_own():
    launch(keep_warm="off", env=STAMPED, directors=())
    comms = watch.Comms(PolicyTeller(), watch.OPERATOR_INTERFACE)
    unknown_pass(comms, FakeSafety())
    assert [t.to for t in safety_tells(comms.api)] == [["policy-lead"]]


def test_an_unreadable_session_is_one_line_and_nothing_kept():
    launch(keep_warm="off", env=STAMPED)
    launch(keep_warm="off", env=STAMPED, request_id="r2", session_id=SID2)
    comms, lines = teller(watch.OPERATOR_INTERFACE), []
    usage = FakeSafety({SID2: {"reason": "copilot has no reader"}}, raises={SID})
    found = unknown_pass(comms, usage, say=lines.append)
    assert found.told == () and comms.api.tells == comms.api.operators == []
    assert sorted(line for line in lines if line.startswith("launcher watch:")) == [
        "launcher watch: launch r1's context can't be read (the marks file is unreadable)",
        "launcher watch: launch r2's context can't be read (copilot has no reader)"]
    assert found.exit_code == 0


def test_without_usage_at_interface_21_nothing_is_read():
    launch(keep_warm="off", env=STAMPED)
    comms = teller(watch.OPERATOR_INTERFACE)
    found = unknown_pass(comms, FakeUsage())
    assert found.told == () and comms.api.tells == []


@pytest.mark.parametrize("later, sent_after", [
    ({"percent": 65.0}, False),
    ({"rise": "2026-12-02T12:01:00.000000Z", "percent": 65.0}, False),
    ({"rise": "2026-12-02T12:01:00.000000Z"}, False),
    ({"reason": "the transcript is gone"}, True),
    ({}, True)], ids=["under", "new-rise-under", "new-rise", "unreadable", "still-past"])
def test_a_kept_tell_is_rechecked_before_it_goes(later, sent_after, monkeypatch):
    launch(keep_warm="off", env=STAMPED)
    comms, sent = real_or_kept_teller(monkeypatch)
    usage = FakeSafety()
    unknown_pass(comms, usage)
    assert sent() == []
    usage.read[SID] = later
    unknown_pass(comms, usage, now=NOW + 300)
    first = [("director",)] if sent_after else []
    # A new rise past the mark is a tell of its own, besides the kept one's end.
    if later == {"rise": "2026-12-02T12:01:00.000000Z"}:
        unknown_pass(comms, usage, now=NOW + 600)
        assert sent() == [("director",)]
    else:
        assert sent() == first


def test_a_dry_run_says_its_would_tell_and_sends_nothing():
    launch(keep_warm="off", env=STAMPED)
    comms, said = teller(watch.OPERATOR_INTERFACE), []
    found = watch.run(dry_run=True, now=NOW, comms=comms, rounds_api=None, cache=None,
                      usage=FakeSafety(), say=said.append)
    assert said == ["would tell director: " + TEXT + "The session itself was told at 61%."]
    assert [(t.key, t.to, t.state) for t in found.told] == [
        (("context-safety", "r1", SID, RISE), ("director",), "would-tell")]
    assert comms.api.tells == comms.api.operators == comms.api.retried == []
    unknown_pass(comms, FakeSafety())
    said.clear()
    again = watch.run(dry_run=True, now=NOW + 300, comms=comms, rounds_api=None,
                      cache=None, usage=FakeSafety(), say=said.append)
    assert again.told == () and said == []
