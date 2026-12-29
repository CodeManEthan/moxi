"""A self relaunch of a session that runs old Moxi code: the windows it waits by, the ends
that send it nothing, and the job's own held code. The arm, the job (on a thread, as the
arm starts it) and a session that keeps turns' rules for a delivery; every clock the job
and the store read moves by the rig's `later_s`, never by waiting."""

from __future__ import annotations

import base64
import hashlib
import importlib
import importlib.metadata
import os
import sqlite3
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi import modules, proc
from moxi_dev.testing import PROC_WAIT_S, wait_for
from test_relaunch_called_off import LONG_AGO, SETTINGS, SID, Answer, Comms, Session, Slots

from moxi_launcher import job, notices, oldcode, quiet, relaunch, selfrecycle, store

MINUTE = 60.0
#: The rig's settings, with today's person window.
OLD_SETTINGS = {**SETTINGS, "relaunch.person_s": 120}
#: The `code` answers a session or the job's own look gives.
OLD = {"state": "old", "packages": ["launcher"], "since": 1_800_000_000.0, "why": None,
       "asked": [], "asks": True}
CURRENT = {"state": "current", "packages": [], "since": None, "why": None}
COMPARED = {"state": "unknown", "packages": [], "since": None,
            "why": "a Moxi update is being compared"}
WRITTEN = {"state": "unknown", "packages": [], "since": None,
           "why": "a Moxi update may still be being written"}
EDITABLE = {"state": "unknown", "packages": [], "since": None,
            "why": "editable Moxi install: launcher"}
#: The session's states that are today's: no `code` (a turns from before it), a read that
#: fails, current, and unknown for a reason that is no update.
TODAY = ["none", "unread", "current", "editable"]
CODES = {"old": OLD, "current": CURRENT, "editable": EDITABLE, "compared": COMPARED,
         "none": None, "unread": None}


class OldSession(Session):
    """The rig's session, with its `session` answer: `code` (None: none sent), and the
    session id its facts give."""

    def __init__(self, number):
        super().__init__(number)
        self.code = None
        self.unread = False
        self.current_id = SID
        self.exit_refusal = None

    def refresh(self):
        with self.lock:
            if self.gone or self.unread:
                raise RuntimeError("the endpoint did not answer session")
            info = {"session_id": self.current_id}
            if self.code is not None:
                info["code"] = dict(self.code)
            return info

    def facts(self):
        found = super().facts()
        found.session_id = self.current_id
        return found

    def command(self, name, *, if_turn_number=None):
        if self.exit_refusal is not None:
            return Answer("refused", self.exit_refusal)
        return super().command(name, if_turn_number=if_turn_number)


class RigSlots(Slots):
    """The one slot, its pane's client activity (a wall time, or None) and, at
    `dialog`, an exit dialog that stays up until it is answered."""

    def __init__(self, start, session):
        super().__init__(start)
        self.session = session
        self.activity_at = None
        self.activity_after_exit = False
        self.dialog = False
        self.answered = 0

    def pane_use(self, slot):
        active = self.activity_at
        if self.activity_after_exit and not self.session.exits:
            active = None
        return SimpleNamespace(pane_id="%9", pane_in_mode=False, client_activity=active,
                               pane_activity=None)

    def wait_ended(self, slot, *, pane_id, timeout_s):
        if self.dialog:
            return SimpleNamespace(ended=False, gone=False, dead_status=None)
        return super().wait_ended(slot, pane_id=pane_id, timeout_s=timeout_s)

    def read_screen(self, slot, screens):
        return SimpleNamespace(dead=False, screen=screens[0], full=True, why="")

    def answer_screen(self, slot, screen, *, wait_s):
        self.answered += 1
        return SimpleNamespace(outcome="ended", why="", capture=None)


class Own:
    """The job's own held code: each look the next of `answers`, then `after`. `landed`
    runs once, as the first `old` answer is given."""

    def __init__(self, after=CURRENT):
        self.answers, self.after, self.looks = [], after, 0
        self.landed = None

    def look(self):
        self.looks += 1
        found = self.answers.pop(0) if self.answers else self.after
        if found is not None and found.get("state") == "old" and self.landed is not None:
            landed, self.landed = self.landed, None
            landed()
        return found


