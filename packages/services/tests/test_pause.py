"""`moxi services pause` and `resume`: which timers each caller may pause, who made each
entry, what the operator is told of, and what reads a pause."""

from __future__ import annotations

import json
import time
from pathlib import Path

import moxi.config
import pytest
from moxi import units

from fake_units import Unit
from moxi_services import acts, approvals, cli, lifecycle, store, verdict, watch
from moxi_services.approvals import PERSON

NOTES = '''
SUMMARY = "notes"
DAEMONS = {"sync": {"command": "moxi-notes-sync", "doc": "keep notes in sync"}}
TIMERS = {"snapshot": {"command": "moxi-notes-snapshot", "every": "5m",
                       "switch": "snapshot.enabled", "doc": "commit a snapshot"}}
UNITS_FROM = "moxi_notes.more:declared"
'''

# A timer with no switch, as the launcher's watch is: declared at run time.
NOTES_MORE = '''
def declared():
    return {"timers": {"tidy": {"argv": ["/bin/true"], "every": "1h", "doc": "no switch"}}}
'''


@pytest.fixture
def notes(site, fake, monkeypatch):
    site.module("notes", NOTES)
    site.write("moxi_notes/more.py", NOTES_MORE)
    fake.modules[("notes", "sync")] = Unit("daemon", enabled=True, active=True)
    fake.modules[("notes", "snapshot")] = Unit("timer", enabled=True)
    fake.modules[("notes", "tidy")] = Unit("timer", enabled=True)
    switch = {"snapshot.enabled": True}
    monkeypatch.setattr(moxi.config, "set_value",
                        lambda module, key, value, *, by: switch.__setitem__(key, value) or [])
    from moxi_services import state

    monkeypatch.setattr(state, "switch_on", lambda module, key: switch.get(key))
    return switch


@pytest.fixture
def agent_as(person, monkeypatch):
    """Act as an agent named `name` (comms) with `session`: `agent_as("a", "s1")`."""
    def become(name: str | None, session: str | None = None) -> None:
        person["answer"] = False
        if name is None:
            monkeypatch.setattr(approvals, "asker",
                                lambda: (approvals.NO_SESSION, store.ASKER_NONE))
        else:
            monkeypatch.setattr(approvals, "asker", lambda: (name, store.ASKER_COMMS))
        if session is None:
            monkeypatch.delenv("CLAUDE_CODE_SESSION_ID", raising=False)
        else:
            monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", session)
    return become


def entries(module="notes", name="tidy"):
    return units.pauses(module, name)


def codes(outcomes):
    return [o.code for o in outcomes]


def owed():
    return [m.subject for m in store.read_messages()]


# --- which timers ---------------------------------------------------------------------

def test_an_agent_pauses_a_module_timer_with_no_switch(notes, agent_as):
    agent_as("lead-a", "s1")
    out = acts.pause(["notes/tidy"], for_s=600)
    assert codes(out) == [0], out
    [entry] = entries()
    assert entry["by"] == {"name": "lead-a", "comms": "lead-a", "session": "s1"}
    assert entry["until"] == pytest.approx(time.time() + 600, abs=5)
    assert units.pause_of("notes", "tidy").level == "off"


def test_a_timer_on_and_never_approved_is_refused_and_nothing_is_paused(notes, agent_as):
    agent_as("lead-a")
    out = acts.pause(["notes/tidy", "notes/snapshot"])
    assert 3 in codes(out)
    refused = next(o for o in out if o.id == "notes/snapshot")
    assert "not approved" in refused.lines[0]
    assert refused.fix.startswith("moxi services enable notes/snapshot")
    assert entries() == [] and entries(name="snapshot") == []


def test_an_approved_timer_is_paused_and_one_changed_since_is_refused(notes, agent_as,
                                                                      monkeypatch):
    assert acts.enable("notes/snapshot", caller=PERSON).code == 0
    agent_as("lead-a")
    assert codes(acts.pause(["notes/snapshot"])) == [0]
    assert acts.resume(["notes/snapshot"])[0].code == 0
    monkeypatch.setattr(approvals, "read_digest",
                        lambda row, **k: approvals.Digest("another", ("x",)))
    out = acts.pause(["notes/snapshot"])
    assert codes(out)[0] == 3 and "changed since" in out[0].lines[0]


def test_an_off_timer_is_paused_and_said_to_be_off(notes, agent_as):
    notes["snapshot.enabled"] = False
    agent_as("lead-a")
    [out] = acts.pause(["notes/snapshot"])
    assert out.code == 0 and "is off" in out.lines[-1]


