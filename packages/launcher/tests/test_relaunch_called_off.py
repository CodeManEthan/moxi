"""A self relaunch a later turn called off, and the agent asking again: the arm, the job
and its note against one session that keeps turns' rules for a delivery. A delivery waits
behind the open turn, or, asked only if the session is idle, is refused. Each job runs on a
thread with a store connection of its own, as the arm starts it."""

from __future__ import annotations

import os
import queue
import threading
import time
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from moxi import modules, proc
from moxi_dev.testing import PROC_WAIT_S, wait_for

from moxi_launcher import job, notices, relaunch, store

SID = "5f6e7d8c-9b0a-4c1d-8e2f-3a4b5c6d7e8f"
LONG_AGO = "2026-01-01T00:00:00.000000Z"
#: No person's window: these tests are about the turns, not about who opened them.
SETTINGS = {"relaunch.wait_s": 900, "relaunch.person_s": 0, "relaunch.dialog_s": 60,
            "relaunch.name_wait_s": 15, "relaunch.follow_s": 300, "relaunch.fallback": "",
            "relaunch.notice_retry_s": 30, "records.keep_days": 90}


class Answer:
    def __init__(self, kind, reason=None):
        self.KIND, self.reason = kind, reason


class TurnStarted:
    def __init__(self, number, by):
        self.turn_number, self.command = number, None
        self.deliveries = () if by is None else (by,)


class TurnEnded:
    def __init__(self, number):
        self.turn_number = number


class Gone:
    reason = "the endpoint ended"


class Delivery:
    """One delivery: its text, what it was asked with, and its settled answer."""

    def __init__(self, text, asked):
        self.text, self.asked = text, asked
        self.answer, self.settled = None, threading.Event()

    def settle(self, answer):
        self.answer = answer
        self.settled.set()
        return self

    def wait_started(self, timeout):
        if not self.settled.wait(timeout):
            raise TimeoutError
        return self.answer


class Watching:
    def __init__(self, facts):
        self.facts, self.events = facts, queue.Queue()

    def __iter__(self):
        while (event := self.events.get()) is not None:
            yield event
            if isinstance(event, Gone):
                return

    def close(self):
        self.events.put(None)


class Session:
    """A session with turns' ledger: one turn open at a time, each counted, and a delivery
    that waits for the open turn to end."""

    capabilities = frozenset({"exit"})

    def __init__(self, number):
        self.session_id, self.endpoint_pid, self.pid = SID, os.getpid(), os.getppid()
        self.lock = threading.RLock()
        self.number, self.open, self.ended_at = number, None, None
        self.waiting, self.watches, self.gone = [], [], False
        #: Every delivery asked for, in order, and the exits the session took.
        self.asked, self.exits = [], []
        #: Called as a delivery is asked for, before turns looks at the session.
        self.before_delivery = lambda: None
        self.refusal = None

    def _say(self, event):
        for watch in self.watches:
            watch.events.put(event)

    def start(self, by=None):
        """A turn opens, by the delivery `by` (None: a person's, or the harness's own)."""
        with self.lock:
            assert self.open is None
            self.number += 1
            self.open = SimpleNamespace(turn_id=f"t{self.number}", opening=by, command=None,
                                        started_at=time.time())
            self._say(TurnStarted(self.number, by))

    def end(self):
        """The open turn ends; the first waiting delivery opens the next."""
        with self.lock:
            self.open, self.ended_at = None, time.time()
            self._say(TurnEnded(self.number))
            if self.waiting:
                delivery = self.waiting.pop(0)
                self.start(by=delivery)
                delivery.settle(Answer("started"))

    def message(self):
        """Someone else's message, which waits for the open turn to end."""
        return self.deliver("a message", ref="message")

    def go_away(self):
        with self.lock:
            self.gone = True
            self._say(Gone())

    def facts(self):
        with self.lock:
            if self.gone:
                raise RuntimeError("the endpoint ended")
            return SimpleNamespace(turn_open=self.open is not None, turn=self.open,
                                   turn_number=self.number, draft=False, stale=False,
                                   session_id=SID, ended_at=self.ended_at)

    def agents(self):
        return SimpleNamespace(complete=True, entries=[], judged=True)

    def watch(self):
        with self.lock:
            found = Watching(self.facts())
            self.watches.append(found)
            return found

    def _busy(self, number):
        if self.open is not None or self.waiting:
            return "busy-turn"
        return "stale-turn" if number is not None and number != self.number else None

    def deliver(self, text, *, ref=None, only_if_idle=False, if_turn_number=None):
        self.before_delivery()
        with self.lock:
            delivery = Delivery(text, {"ref": ref, "only_if_idle": only_if_idle,
                                       "if_turn_number": if_turn_number})
            self.asked.append(delivery)
            if self.gone:
                raise RuntimeError("the endpoint ended")
            if self.refusal is not None:
                return delivery.settle(Answer("refused", self.refusal))
            if only_if_idle and (reason := self._busy(if_turn_number)):
                return delivery.settle(Answer("refused", reason))
            if self.open is not None:
                self.waiting.append(delivery)
                return delivery
            self.start(by=delivery)
            return delivery.settle(Answer("started"))

    def command(self, name, *, if_turn_number=None):
        with self.lock:
            if reason := self._busy(if_turn_number):
                return Answer("refused", reason)
            self.exits.append(if_turn_number)
            return Answer("ran")

    def close(self):
        pass

    @property
    def notes(self):
        """The launcher's notes that opened a turn."""
        return [d for d in self.asked if d.text.startswith("Relaunch note from launcher")
                and d.answer is not None and d.answer.KIND == "started"]