class Rig:
    """A launch whose agent asks for its relaunch, a session whose code the test sets, and
    the job's own look."""

    def __init__(self, tmp_path, conn):
        self.conn, self.db = conn, tmp_path / "launcher.db"
        self.session, self.comms = OldSession(number=3), Comms()
        self.turns = SimpleNamespace(find=lambda **_kw: self.session)
        self.slots = RigSlots(self._job, self.session)
        self.handoff = tmp_path / "handoff.md"
        self.later_s = 0.0
        self.settings = dict(OLD_SETTINGS)
        self.own = Own()
        self.check = lambda request: None
        self.go = threading.Event()
        self.go.set()
        self.jobs, self.results, self.errors = {}, {}, []

    def now(self):
        return time.time() + self.later_s

    def _job(self, run_id):
        self.go.wait(PROC_WAIT_S)
        conn = store.connect(self.db)
        try:
            runner = job.RelaunchJob(
                conn, run_id, turns=self.turns, slots_api=self.slots, comms=self.comms,
                sessions=None, cache=None, settings=self.settings, own_code=self.own,
                check=lambda request: self.check(request), wall=self.now,
                launch=lambda request: SimpleNamespace(
                    state="started", reason=None, line="launched", base="row", finding=None,
                    outcome=SimpleNamespace(outcome="sent"), request_id="r2", session_id=None))
            self.jobs[run_id] = runner
            self.results[run_id] = runner.go()
        except BaseException as exc:  # noqa: BLE001  (the test asserts none came out of go)
            self.errors.append(exc)
        finally:
            conn.close()

    def arm(self):
        self.handoff.write_text("state of the work; next step", encoding="utf-8")
        armed = relaunch.arm_self(str(self.handoff), conn=self.conn, turns=self.turns,
                                  slots_api=self.slots, settings=self.settings,
                                  sessions=None, caller_env=dict(os.environ),
                                  check=lambda request: None)
        assert armed.data["outcome"] == "armed"
        return armed

    def ask(self):
        return self.arm().run.run_id

    def asked_by_person(self):
        """A person opens turn 4, the agent asks in it, and the turn ends."""
        self.session.start()
        run_id = self.ask()
        self.session.end()
        return run_id

    def asked_at_work(self):
        """A delivery opens turn 4, the agent asks in it, and the turn ends."""
        self.session.start(by=object())
        run_id = self.ask()
        self.session.end()
        return run_id

    def run(self, run_id):
        return store.get_run(self.conn, run_id)

    def events(self, run_id):
        return store.run_events(self.conn, run_id)

    def kinds(self, run_id):
        return [event.kind for event in self.events(run_id)]

    def ended(self, run_id):
        wait_for(lambda: not self.run(run_id).open, PROC_WAIT_S)
        found = self.run(run_id)
        return found.outcome, found.word

    def job_done(self, run_id):
        wait_for(lambda: self.slots.job(f"relaunch-{run_id}") is None, PROC_WAIT_S)

    def waiting_on(self, run_id, word):
        """Once the run's wait has said `word`."""
        wait_for(lambda: any(e.kind == "wait" and e.detail.get("word") == word
                             for e in self.events(run_id)), PROC_WAIT_S)

    def nothing_sent(self):
        return self.session.notes == [] and self.comms.sent == []


@pytest.fixture
def passes(monkeypatch):
    """How many times a job's wait has waited on its watch: a pass of the wait each."""
    count = [0]
    real = quiet.Watch.wait

    def counted(self, seen, timeout):
        count[0] += 1
        return real(self, seen, timeout)

    monkeypatch.setattr(quiet.Watch, "wait", counted)

    def more(n=3):
        """Return once the wait has taken `n` more passes."""
        start = count[0]
        wait_for(lambda: count[0] >= start + n, PROC_WAIT_S)

    return more


def make_rig(tmp_path, monkeypatch, values):
    real = modules.available
    monkeypatch.setattr(modules, "available", lambda name: name != "notes" and real(name))
    monkeypatch.setattr(job, "POLL_S", 0.05)
    conn = store.connect(tmp_path / "launcher.db")
    store.insert(conn, request_id="r1", by="ann", harness="claude", target="slot",
                 cwd="/work", values={"model": "opus", "recycle_at_limit": "relaunch",
                                      "warn_at": "2x", **values},
                 argv=["claude"], env={}, posture="operator", session_id=SID, slot="3",
                 identity=None)
    store.set_facts(conn, "r1", pane_id="%9")
    ident = proc.identity(os.getpid())
    conn.execute("UPDATE launches SET endpoint = ? WHERE request_id = 'r1'",
                 (f"{ident.pid}@{ident.started:.6f}",))
    conn.execute("UPDATE session_ids SET seen_at = ? WHERE request_id = 'r1'", (LONG_AGO,))
    found = Rig(tmp_path, conn)
    monkeypatch.setattr(store, "now", lambda: store.stamp(
        datetime.fromtimestamp(found.now(), timezone.utc)))
    return found


def close_rig(found):
    found.go.set()
    found.session.go_away()
    for run_id in list(found.jobs):
        found.job_done(run_id)
    found.conn.close()
    assert found.errors == []


@pytest.fixture
def rig(tmp_path, monkeypatch):
    found = make_rig(tmp_path, monkeypatch, {"director": ["boss"]})
    yield found
    close_rig(found)