@pytest.mark.parametrize("ident, words", [("notes/sync", "is a daemon"),
                                          ("services/approvals", "approval watch")])
def test_a_daemon_and_the_watch_are_refused_to_everyone(notes, ident, words):
    acts.pause(["notes/tidy"])  # the watch is declared while a pause stands
    out = acts.pause([ident])
    assert out[0].code == 3 and words in out[0].lines[0]


def test_the_operator_pauses_a_timer_that_was_never_approved(notes):
    assert codes(acts.pause(["notes/snapshot"], keep="checking")) == [0]
    [entry] = entries(name="snapshot")
    assert entry["by"] == acts.BY_OPERATOR and entry["until"] is None
    assert owed() == []  # the operator's own kept pause is told to nobody


# --- who made it ----------------------------------------------------------------------

def test_two_makers_each_end_their_own(notes, agent_as):
    agent_as("lead-a")
    acts.pause(["notes/tidy"], for_s=7200)
    agent_as("lead-b")
    acts.pause(["notes/tidy"], for_s=600)
    assert len(entries()) == 2
    [done] = acts.resume(["notes/tidy"])
    assert done.code == 0 and any("lead-a" in line for line in done.lines)
    [entry] = entries()
    assert entry["by"]["name"] == "lead-a"
    [again] = acts.resume(["notes/tidy"])
    assert again.code == 3 and "no pause of it to end" in again.lines[0]
    assert any("lead-a" in line for line in again.lines)


def test_a_second_pause_moves_the_makers_own_end_earlier(notes, agent_as):
    agent_as("lead-a")
    acts.pause(["notes/tidy"], for_s=7200)
    acts.pause(["notes/tidy"], for_s=60)
    [entry] = entries()
    assert entry["until"] == pytest.approx(time.time() + 60, abs=5)


def test_another_makers_shorter_pause_leaves_the_longer_one_in_place(notes, agent_as):
    agent_as("lead-a")
    acts.pause(["notes/tidy"], for_s=7200)
    longer = entries()
    agent_as("lead-b")
    acts.pause(["notes/tidy"], for_s=60)
    assert len(entries()) == 2
    acts.resume(["notes/tidy"])
    assert entries() == longer


def test_the_same_session_is_the_same_maker_when_comms_cant_be_read(notes, agent_as):
    agent_as("lead-a", "s1")
    acts.pause(["notes/tidy"])
    agent_as(None, "s1")
    assert acts.resume(["notes/tidy"])[0].code == 0
    assert entries() == []


def test_a_caller_known_only_by_its_session_is_named_by_it(notes, agent_as):
    agent_as(None, "s1")
    acts.pause(["notes/tidy"])
    agent_as(None, "s2")
    [out] = acts.resume(["notes/tidy"])
    assert out.code == 3 and "session s1, until" in out.lines[1]


def test_callers_with_no_session_count_as_one(notes, agent_as):
    agent_as(None)
    acts.pause(["notes/tidy"])
    assert acts.resume(["notes/tidy"])[0].code == 0 and entries() == []


def test_a_session_of_another_harness_is_read_from_the_core_rows(monkeypatch):
    monkeypatch.setenv("CODEX_THREAD_ID", "t-9")
    assert acts.session_id("codex") == "t-9"
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "c-1")
    assert acts.session_id("codex") == "c-1"


def test_kept_pauses_end_by_resume_kept_but_never_the_operators(notes, agent_as):
    acts.pause(["notes/tidy"], keep="the operator's")
    agent_as("lead-a")
    acts.pause(["notes/tidy"], keep="install stopped at exit 12")
    assert "notes/tidy is kept off" in owed()
    agent_as("lead-b")
    assert acts.resume(["notes/tidy"])[0].code == 3
    assert acts.resume(["notes/tidy"], kept=True)[0].code == 0
    [entry] = entries()
    assert entry["by"] == acts.BY_OPERATOR


def test_the_operators_resume_ends_every_entry(notes, agent_as, person):
    agent_as("lead-a")
    acts.pause(["notes/tidy"], keep="why")
    person["answer"] = True
    assert acts.resume(["notes/tidy"])[0].code == 0 and entries() == []


def test_nothing_standing_says_so_and_exits_0(notes, agent_as):
    agent_as("lead-a")
    [out] = acts.resume(["notes/tidy"])
    assert out.code == 0 and "is not paused" in out.lines[0]