class Slots:
    """slots' API as the arm and the job reach it, for the one slot; `run_job` starts the
    run's job on a thread."""

    class SlotsError(Exception):
        pass

    class TryAgain(SlotsError):
        pass

    class Refused(SlotsError):
        def __init__(self, reason, words="", holder=None):
            super().__init__(words)
            self.reason, self.words, self.holder = reason, words, holder

    CLAUDE_EXIT_DIALOG = SimpleNamespace(name="CLAUDE_EXIT_DIALOG")

    def __init__(self, start):
        self.start, self.holder, self.threads = start, None, {}

    def supported(self):
        return SimpleNamespace(ok=True, why="")

    def show(self, slot):
        return None

    def pane_use(self, slot):
        return SimpleNamespace(pane_id="%9", pane_in_mode=False, client_activity=None,
                               pane_activity=None)

    def run_job(self, name, argv, *, env, cwd):
        self.threads[name] = threading.Thread(target=self.start, args=(argv[-1],), daemon=True)
        self.threads[name].start()
        return SimpleNamespace(exec="started", exec_line="")

    def job(self, name):
        thread = self.threads.get(name)
        return object() if thread is not None and thread.is_alive() else None

    def hold(self, slot, *, holder, seconds):
        if self.holder not in (None, holder):
            raise self.Refused("held", "held by another run", {"holder": self.holder})
        self.holder = holder

    def release(self, slot, *, holder):
        self.holder = None
        return True

    def wait_ended(self, slot, *, pane_id, timeout_s):
        return SimpleNamespace(ended=True, gone=False, dead_status=None)


class Comms:
    GLOBAL = ""

    def __init__(self):
        self.sent = []

    def send_as(self, module, name, to, text):
        self.sent.append((list(to), text))
        return SimpleNamespace(outcome="sent", message_id="m1", refusal=None)


class Rig:
    """A launch whose agent asks for its relaunch: the arm, its jobs and the session."""

    def __init__(self, tmp_path, conn):
        self.conn, self.db = conn, tmp_path / "launcher.db"
        self.session, self.comms = Session(number=3), Comms()
        self.turns = SimpleNamespace(find=lambda **_kw: self.session)
        self.slots, self.jobs = Slots(self._job), {}
        self.handoff = tmp_path / "handoff.md"
        self.later_s = 0.0

    def _job(self, run_id):
        conn = store.connect(self.db)
        try:
            runner = job.RelaunchJob(
                conn, run_id, turns=self.turns, slots_api=self.slots, comms=self.comms,
                sessions=None, cache=None, settings=SETTINGS, check=lambda request: None,
                wall=lambda: time.time() + self.later_s,
                launch=lambda request: SimpleNamespace(
                    state="started", reason=None, line="launched", base="row", finding=None,
                    outcome=SimpleNamespace(outcome="sent"), request_id="r2", session_id=None))
            self.jobs[run_id] = runner
            runner.go()
        finally:
            conn.close()

    def ask(self):
        """The agent brings its handoff up to date and asks for the relaunch, in its turn."""
        self.handoff.write_text("state of the work; next step", encoding="utf-8")
        armed = relaunch.arm_self(str(self.handoff), conn=self.conn, turns=self.turns,
                                  slots_api=self.slots, settings=SETTINGS, sessions=None,
                                  caller_env=dict(os.environ), check=lambda request: None)
        assert armed.data["outcome"] == "armed"
        return armed.run.run_id

    def run(self, run_id):
        return store.get_run(self.conn, run_id)

    def ended(self, run_id):
        """How the run ended, once it has: its outcome and word."""
        wait_for(lambda: not self.run(run_id).open, PROC_WAIT_S)
        found = self.run(run_id)
        return found.outcome, found.word

    def job_lives(self, run_id):
        return self.slots.job(f"relaunch-{run_id}") is not None

    def job_done(self, run_id):
        wait_for(lambda: not self.job_lives(run_id), PROC_WAIT_S)

    def note(self, run_id):
        """What became of the run's note, once its job is done."""
        self.job_done(run_id)
        [note] = [e.detail for e in store.run_events(self.conn, run_id) if e.kind == "note"]
        return note

    def called_off(self):
        """A relaunch asked for in turn 4 and called off by turn 5, which is open."""
        self.session.start(by=object())
        run_id = self.ask()
        self.session.message()
        self.session.end()
        assert self.ended(run_id) == ("changed", "later-turn")
        assert self.session.number == 5 and self.session.open is not None
        return run_id

    def gave_up(self):
        """A relaunch asked for in turn 4 that gave up waiting while turn 4 is still open:
        the clock the job and the store read moves past `relaunch.wait_s`."""
        self.session.start(by=object())
        run_id = self.ask()
        self.later_s = SETTINGS["relaunch.wait_s"] + 1.0
        assert self.ended(run_id) == ("expired", "turn")
        assert self.session.number == 4 and self.session.open is not None
        return run_id