@pytest.fixture
def lone_rig(tmp_path, monkeypatch):
    """A launch with no director, and a fallback set."""
    found = make_rig(tmp_path, monkeypatch, {})
    found.settings["relaunch.fallback"] = "fallback"
    yield found
    close_rig(found)


def set_code(rig, state):
    rig.session.code = CODES[state]
    rig.session.unread = state == "unread"


# -- the windows ---------------------------------------------------------------------------


@pytest.mark.parametrize("state", ["old", *TODAY])
@pytest.mark.parametrize("starts", ["while-asked", "after-the-end"])
def test_a_persons_turn_holds_an_old_session_three_minutes_from_its_end(rig, passes, state,
                                                                        starts):
    set_code(rig, state)
    if starts == "after-the-end":
        rig.go.clear()
    run_id = rig.asked_by_person()
    rig.go.set()
    holds, goes = (2.5 * MINUTE, 4 * MINUTE) if state == "old" else (1 * MINUTE, 3 * MINUTE)
    rig.waiting_on(run_id, "person")
    rig.later_s = holds
    passes()
    assert rig.run(run_id).open and rig.session.exits == []
    rig.later_s = goes
    assert rig.ended(run_id) == ("relaunched", None)
    assert rig.session.exits == [4]
    assert (oldcode.OLD_CODE in rig.kinds(run_id)) is (state == "old")


@pytest.mark.parametrize("state", ["old", *TODAY])
def test_a_clients_activity_holds_an_old_session_three_minutes(rig, passes, state):
    set_code(rig, state)
    rig.slots.activity_at = time.time()
    run_id = rig.asked_at_work()
    holds, goes = (2.5 * MINUTE, 4 * MINUTE) if state == "old" else (1 * MINUTE, 3 * MINUTE)
    rig.waiting_on(run_id, "person")
    rig.later_s = holds
    passes()
    assert rig.run(run_id).open and rig.session.exits == []
    rig.later_s = goes
    assert rig.ended(run_id) == ("relaunched", None)


@pytest.mark.parametrize("state", ["old", *TODAY])
def test_a_clients_activity_at_the_exit_dialog_is_held_by_the_same_window(rig, state):
    set_code(rig, state)
    rig.slots.dialog = True
    rig.slots.activity_at = time.time() - 2.5 * MINUTE
    rig.slots.activity_after_exit = True
    run_id = rig.asked_at_work()
    if state == "old":
        assert rig.ended(run_id) == ("exit-pending", "person")
        assert rig.slots.answered == 0
    else:
        assert rig.ended(run_id) == ("relaunched", None)
        assert rig.slots.answered == 1
    assert rig.session.exits == [4]


def test_a_session_that_turns_old_while_the_job_waits_waits_as_an_old_one(rig, passes):
    run_id = rig.asked_by_person()
    rig.waiting_on(run_id, "person")
    rig.later_s = 1 * MINUTE
    passes()
    rig.session.code = OLD
    wait_for(lambda: oldcode.OLD_CODE in rig.kinds(run_id), PROC_WAIT_S)
    rig.later_s = 2.5 * MINUTE
    passes()
    assert rig.run(run_id).open and rig.session.exits == []
    rig.later_s = 4 * MINUTE
    assert rig.ended(run_id) == ("relaunched", None)
    [event] = [e for e in rig.events(run_id) if e.kind == oldcode.OLD_CODE]
    assert event.detail == {"packages": ["launcher"], "since": OLD["since"]}


@pytest.mark.parametrize("state", ["old", *TODAY])
def test_an_old_session_waits_an_hour_for_quiet_and_then_ends_with_nothing_sent(
        rig, passes, state):
    set_code(rig, state)
    rig.session.start(by=object())
    run_id = rig.ask()
    rig.waiting_on(run_id, "turn")
    rig.later_s = 16 * MINUTE
    if state == "old":
        passes()
        assert rig.run(run_id).open
        rig.later_s = 61 * MINUTE
    assert rig.ended(run_id) == ("expired", "turn")
    rig.session.end()
    rig.job_done(run_id)
    assert rig.session.exits == [] and rig.comms.sent == []
    # Today's note waits for no turn open, then goes; an old session gets none.
    assert len(rig.session.notes) == (0 if state == "old" else 1)


def test_the_window_settings_win_when_they_are_longer(rig, passes):
    rig.settings["relaunch.person_s"] = 15 * MINUTE
    rig.session.code = OLD
    run_id = rig.asked_by_person()
    rig.waiting_on(run_id, "person")
    rig.later_s = 14 * MINUTE
    passes()
    assert rig.run(run_id).open
    rig.later_s = 16 * MINUTE
    assert rig.ended(run_id) == ("relaunched", None)
    assert oldcode.person_s(120, old=True) == 180 and oldcode.wait_s(900, old=True) == 3600
    assert oldcode.person_s(900, old=True) == 900 and oldcode.wait_s(7200, old=True) == 7200
    assert oldcode.person_s(120, old=False) == 120 and oldcode.wait_s(900, old=False) == 900