def test_an_unreadable_record_is_refused_to_an_agent_and_emptied_by_the_operator(
        notes, agent_as, person):
    acts.pause(["notes/tidy"], keep="to find the file")
    path = Path(units.pause_of("notes", "tidy").file)
    path.write_text("{half")
    agent_as("lead-a")
    [out] = acts.resume(["notes/tidy"])
    assert out.code == 3 and str(path) in out.lines[0]
    assert "moxi services resume notes/tidy" in out.fix
    assert acts.pause(["notes/tidy"])[0].code == 3
    person["answer"] = True
    assert acts.resume(["notes/tidy"])[0].code == 0
    assert json.loads(path.read_text()) == {"entries": []}


# --- the end, and the telling ---------------------------------------------------------

def _past(timer="tidy", **by):
    units.put_pause("notes", timer, until=time.time() - 30, by=by or {"name": "lead-a"},
                    why="an update", at=time.time() - 90)


def test_a_pause_that_ran_out_is_told_before_it_is_removed(notes):
    store.write(lambda conn: None)
    _past()
    acts.end_run_out([])
    assert owed() == ["the pause of notes/tidy ran out"] and entries() == []


def test_a_resume_after_the_end_tells_of_it_first(notes, agent_as):
    agent_as("lead-a")
    store.write(lambda conn: None)
    _past(**{"name": "lead-a", "comms": "lead-a"})
    [out] = acts.resume(["notes/tidy"])
    assert out.code == 0 and "had run out" in out.lines[0]
    assert owed() == ["the pause of notes/tidy ran out"]


def test_the_cli_resume_says_that_the_callers_own_pause_had_run_out(notes, agent_as,
                                                                    capsys):
    agent_as("lead-a")
    store.write(lambda conn: None)
    _past(**{"name": "lead-a", "comms": "lead-a"})
    assert cli.main(["resume", "notes/tidy"]) == 0
    said = capsys.readouterr().out
    assert "your pause had run out at" in said and "have gone on since then" in said
    assert "is ended" not in said and "is not paused" not in said
    assert owed() == ["the pause of notes/tidy ran out"] and entries() == []


def test_the_cli_resume_names_both_the_callers_run_out_pause_and_the_one_that_holds(
        notes, agent_as, capsys):
    agent_as("lead-b")
    acts.pause(["notes/tidy"], for_s=600)
    agent_as("lead-a")
    _past(**{"name": "lead-a", "comms": "lead-a"})
    assert cli.main(["resume", "notes/tidy"]) == 0
    said = capsys.readouterr().out
    assert "your pause had run out at" in said and "have gone on" not in said
    assert "others still hold its runs" in said and "lead-b, until" in said
    assert owed() == ["the pause of notes/tidy ran out"]
    assert [e["by"]["name"] for e in entries()] == ["lead-b"]


def test_a_resume_through_the_cli_tells_of_another_makers_run_out_pause_too(notes,
                                                                          agent_as):
    store.write(lambda conn: None)
    _past(**{"name": "lead-b", "comms": "lead-b"})
    agent_as("lead-a")
    assert cli.main(["resume", "notes/tidy"]) == 0
    assert owed() == ["the pause of notes/tidy ran out"] and entries() == []


def test_a_ran_out_pause_of_an_off_timer_or_the_operators_is_dropped_silently(notes):
    store.write(lambda conn: None)
    notes["snapshot.enabled"] = False
    _past("snapshot")
    _past(**acts.BY_OPERATOR)
    acts.end_run_out([])
    assert owed() == [] and entries() == [] and entries(name="snapshot") == []


class Killed(BaseException):
    """The process ends here: nothing after the step runs, and nothing catches it."""


def killed_after(monkeypatch, where, name):
    """Let `where.name` do its work once, then end the process."""
    real = getattr(where, name)

    def call(*args, **kwargs):
        real(*args, **kwargs)
        raise Killed

    monkeypatch.setattr(where, name, call)
    return lambda: monkeypatch.setattr(where, name, real)


def test_a_pause_killed_once_its_entry_is_written_still_holds_and_ends(
        notes, agent_as, monkeypatch):
    agent_as("lead-a")
    back = killed_after(monkeypatch, acts.units, "put_pause")
    with pytest.raises(Killed):
        acts.pause(["notes/tidy", "notes/tidy"], for_s=600)
    back()
    assert len(entries()) == 1 and units.pause_of("notes", "tidy").level == "off"
    assert acts.resume(["notes/tidy"])[0].code == 0 and entries() == []


@pytest.mark.parametrize("ends", ["resume", "end_run_out"])
def test_a_kill_between_the_telling_and_the_removal_tells_twice_never_not_at_all(
        notes, agent_as, monkeypatch, ends):
    agent_as("lead-a")
    store.write(lambda conn: None)
    _past(**{"name": "lead-a", "comms": "lead-a"})

    def act():
        return acts.resume(["notes/tidy"]) if ends == "resume" else acts.end_run_out([])

    back = killed_after(monkeypatch, acts, "_owe_ran_out")
    with pytest.raises(Killed):
        act()
    back()
    assert owed() == ["the pause of notes/tidy ran out"] and len(entries()) == 1
    act()
    assert owed() == ["the pause of notes/tidy ran out"] * 2 and entries() == []