@pytest.fixture
def rig(tmp_path, monkeypatch):
    real = modules.available
    monkeypatch.setattr(modules, "available", lambda name: name != "notes" and real(name))
    monkeypatch.setattr(job, "POLL_S", 0.05)
    conn = store.connect(tmp_path / "launcher.db")
    store.insert(conn, request_id="r1", by="ann", harness="claude", target="slot",
                 cwd="/work", values={"model": "opus", "director": ["boss"],
                                      "recycle_at_limit": "relaunch", "warn_at": "2x"},
                 argv=["claude"], env={}, posture="operator", session_id=SID, slot="3",
                 identity=None)
    store.set_facts(conn, "r1", pane_id="%9")
    ident = proc.identity(os.getpid())
    conn.execute("UPDATE launches SET endpoint = ? WHERE request_id = 'r1'",
                 (f"{ident.pid}@{ident.started:.6f}",))
    conn.execute("UPDATE session_ids SET seen_at = ? WHERE request_id = 'r1'", (LONG_AGO,))
    found = Rig(tmp_path, conn)
    # The store stamps its times by the rig's clock too, so a run's end moves with it.
    monkeypatch.setattr(store, "now", lambda: store.stamp(
        datetime.fromtimestamp(time.time() + found.later_s, timezone.utc)))
    yield found
    found.session.go_away()
    for run_id in list(found.jobs):
        found.job_done(run_id)
    conn.close()


def test_asked_again_in_the_turn_that_called_it_off_the_relaunch_goes_through(rig):
    first = rig.called_off()
    second = rig.ask()
    assert rig.run(second).turn_number == 5
    rig.session.end()
    assert rig.ended(second) == ("relaunched", None)
    assert rig.session.exits == [5] and rig.session.notes == []
    note = rig.note(first)
    assert note["verdict"] == "not-sent" and second in note["why"]
    assert rig.comms.sent == []


def test_asked_again_in_the_turn_a_run_gave_up_waiting_in_the_relaunch_goes_through(rig):
    first = rig.gave_up()
    second = rig.ask()
    assert rig.run(second).turn_number == 4
    rig.session.end()
    assert rig.ended(second) == ("relaunched", None)
    assert rig.session.exits == [4] and rig.session.notes == []
    note = rig.note(first)
    assert note["verdict"] == "not-sent" and second in note["why"]
    assert rig.comms.sent == []


def test_the_note_of_a_run_that_gave_up_waiting_goes_once_no_turn_is_open(rig):
    run_id = rig.gave_up()
    assert rig.job_lives(run_id) and rig.slots.holder is None
    assert rig.session.asked == []
    rig.session.end()
    assert rig.note(run_id)["verdict"] == "taken"
    [note] = rig.session.notes
    ended = rig.run(run_id)
    assert note.text == notices.NOTE.format(run=run_id, word="turn", detail=ended.detail)
    assert note.asked == {"ref": f"launcher-note:{run_id}", "only_if_idle": True,
                          "if_turn_number": 4}
    rig.session.end()
    assert rig.session.number == 5 and rig.comms.sent == []