@pytest.mark.parametrize("state,words", [("old", "3 minutes"), ("current", "2 minutes"),
                                         ("compared", "2 minutes"), ("none", "2 minutes")])
def test_the_arm_names_the_person_window_the_job_will_wait_by(rig, state, words):
    set_code(rig, state)
    rig.session.start()
    armed = rig.arm()
    text = " ".join(armed.lines)
    assert f"pane for {words};" in text and f"leaves them {words} from its end" in text


# -- what an old session's run sends ----------------------------------------------------------


QUIET_ENDS = [("expired", "turn"), ("held", "warm"), ("not-held", "held"),
              ("stopped", "stopped"), ("stopped", oldcode.JOB_OLD), ("changed", "changed"),
              ("expired", oldcode.CODE_UNSETTLED), ("error", "RuntimeError")]


def ended_run(rig, outcome, word, *, old, exited=False):
    """A self run of the launch, ended `outcome`, and a job that ended it here."""
    run = store.insert_run(rig.conn, kind="relaunch", mode="self", request_id="r1",
                           session_id=SID, by="planner", turn_number=3)
    if old:
        store.add_run_event(rig.conn, run.run_id, oldcode.OLD_CODE,
                            {"packages": ["launcher"], "since": None})
    if exited:
        store.add_run_event(rig.conn, run.run_id, "exit", {"turn_number": 3})
    store.end_run(rig.conn, run.run_id, outcome, word=word, detail="what held")
    runner = job.RelaunchJob(rig.conn, run.run_id, comms=rig.comms, settings=rig.settings,
                             turns=rig.turns, slots_api=rig.slots, sessions=None,
                             cache=None, wall=rig.now)
    runner.run, runner.row = store.get_run(rig.conn, run.run_id), store.get(rig.conn, "r1")
    runner.target = SimpleNamespace(session=rig.session, close=lambda: None)
    runner.outcome, runner.ended_here = outcome, True
    return runner


@pytest.mark.parametrize("outcome,word", QUIET_ENDS)
@pytest.mark.parametrize("old", [True, False])
def test_an_old_sessions_run_sends_it_nothing_at_each_quiet_end(rig, outcome, word, old):
    runner = ended_run(rig, outcome, word, old=old)
    try:
        runner._tell()
    finally:
        runner._close_watch()
    notes = [e.detail for e in store.run_events(rig.conn, runner.run_id) if e.kind == "note"]
    if old:
        assert rig.session.asked == [] and rig.comms.sent == []
        assert notes == [{"verdict": notices.NOT_SENT, "why": notices.OLD_QUIET,
                          "text": notices.note_text(runner.run)}]
    else:
        # Today: the session is told by a note.
        assert [d.text for d in rig.session.asked] == [notices.note_text(runner.run)]
    assert not any(n["verdict"] == notices.NOTE_NOT_TAKEN for n in notes)


@pytest.mark.parametrize("outcome", ["exit-pending", "relaunch-failed",
                                     "first-turn-not-sent", "gone", "error"])
def test_an_old_sessions_run_after_the_exit_tells_as_today(rig, outcome):
    runner = ended_run(rig, outcome, outcome, old=True, exited=True)
    runner._tell()
    assert rig.session.asked == []
    [(to, text)] = rig.comms.sent
    assert to == ["boss"] and f"ended {outcome}" in text


def test_an_old_sessions_run_a_later_turn_called_off_keeps_its_note(rig):
    rig.session.code = OLD
    rig.session.start(by=object())
    run_id = rig.ask()
    rig.session.message()
    rig.session.end()
    assert rig.ended(run_id) == ("changed", "later-turn")
    assert oldcode.OLD_CODE in rig.kinds(run_id)
    # Nothing goes while the later turn is open.
    assert [d.text for d in rig.session.asked] == ["a message"]
    rig.session.end()
    rig.job_done(run_id)
    [note] = rig.session.notes
    assert note.asked["only_if_idle"] is True and run_id in note.text
    assert rig.comms.sent == []


def test_a_launch_the_new_code_refuses_is_told_to_the_directors(rig):
    rig.session.code = OLD
    refused = job.LaunchCheckFailed(None, "the updated launcher refuses this launch", "fix it")
    rig.check = lambda request: refused
    run_id = rig.asked_at_work()
    assert rig.ended(run_id) == ("refused", "launch-check")
    rig.job_done(run_id)
    assert rig.session.exits == [] and rig.session.asked == []
    [(to, text)] = rig.comms.sent
    assert to == ["boss"] and "ended refused" in text
    assert "Nothing was exited or launched" in text