def test_a_resume_killed_once_the_entry_is_gone_leaves_nothing_to_end(notes, agent_as,
                                                                     monkeypatch):
    agent_as("lead-a")
    acts.pause(["notes/tidy"])
    back = killed_after(monkeypatch, acts.units, "end_pauses")
    with pytest.raises(Killed):
        acts.resume(["notes/tidy"])
    back()
    assert entries() == []
    [out] = acts.resume(["notes/tidy"])
    assert out.code == 0 and "is not paused" in out.lines[0]


def test_a_kept_pause_whose_telling_fails_is_named_as_paused(notes, agent_as, monkeypatch):
    from moxi_services import told

    agent_as("lead-a")

    def fails(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(told, "pause_kept", fails)
    [out] = acts.pause(["notes/tidy"], keep="why")
    assert out.code == 1 and "disk full" in out.lines[0]
    assert "paused already: notes/tidy" in out.lines[0]
    assert out.fix.startswith("moxi services resume") and len(entries()) == 1


# --- turning on and writing units while paused ----------------------------------------

def test_an_agents_and_the_operators_enable_leave_the_pause_standing(notes, agent_as):
    assert acts.enable("notes/snapshot", caller=PERSON).code == 0
    agent_as("lead-a")
    acts.pause(["notes/snapshot"])
    before = entries(name="snapshot")
    for caller in (approvals.other("lead-b", None, store.ASKER_COMMS), PERSON):
        done = acts.enable("notes/snapshot", caller=caller)
        assert done.code == 0 and "its runs wait" in done.lines[-1], done
        assert entries(name="snapshot") == before


def test_a_run_by_hand_of_a_paused_timer_is_refused(notes, fake):
    acts.pause(["notes/tidy"])
    out = acts.start("notes/tidy")
    assert out.code == 3 and "is paused" in out.lines[0]
    assert "moxi services resume notes/tidy" in out.fix
    assert fake.acts() == []


def test_a_pause_record_keeps_the_watch_declared(notes):
    acts.pause(["notes/tidy"])
    assert watch.declared_name() == store.WATCH_NAME
    acts.resume(["notes/tidy"])
    assert watch.declared_name() is None


def test_uninstalling_services_ends_every_pause(notes, agent_as):
    agent_as("lead-a")
    acts.pause(["notes/tidy"], keep="kept")
    assert lifecycle.end_pauses() == ["notes/tidy: its pause is ended (made by lead-a)"]
    assert entries() == []


# --- what reads it --------------------------------------------------------------------

def test_a_paused_line_is_no_failure_and_an_unreadable_pause_names_its_file():
    assert verdict.run_of({"result": "paused", "exit": 0}).failed is False
    found = verdict.run_of({"result": "unreadable", "exit": 3, "pause_file": "/p/x.json"})
    assert found.failed and "/p/x.json" in found.text


def test_a_paused_timer_reads_as_its_pause(notes):
    from moxi_services import rows

    acts.pause(["notes/tidy"], keep="checking")
    row = next(r for r in rows.module_rows(["notes"])[0] if r.name == "tidy")
    st = units.UnitState("notes", "tidy", "timer", "systemd", "active", enabled=True,
                         pause=units.pause_of("notes", "tidy"))
    found = verdict.judge(row, st, is_enabled=True)
    assert (found.state, found.cause) == ("warn", "paused")
    assert found.fix == "moxi services resume --kept notes/tidy"


@pytest.mark.parametrize("text, seconds", [("1m", 60), ("90m", 5400), ("24h", 86400)])
def test_for_takes_minutes_and_hours_within_a_day(text, seconds):
    assert acts.pause_seconds(text) == seconds


@pytest.mark.parametrize("text", ["0m", "25h", "1d", "", "h"])
def test_for_refuses_other_lengths(text):
    with pytest.raises(Exception, match="from 1m to 24h"):
        acts.pause_seconds(text)


def test_the_cli_pauses_and_resumes(notes, capsys):
    assert cli.main(["pause", "notes/tidy", "--for", "30m"]) == 0
    assert "paused until" in capsys.readouterr().out
    assert cli.main(["resume", "notes/tidy"]) == 0
    assert entries() == []
    assert cli.main(["pause", "notes/tidy", "--for", "2d"]) == 2