def test_asked_again_in_the_turn_the_note_opened_the_relaunch_goes_through(rig):
    first = rig.called_off()
    rig.session.end()
    wait_for(lambda: rig.session.number == 6, PROC_WAIT_S)
    [note] = rig.session.notes
    assert rig.session.open.opening is note and first in note.text
    second = rig.ask()
    assert rig.run(second).turn_number == 6
    rig.session.end()
    assert rig.ended(second) == ("relaunched", None)
    assert rig.session.exits == [6] and rig.session.notes == [note]


def test_the_note_goes_once_after_the_later_turn_has_ended(rig):
    run_id = rig.called_off()
    # The run has ended and its slot is free while its job waits to send the note.
    assert rig.job_lives(run_id) and rig.slots.holder is None
    status = relaunch.status(run_id, conn=rig.conn, slots_api=rig.slots)
    assert status.data["outcome"] == "changed" and not status.data["job_gone"]
    assert [d.text for d in rig.session.asked] == ["a message"]
    rig.session.end()
    assert rig.note(run_id)["verdict"] == "taken"
    [note] = rig.session.notes
    assert note.asked == {"ref": f"launcher-note:{run_id}", "only_if_idle": True,
                          "if_turn_number": 5}
    rig.session.end()
    assert rig.session.number == 6 and rig.comms.sent == []


@pytest.mark.parametrize("ends", [False, True])
def test_a_note_a_turn_slips_in_ahead_of_waits_for_that_turn_too(rig, ends):
    run_id = rig.called_off()

    def slip_in():
        rig.session.before_delivery = lambda: None
        rig.session.start()
        if ends:
            rig.session.end()

    rig.session.before_delivery = slip_in
    rig.session.end()
    if not ends:
        wait_for(lambda: len(rig.session.asked) == 2, PROC_WAIT_S)
        assert rig.session.notes == [] and rig.job_lives(run_id)
        rig.session.end()
    assert rig.note(run_id)["verdict"] == "taken"
    refused, taken = rig.session.asked[1:]
    assert refused.answer.reason == ("stale-turn" if ends else "busy-turn")
    assert taken.asked["if_turn_number"] == 6 and rig.session.notes == [taken]
    assert rig.comms.sent == []


def test_a_session_that_goes_away_while_the_note_waits_gets_none(rig):
    run_id = rig.called_off()
    rig.session.go_away()
    note = rig.note(run_id)
    assert note["verdict"] == "not-sent" and "the session ended" in note["why"]
    assert rig.session.notes == [] and rig.comms.sent == []


def test_a_newer_run_that_already_ended_keeps_the_note_back(rig):
    first = rig.called_off()
    with rig.session.lock:    # the first job reads nothing of the session until the second has ended
        second = store.insert_run(rig.conn, kind="relaunch", mode="self", request_id="r1",
                                  session_id=SID, by="planner", turn_number=5)
        store.end_run(rig.conn, second.run_id, "stopped")
        rig.session.end()
    note = rig.note(first)
    assert note["verdict"] == "not-sent" and second.run_id in note["why"]
    assert rig.session.notes == []


def test_a_persons_turn_after_the_second_ask_calls_that_relaunch_off_too(rig):
    rig.called_off()
    second = rig.ask()
    with rig.session.lock:
        rig.session.end()
        rig.session.start()
    assert rig.ended(second) == ("changed", "later-turn")
    assert rig.session.exits == [] and rig.session.notes == []
    rig.session.end()
    assert rig.note(second)["verdict"] == "taken"
    assert len(rig.session.notes) == 1


def test_a_note_past_its_bound_is_not_sent(rig):
    run_id = rig.called_off()
    rig.later_s = 901.0
    note = rig.note(run_id)
    assert note["verdict"] == "not-sent" and "900 s" in note["why"]
    rig.session.end()
    assert rig.session.notes == [] and rig.comms.sent == []


def test_a_stop_signal_ends_the_wait_to_send_the_note(rig):
    run_id = rig.called_off()
    rig.jobs[run_id].ask_stop(15)
    note = rig.note(run_id)
    assert note["verdict"] == "not-sent" and "SIGTERM" in note["why"]
    assert rig.ended(run_id) == ("changed", "later-turn") and rig.comms.sent == []


def test_a_note_tried_and_not_taken_is_told_to_the_directors(rig):
    run_id = rig.called_off()
    rig.session.refusal = "unsupported"
    rig.session.end()
    assert rig.note(run_id)["verdict"] == "refused"
    [(to, text)] = rig.comms.sent
    assert to == ["boss"] and "note-not-taken" in text