def test_an_old_session_not_exited_is_told_to_the_directors(rig):
    rig.session.code = OLD
    rig.session.exit_refusal = "not-allowed"
    run_id = rig.asked_at_work()
    assert rig.ended(run_id) == ("not-exited", "not-allowed")
    rig.job_done(run_id)
    assert rig.session.asked == []
    [(to, text)] = rig.comms.sent
    assert to == ["boss"] and "ended not-exited" in text


@pytest.mark.parametrize("ends", ["refused", "not-exited"])
def test_with_no_director_the_fallback_is_told(lone_rig, ends):
    rig = lone_rig
    rig.session.code = OLD
    if ends == "refused":
        refused = job.LaunchCheckFailed(None, "refused", "fix it")
        rig.check = lambda request: refused
    else:
        rig.session.exit_refusal = "unsupported"
    run_id = rig.asked_at_work()
    assert rig.ended(run_id)[0] == ends
    rig.job_done(run_id)
    assert rig.session.asked == []
    [(to, _text)] = rig.comms.sent
    assert to == ["fallback"]


# -- the job's own code ------------------------------------------------------------------------


def test_a_job_gone_old_before_the_exit_leaves_the_session_untouched(rig):
    rig.session.code = OLD
    rig.own.answers, rig.own.after = [CURRENT], OLD
    run_id = rig.asked_at_work()
    assert rig.ended(run_id) == ("stopped", oldcode.JOB_OLD)
    rig.job_done(run_id)
    kinds = rig.kinds(run_id)
    assert "hold" in kinds and "released" in kinds and "exit" not in kinds
    assert rig.slots.holder is None and rig.session.exits == []
    assert rig.nothing_sent() and rig.session.asked == []


@pytest.mark.parametrize("store_answers", ["as-before", "refusing"])
def test_a_job_gone_old_with_the_log_moved_on_by_a_newer_launcher_never_exits(
        rig, monkeypatch, store_answers):
    rig.session.code = OLD
    rig.own.answers, rig.own.after = [CURRENT], OLD
    moved = threading.Event()

    def newer_launcher():
        newer_conn = sqlite3.connect(rig.db)
        try:
            newer_conn.execute("ALTER TABLE runs ADD COLUMN newer_field TEXT")
            newer_conn.execute("PRAGMA user_version = 999")
            newer_conn.commit()
        finally:
            newer_conn.close()
        moved.set()

    rig.own.landed = newer_launcher
    if store_answers == "refusing":
        for name in ("add_run_event", "advance_run", "end_run", "get_run", "run_events",
                     "runs"):
            real = getattr(store, name)

            def refusing(conn, *args, _real=real, **kw):
                if moved.is_set() and conn is not rig.conn:
                    raise sqlite3.DatabaseError("the launch log was written by a newer "
                                                "launcher")
                return _real(conn, *args, **kw)

            monkeypatch.setattr(store, name, refusing)
    run_id = rig.asked_at_work()
    rig.job_done(run_id)
    assert rig.errors == [] and run_id in rig.results
    assert rig.session.exits == [] and rig.slots.holder is None and rig.nothing_sent()
    if store_answers == "as-before":
        assert rig.ended(run_id) == ("stopped", oldcode.JOB_OLD)


def test_unsettled_then_old_the_job_never_exits(rig):
    rig.session.code = OLD
    rig.own.answers, rig.own.after = [COMPARED], OLD
    run_id = rig.asked_at_work()
    assert rig.ended(run_id) == ("stopped", oldcode.JOB_OLD)
    rig.job_done(run_id)
    assert rig.session.exits == []
    assert any(e.kind == "wait" and e.detail["word"] == oldcode.CODE_UNSETTLED
               for e in rig.events(run_id))


def test_unsettled_then_current_the_job_goes_on_once(rig):
    rig.session.code = OLD
    rig.own.answers, rig.own.after = [WRITTEN], CURRENT
    run_id = rig.asked_at_work()
    assert rig.ended(run_id) == ("relaunched", None)
    assert rig.session.exits == [4]


def test_unsettled_between_the_wait_and_the_exit_goes_back_to_the_wait(rig):
    rig.session.code = OLD
    rig.own.answers, rig.own.after = [CURRENT, COMPARED], CURRENT
    run_id = rig.asked_at_work()
    assert rig.ended(run_id) == ("relaunched", None)
    assert rig.session.exits == [4]
    again = [e.detail for e in rig.events(run_id) if e.kind == "again"]
    assert [a["word"] for a in again] == [oldcode.CODE_UNSETTLED]
    kinds = rig.kinds(run_id)
    assert kinds.count("hold") == 2 and kinds.index("released") < kinds.index("exit")


def test_unsettled_to_the_end_of_the_waiting_time_ends_the_run_untouched(rig, passes):
    rig.session.code = OLD
    rig.own.after = COMPARED
    run_id = rig.asked_at_work()
    rig.waiting_on(run_id, oldcode.CODE_UNSETTLED)
    rig.later_s = 16 * MINUTE
    passes()
    assert rig.run(run_id).open
    rig.later_s = 61 * MINUTE
    assert rig.ended(run_id) == ("expired", oldcode.CODE_UNSETTLED)
    rig.job_done(run_id)
    assert rig.session.exits == [] and rig.nothing_sent()


def test_an_unsettled_end_at_the_exit_past_the_waiting_time_ends_the_run(rig):
    rig.session.code = OLD
    rig.own.answers, rig.own.after = [CURRENT], COMPARED

    def late_check(request):
        # The hour passes between the wait and the last look.
        rig.later_s = 61 * MINUTE

    rig.check = late_check
    run_id = rig.asked_at_work()
    assert rig.ended(run_id) == ("expired", oldcode.CODE_UNSETTLED)
    rig.job_done(run_id)
    assert "again" not in rig.kinds(run_id) and "exit" not in rig.kinds(run_id)
    assert rig.session.exits == [] and rig.slots.holder is None


def test_a_session_unsettled_holds_until_it_settles(rig, passes):
    rig.session.code = COMPARED
    run_id = rig.asked_at_work()
    rig.waiting_on(run_id, oldcode.CODE_UNSETTLED)
    passes()
    assert rig.run(run_id).open and rig.own.looks == 0
    rig.session.code = OLD
    assert rig.ended(run_id) == ("relaunched", None)
    assert oldcode.OLD_CODE in rig.kinds(run_id) and rig.own.looks >= 2


def test_a_session_that_settles_current_still_has_the_job_look_at_itself(rig):
    rig.session.code = WRITTEN
    rig.own.after = OLD
    run_id = rig.asked_at_work()
    rig.waiting_on(run_id, oldcode.CODE_UNSETTLED)
    assert rig.own.looks == 0
    rig.session.code = CURRENT
    assert rig.ended(run_id) == ("stopped", oldcode.JOB_OLD)
    rig.job_done(run_id)
    assert rig.session.exits == [] and rig.own.looks == 1


@pytest.mark.parametrize("state", TODAY)
@pytest.mark.parametrize("before", [[], [CURRENT]], ids=["in-the-wait", "before-the-exit"])
def test_a_job_gone_old_under_a_session_that_is_not_old_exits_nothing_and_says_so_once(
        rig, state, before):
    set_code(rig, state)
    rig.own.answers, rig.own.after = list(before), OLD
    run_id = rig.asked_at_work()
    assert rig.ended(run_id) == ("stopped", oldcode.JOB_OLD)
    rig.job_done(run_id)
    kinds = rig.kinds(run_id)
    assert "exit" not in kinds and oldcode.OLD_CODE not in kinds
    assert kinds.count("hold") == kinds.count("released") == len(before)
    assert rig.slots.holder is None and rig.session.exits == []
    [note] = rig.session.notes
    assert "Moxi was updated while this relaunch's job waited" in note.text
    assert "the session was not touched" in note.text and "arm it again" in note.text
    assert rig.comms.sent == []


@pytest.mark.parametrize("state", TODAY)
def test_a_job_unsettled_then_current_under_a_session_that_is_not_old_goes_on_once(
        rig, state):
    set_code(rig, state)
    rig.own.answers, rig.own.after = [COMPARED], CURRENT
    run_id = rig.asked_at_work()
    assert rig.ended(run_id) == ("relaunched", None)
    assert rig.session.exits == [4]
    assert any(e.kind == "wait" and e.detail["word"] == oldcode.CODE_UNSETTLED
               for e in rig.events(run_id))


@pytest.mark.parametrize("state", TODAY)
def test_a_job_unsettled_under_a_session_that_is_not_old_ends_by_todays_waiting_time(
        rig, passes, state):
    set_code(rig, state)
    rig.own.after = WRITTEN
    run_id = rig.asked_at_work()
    rig.waiting_on(run_id, oldcode.CODE_UNSETTLED)
    rig.later_s = 14 * MINUTE
    passes()
    assert rig.run(run_id).open
    rig.later_s = 16 * MINUTE
    assert rig.ended(run_id) == ("expired", oldcode.CODE_UNSETTLED)
    rig.job_done(run_id)
    assert rig.session.exits == [] and rig.comms.sent == []
    [note] = rig.session.notes
    assert oldcode.CODE_UNSETTLED in note.text and "arm it again" in note.text


def editable_own(monkeypatch):
    own = Own()
    own.after = EDITABLE
    return own


def no_core_own(monkeypatch):
    import moxi

    # Hidden from the launcher's own look alone: an installed core reads it to open a store.
    with monkeypatch.context() as patch:
        patch.setitem(sys.modules, "moxi.code", None)
        patch.delattr(moxi, "code", raising=False)
        own = oldcode.Own.make()
    assert own.held is None
    return own


def raising_own(monkeypatch):
    from moxi import code

    def broken(**_kw):
        raise RuntimeError("the records could not be read")

    monkeypatch.setattr(code, "Held", broken)
    own = oldcode.Own.make()
    assert own.held is None
    return own


@pytest.mark.parametrize("state", ["old", "current"])
@pytest.mark.parametrize("make", [editable_own, no_core_own, raising_own])
def test_a_job_whose_own_look_says_nothing_goes_on_as_today(rig, monkeypatch, make, state):
    set_code(rig, state)
    rig.own = make(monkeypatch)
    run_id = rig.asked_at_work()
    assert rig.ended(run_id) == ("relaunched", None)
    assert rig.session.exits == [4]


# -- what reads it -------------------------------------------------------------------------------


def test_a_self_runs_job_alone_makes_its_held_code(monkeypatch):
    made = []
    monkeypatch.setattr(oldcode.Own, "make", classmethod(lambda cls: made.append(1) or "own"))
    opened = SimpleNamespace(close=lambda: None)
    monkeypatch.setattr(job.store, "connect", lambda create=False: opened)
    seen = []

    class Recorder:
        def __init__(self, conn, run_id, **seams):
            seen.append(seams.get("own_code"))

        def go(self):
            return "ran"

    for kind in ("relaunch", "repair", "compact"):
        monkeypatch.setitem(job.JOBS, kind, Recorder)
    from moxi_launcher import outside

    monkeypatch.setattr(outside, "OutsideJob", Recorder)
    for mode, kind in (("director", "relaunch"), ("outside", "relaunch"),
                       ("repair", "repair"), ("limit", "compact"), ("self", "relaunch")):
        run = SimpleNamespace(mode=mode)
        monkeypatch.setattr(job.store, "get_run", lambda conn, run_id, _run=run: _run)
        assert job.run(kind, "run-1") == "ran"
    assert seen == [None, None, None, None, "own"] and made == [1]


def test_importing_the_cli_and_the_job_adds_no_finder():
    script = ("import sys\n"
              "import moxi_launcher.cli, moxi_launcher.job, moxi_launcher.oldcode\n"
              "print(sum(type(item).__module__ == 'moxi.code' for item in sys.meta_path))\n")
    result = subprocess.run([sys.executable, "-c", script], check=True,
                            capture_output=True, text=True, timeout=120)
    assert result.stdout.strip() == "0"


# -- the unsettled answer, as the core gives it ------------------------------------------------


#: The made-up Moxi package the install holds, imported by name.
DEMO = "moxi_olddemo"


def digest(data: bytes) -> str:
    found = hashlib.sha256(data).digest()
    return "sha256=" + base64.urlsafe_b64encode(found).rstrip(b"=").decode()


class Install:
    """A made-up Moxi install in a folder, the only one `moxi.code` sees."""

    def __init__(self, root: Path, monkeypatch, code):
        self.root, self.infos, self.code = root, {}, code
        monkeypatch.syspath_prepend(str(root))
        monkeypatch.setattr(code, "_all_distributions", lambda: [
            importlib.metadata.Distribution.at(info) for info in self.infos.values()])
        monkeypatch.setattr(code, "_one_distribution", self.distribution)

    def distribution(self, name):
        info = self.infos.get(self.code._normalized(name))
        if info is None or not info.exists():
            raise importlib.metadata.PackageNotFoundError(name)
        return importlib.metadata.Distribution.at(info)

    def put(self, files, *, age_s=120.0):
        name = "moxi-olddemo"
        for old in self.root.glob("moxi_olddemo-*.dist-info"):
            for child in old.iterdir():
                child.unlink()
            old.rmdir()
        rows = []
        for relpath, text in files.items():
            path = self.root / relpath
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
            rows.append(f"{relpath},{digest(text.encode())},{len(text.encode())}")
        info = self.root / "moxi_olddemo-1.0.dist-info"
        info.mkdir()
        (info / "METADATA").write_text(f"Metadata-Version: 2.1\nName: {name}\nVersion: 1.0\n",
                                       encoding="utf-8")
        rows.append(f"{info.name}/RECORD,,")
        record = info / "RECORD"
        record.write_text("\n".join(rows) + "\n", encoding="utf-8")
        then = time.time() - age_s
        os.utime(record, (then, then))
        self.infos[self.code._normalized(name)] = info
        importlib.invalidate_caches()


@pytest.fixture
def install(tmp_path, monkeypatch):
    from moxi import code

    before = list(sys.meta_path)
    root = tmp_path / "site"
    root.mkdir()
    yield Install(root, monkeypatch, code)
    sys.meta_path[:] = before
    for name in tuple(sys.modules):
        if name.startswith("moxi_olddemo"):
            sys.modules.pop(name, None)


def settled(held):
    from moxi import code

    code.look(held)
    worker = held._comparison
    if worker is not None:
        worker.join(10)
    return code.look(held)


def test_the_cores_unsettled_answers_are_read_as_not_yet_known(install, monkeypatch):
    from moxi import code

    # This process started after the install was written, and over a minute after it.
    monkeypatch.setattr(code, "_own_start", lambda: time.time() - 30)
    install.put({"moxi_olddemo/__init__.py": "VALUE = 1\n"})
    importlib.import_module(DEMO)
    held = code.Held()
    assert settled(held)["state"] == "current"
    # Being compared: a look while the comparison runs never waits for it.
    entered, release = threading.Event(), threading.Event()
    rediscover = code.Held._rediscover

    def blocked(self, names, wall, monotonic):
        entered.set()
        assert release.wait(10)
        return rediscover(self, names, wall, monotonic)

    monkeypatch.setattr(code.Held, "_rediscover", blocked)
    install.put({"moxi_olddemo/__init__.py": "VALUE = 2\n"})
    comparing = code.look(held)
    assert entered.wait(10)
    release.set()
    assert comparing["why"] == "a Moxi update is being compared"
    assert oldcode.unsettled(comparing) and not oldcode.is_old(comparing)
    assert oldcode.is_old(settled(held))
    # Being written: the install's records are under a minute old.
    again = code.Held()
    assert settled(again)["state"] == "current"
    install.put({"moxi_olddemo/__init__.py": "VALUE = 3\n"}, age_s=0)
    written = settled(again)
    assert written["why"] == "a Moxi update may still be being written"
    assert oldcode.unsettled(written) and not oldcode.is_old(written)


@pytest.mark.parametrize("state", ["old", "current"])
def test_a_launch_check_that_asks_for_absent_modules_lets_the_job_go_on(
        rig, install, monkeypatch, state):
    """The job's own order, launch check and then its own look, with the core's real held
    code and modules that aren't installed: the run goes on to the exit at once."""
    held_code = install.code.Held
    before_load = held_code._before_load

    def before_load_of_the_install(self, fullname):
        # What the job itself loads late is in no package of the made-up install.
        if fullname.startswith(DEMO):
            before_load(self, fullname)

    monkeypatch.setattr(held_code, "_before_load", before_load_of_the_install)
    monkeypatch.setattr(install.code, "_own_start", lambda: time.time() - 30)
    install.put({"moxi_olddemo/__init__.py": "VALUE = 1\n"})
    importlib.import_module(DEMO)
    rig.own = oldcode.Own.make()
    assert settled(rig.own.held)["state"] == "current"
    absent = [f"{DEMO}_{name}" for name in ("comms", "projects", "notes")]
    asked, looks = [], []

    def launch_check(request):
        for name in absent:
            with pytest.raises(ModuleNotFoundError):
                importlib.import_module(name)
            asked.append(name)

    real_look = oldcode.Own.look

    def look(self):
        found = real_look(self)
        if asked:
            looks.append(found["state"])
        return found

    monkeypatch.setattr(oldcode.Own, "look", look)
    rig.check = launch_check
    rig.session.code = CODES[state]
    run_id = rig.asked_at_work()
    assert rig.ended(run_id) == ("relaunched", None)
    assert rig.session.exits == [4]
    # The respawn runs the check once more; the look after the first settled it.
    assert asked[:3] == absent and looks == ["current"]
    assert "again" not in rig.kinds(run_id)


def test_other_unknowns_are_no_unsettled_answer():
    assert not oldcode.unsettled(EDITABLE)
    assert not oldcode.unsettled({"state": "unknown", "why": "the held-code check failed"})
    assert not oldcode.unsettled(None) and not oldcode.unsettled(CURRENT)
    assert oldcode.unsettled(COMPARED) and oldcode.unsettled(WRITTEN)


# -- the line ------------------------------------------------------------------------------


def test_the_lines_command_is_one_a_stopped_session_may_run():
    stop = pytest.importorskip("moxi_usage.stop")
    line = selfrecycle.OLD_CODE_LINE
    assert "\n" not in line and line.count("`") == 2
    command = line.split("`")[1].split()
    assert command[-1] == "FILE"
    assert (*command[:-1], "<handoff>") in stop.COMMANDS


def test_an_old_run_shows_in_its_status(rig):
    rig.session.code = OLD
    run_id = rig.asked_at_work()
    rig.ended(run_id)
    status = relaunch.status(run_id, conn=rig.conn, slots_api=rig.slots)
    assert oldcode.OLD_CODE in " ".join(status.lines)
