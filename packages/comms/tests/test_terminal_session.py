"""A tool in the person's own terminal under a comms name (`moxi comms terminal`): the
session's side, `TerminalAdapter`, with a real daemon and a played terminal host.

The played host answers `put_in` and `shown` as turns' terminal host does, by what each
test sets, and keeps every text put in. The loop's clock is the test's (`Ticks`): a test
moves it and wakes the loop, so "2 s" and "a minute" are counted on it. After each case
the store is read from outside (`queue`, `hands`) beside the list of texts put in.

Then what a sender reads at a send to such a session, the launch's refusals before the
host starts, and `moxi comms acp`'s launch compared with what it composes on the commit
this command was built on (`acp_compose_kit`)."""

from __future__ import annotations

import itertools
import json
import logging
import os
import queue
import subprocess
import sys
import textwrap
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import NamedTuple

import pytest
from acp_compose_kit import FIXTURE, compose
from conftest import LAUNCHES, store_rows, wait_until
from fake_turns import FakeSession, Gone, fake_find

from moxi import exit as moxi_exit
from moxi import modules
from moxi_comms import cli, machine_line, sending, teller, wire
from moxi_comms.adapters import acp_wrapper, binding, claude_shim, terminal_session, word
from moxi_comms.adapters.acp import AcpAgent
from moxi_comms.adapters.claude_shim import SENT_AGAIN_MARK
from moxi_comms.adapters.terminal_session import (OLDER_DAEMON, REFUSED, REFUSED_WAIT_S,
                                                  STEP_S, TerminalAdapter)
from moxi_comms.client import DaemonClient, DaemonError, DaemonTimeout
from moxi_comms.mcp.additions import SHELL_REACH_ENV, SHELL_REACH_OFF
from moxi_comms.daemon import Daemon, Refusal
from moxi_comms.membership import root_of
from moxi_comms.store import books, open_read
from moxi_dev.testing import PROC_WAIT_S
from moxi_turns import TurnsError

RECIPIENT = "helper"
SENDER = "lead"
OTHER = "boss"
TOOL_REFUSED = "tool-refused"
TURN_RUNS = "turn-runs"


# --------------------------------------------------------------------------- the host

@dataclass(frozen=True)
class PutIn:
    """`put_in`'s answer, shaped as turns gives it: its state (`taken`, `can` or a
    refusal) with the refusal's `code` and `reason`, and with no text how many sessions
    the terminal holds open (`sessions`)."""

    state: str
    code: str | None = None
    reason: str | None = None
    sessions: str | None = None


@dataclass(frozen=True)
class Shown:
    """`shown`'s answer: `shown`, a refusal with its `code` and `reason`, `not-yet` or
    `never-had-it`."""

    state: str
    code: str | None = None
    reason: str | None = None


class Put(NamedTuple):
    """One text the host was handed: the text, its ref and its sender."""

    text: str
    ref: str
    sender: str | None


class _Watch:
    """`watch()`'s value: `.facts`, then the events sent to this watch alone."""

    def __init__(self, facts):
        self.facts = facts
        self.events: queue.Queue = queue.Queue()

    def __iter__(self):
        while True:
            event = self.events.get()
            if event is None:
                return
            yield event
            if isinstance(event, Gone):
                return

    def close(self):
        self.events.put(None)


class _ToWatch:
    """The events of the played session go to its newest watch."""

    def __init__(self, session):
        self.session = session

    def put(self, event):
        watch = self.session.current
        if watch is not None:
            watch.events.put(event)


class Played(FakeSession):
    """turns' terminal host as comms sees it: harness `grok`, `put-in` and `environ`.

    `can` answers `put_in()` with no text (a `PutIn`, or an exception to raise);
    `takes` is the next answers to a text, in order (`taken` when it runs out); `sights`
    answers `shown(ref)` by ref, the last answer repeating (`not-yet` for a ref with
    none). `put` is every text it was handed, `asked` every call, in order."""

    harness = "grok"

    def __init__(self, session_id: str = "grok-ses-1"):
        self.current: _Watch | None = None
        super().__init__(session_id, capabilities={"put-in", "environ"})
        self.can = PutIn("can")
        self.takes: list = []
        self.sights: dict = {}
        self.put: list[Put] = []
        self.asked: list = []
        self.on_shown = None

    @property
    def _events(self):
        return _ToWatch(self)

    @_events.setter
    def _events(self, _value):
        pass

    def watch(self):
        self.current = _Watch(self.facts())
        return self.current

    def put_in(self, text=None, *, ref=None, sender=None):
        if (text is None) != (ref is None):
            raise ValueError("put_in takes a text with its ref, or neither")
        with self._lock:
            if text is None:
                self.asked.append(("can", None))
                answer = self.can
            else:
                self.asked.append(("put_in", ref))
                self.put.append(Put(text, ref, sender))
                answer = self.takes.pop(0) if self.takes else PutIn("taken")
        if isinstance(answer, BaseException):
            raise answer
        return answer

    def shown(self, ref):
        with self._lock:
            self.asked.append(("shown", ref))
            answers = self.sights.get(ref) or [Shown("not-yet")]
            answer = answers.pop(0) if len(answers) > 1 else answers[0]
            hook, self.on_shown = self.on_shown, None
        if hook is not None:
            hook(ref)
        if isinstance(answer, BaseException):
            raise answer
        return answer

    def questions(self) -> int:
        """How many times the host was asked whether it can take a text."""
        with self._lock:
            return sum(1 for call, _ in self.asked if call == "can")

    def shown_asked(self, ref) -> int:
        with self._lock:
            return sum(1 for call, r in self.asked if (call, r) == ("shown", str(ref)))


class Ticks:
    """The loop's clock, moved by the test."""

    def __init__(self, t: float = 1000.0):
        self.t = t

    def __call__(self) -> float:
        return self.t

    def advance(self, dt: float) -> None:
        self.t += dt


# --------------------------------------------------------------------------- the kit

@pytest.fixture(autouse=True)
def told(monkeypatch) -> list:
    """Every notice told under `comms-notices`, each key once, as the teller keeps it."""
    sends: list = []
    keys: set = set()

    def tell(module, name, key, to, text, **kwargs):
        key = tuple(key)
        if key in keys:
            return SimpleNamespace(already_told=True, state="sent", sends=())
        keys.add(key)
        sends.append(SimpleNamespace(key=key, to=list(to), text=text))
        return SimpleNamespace(already_told=False, state="sent", sends=())

    monkeypatch.setattr(teller, "tell", tell)
    return sends


@pytest.fixture
def digests_opened(rig, monkeypatch) -> list:
    """Every `open_digest` the daemon is asked for, from any connection."""
    calls: list = []
    real = rig.daemon._methods["open_digest"]

    def counted(*args, **kwargs):
        calls.append(args)
        return real(*args, **kwargs)

    monkeypatch.setitem(rig.daemon._methods, "open_digest", counted)
    return calls


@pytest.fixture
def launch(rig, tmp_path):
    """`launch(**keywords)`: a started `TerminalAdapter` for RECIPIENT behind a played
    host (`adapter.host`), its loop on `adapter.ticks`. Each is stopped at the end."""
    made: list = []

    def start(*, host: Played | None = None, ticks: Ticks | None = None,
              name: str = RECIPIENT, autoreconnect: bool = True, go: bool = True,
              backoff=None,
              **kwargs) -> TerminalAdapter:
        agent = AcpAgent(qualified=name, name=name, scope="global", cwd=str(tmp_path),
                         harness="grok", directors=[])
        host = host or Played()
        ticks = ticks or Ticks()
        adapter = TerminalAdapter(
            agent, find=fake_find(host), harness_pid=os.getpid(),
            autoreconnect=autoreconnect, backoff=backoff or itertools.repeat(0.05),
            clock=rig.clock, ask_clock=ticks, find_step_s=0.05, **kwargs)
        adapter.host, adapter.ticks = host, ticks
        made.append(adapter)
        if go:
            adapter.start()
            assert wait_until(lambda: adapter.session is not None
                              and rig.daemon.bindings.get(name) is not None)
        return adapter

    yield start
    for adapter in made:
        adapter.stop()
        adapter.host.gone("the test ended")


def post(rig, text: str, *, to=RECIPIENT, author=SENDER, **kw) -> str:
    return str(rig.record.post_as_identity(
        author, rig.names_channel, machine_line.compose([to], text, **kw)).id)


def reboot(rig) -> Daemon:
    rig.daemon.stop()
    rig.daemon = Daemon(rig.record, clock=rig.clock, start_trim_thread=False).start()
    return rig.daemon


def place(mid: str, name: str = RECIPIENT) -> str:
    """Where `mid` is for `name` in the store: `queue`, `hand`, `both` or `neither`."""
    row = any(m == str(mid) for m, _, _ in store_rows(name))
    hand = bool(books.read_hands(name=name, message_id=mid))
    return {(True, False): "queue", (False, True): "hand", (True, True): "both",
            (False, False): "neither"}[(row, hand)]


def hands_of(mid: str, name: str = RECIPIENT) -> list:
    return books.read_hands(name=name, message_id=mid, open_only=False)


def ends(mid: str, name: str = RECIPIENT) -> list:
    """How each of `mid`'s hands ended, None for the open one, in order."""
    return [h.ended for h in hands_of(mid, name)]


def tables() -> tuple:
    """The queue and hands tables as they stand, from outside the daemon."""
    conn = open_read()
    try:
        return (conn.execute("SELECT * FROM queue ORDER BY name, message_id").fetchall(),
                conn.execute("SELECT * FROM hands ORDER BY id").fetchall())
    finally:
        conn.close()


def settle(adapter: TerminalAdapter) -> None:
    """Wait until the loop has nothing due now: its last step is done."""
    def idle():
        with adapter._lock:
            return (not adapter._asking()
                    or adapter._next_at > adapter.ticks())
    assert wait_until(idle)
    time.sleep(0.05)
    assert wait_until(idle)


def tick(adapter: TerminalAdapter, seconds: float = STEP_S) -> None:
    """The loop's clock moves `seconds`, and the loop looks; then its step is done."""
    adapter.ticks.advance(seconds)
    adapter._wake.set()
    time.sleep(0.02)
    settle(adapter)


def hand_of(adapter: TerminalAdapter, n: int = 0) -> str:
    """The ref of the `n`th text put in, once it was."""
    assert wait_until(lambda: len(adapter.host.put) > n), adapter.host.put
    return adapter.host.put[n].ref


def see(adapter: TerminalAdapter, ref: str) -> None:
    """The host shows the text put in under `ref`, and the loop looks."""
    adapter.host.sights[str(ref)] = [Shown("shown")]
    tick(adapter)


def first_line(text: str) -> str:
    return text.splitlines()[0]


# --------------------------------------------------------------------------- one message

def test_a_message_goes_in_once_names_its_sender_and_id_and_is_seen(rig, launch,
                                                                    digests_opened):
    """An idle session takes it within seconds, as one text under its hand's
    number, and its sighting ends the hand seen with the text it was put in as."""
    a = launch()
    mid = post(rig, "hello from the lead")
    ref = hand_of(a)
    put = a.host.put[0]
    assert SENDER in first_line(put.text) and mid in first_line(put.text)
    assert "hello from the lead" in put.text
    assert put.sender == SENDER
    assert place(mid) == "hand" and ref == str(hands_of(mid)[0].id)
    see(a, ref)
    assert wait_until(lambda: place(mid) == "neither")
    assert ends(mid) == [books.SEEN]
    digest = rig.daemon.books.last_digest(RECIPIENT)
    assert (digest["ids"], digest["text"]) == ([mid], put.text)
    # The adapter opens no digest: the only one is the sighting's, which the daemon
    # writes itself.
    assert digests_opened == []
    assert [d for d in _digest_rows(RECIPIENT)] == [[mid]]
    assert [p.ref for p in a.host.put] == [ref]


@pytest.mark.parametrize("off", [False, True], ids=["got-it", "never-got-it"])
def test_a_session_that_never_got_comms_start_text_reads_that_it_is_information(
        rig, launch, off):
    from moxi_comms.delivered import INFO_LINE

    a = launch()
    a.agent.without_start_text = off
    post(rig, "hello from the lead")
    hand_of(a)
    lines = a.host.put[0].text.split("\n")
    assert (lines[1] == INFO_LINE) is off
    assert lines[2 if off else 1] == "  hello from the lead"


def _digest_rows(name: str) -> list:
    conn = open_read()
    try:
        return [json.loads(ids) for (ids,) in conn.execute(
            "SELECT ids FROM digests WHERE name = ? ORDER BY id", (name,))]
    finally:
        conn.close()


def test_while_a_turn_runs_the_message_waits_and_goes_two_seconds_after_the_host_can(
        rig, launch):
    """The host is asked first, so nothing moves while a turn runs (`turn-runs`);
    the next question, 2 s later, finds it able and the text goes in."""
    host = Played()
    host.can = PutIn(REFUSED, TURN_RUNS, "a turn runs")
    a = launch(host=host)
    mid = post(rig, "wait for the turn")
    assert wait_until(lambda: host.questions() >= 2)
    settle(a)
    assert host.put == [] and place(mid) == "queue"
    host.can = PutIn("can")
    a.ticks.advance(STEP_S - 0.5)
    a._wake.set()
    settle(a)
    assert host.put == []
    tick(a, 0.5)
    assert wait_until(lambda: len(host.put) == 1)
    assert place(mid) == "hand"


def test_a_text_the_tool_keeps_waiting_stays_handed_until_its_turn_shows_it(rig, launch):
    """It crosses a prompt the person just typed: the host took it and it waits in
    the tool. `not-yet` changes nothing; then it shows."""
    a = launch()
    mid = post(rig, "behind the typed prompt")
    ref = hand_of(a)
    for _ in range(3):
        tick(a)
    assert a.host.shown_asked(ref) >= 3
    assert place(mid) == "hand" and ends(mid) == [None]
    see(a, ref)
    assert wait_until(lambda: ends(mid) == [books.SEEN])
    assert len(a.host.put) == 1


def test_after_the_tool_refuses_the_next_text_comes_a_minute_later_and_nothing_is_written(
        rig, launch):
    """The tool refuses the text (`tool-refused`): reported refused with its
    words, the message is back in the queue and pushed again, and the next text comes a
    minute later by the loop's clock, not 2 s; no row is written meanwhile."""
    host = Played()
    host.takes = [PutIn(REFUSED, TOOL_REFUSED, "Grok says: not now")]
    a = launch(host=host)
    mid = post(rig, "refused once")
    first = hand_of(a)
    assert wait_until(lambda: place(mid) == "queue")
    assert hands_of(mid)[0].refused == "Grok says: not now"
    settle(a)
    before = tables()
    for _ in range(int(REFUSED_WAIT_S // STEP_S) - 1):
        tick(a)
    assert len(host.put) == 1 and tables() == before
    tick(a, STEP_S + 0.5)
    second = hand_of(a, 1)
    assert second != first and place(mid) == "hand"
    assert ends(mid) == [books.REFUSED, None]


def test_a_new_bind_does_not_cut_the_minute_after_a_refusal_short(rig, launch):
    host = Played()
    host.takes = [PutIn(REFUSED, TOOL_REFUSED, "no")]
    a = launch(host=host)
    mid = post(rig, "refused once")
    hand_of(a)
    assert wait_until(lambda: place(mid) == "queue")
    settle(a)
    reboot(rig)
    assert wait_until(lambda: rig.daemon.bindings.get(RECIPIENT) is not None)
    for _ in range(5):
        tick(a)
    assert len(host.put) == 1
    tick(a, REFUSED_WAIT_S)
    assert wait_until(lambda: len(host.put) == 2)


@pytest.mark.parametrize("code", ["which-session", "no-session"])
def test_while_the_host_cant_tell_which_session_is_shown_nothing_is_handed(
        rig, launch, code):
    """A trust or sign-in screen, or no certain session: queued, never handed,
    with the host's reason kept; it goes within 2 s once the host can."""
    host = Played()
    host.can = PutIn(REFUSED, code, "two sessions look resident")
    a = launch(host=host)
    mid = post(rig, "for the right session")
    assert wait_until(lambda: host.questions() >= 2)
    for _ in range(3):
        tick(a)
    assert host.put == [] and place(mid) == "queue" and hands_of(mid) == []
    host.can = PutIn("can")
    tick(a)
    assert wait_until(lambda: len(host.put) == 1)


def test_a_text_that_never_shows_stays_one_open_hand(rig, launch):
    """The tool took it and never shows it: one open hand, asked about at every
    step, never put in again."""
    a = launch()
    mid = post(rig, "never shown")
    ref = hand_of(a)
    for _ in range(5):
        tick(a)
    assert ends(mid) == [None] and [p.ref for p in a.host.put] == [ref]
    assert a.host.shown_asked(ref) >= 5


# --------------------------------------------------------------------------- restarts

def test_a_daemon_restart_before_the_hand_pushes_it_again_and_it_goes_once(rig, launch):
    """Nothing had been typed; after the restart it is pushed again and goes."""
    host = Played()
    host.can = PutIn(REFUSED, TURN_RUNS, "a turn runs")
    a = launch(host=host)
    mid = post(rig, "across a restart")
    assert wait_until(lambda: mid in a.pushed)
    settle(a)
    asked = host.questions()
    reboot(rig)
    # The new bind's install asks once; the host still can't take a text.
    assert wait_until(lambda: host.questions() > asked and mid in a.pushed)
    settle(a)
    host.can = PutIn("can")
    tick(a)
    ref = hand_of(a)
    see(a, ref)
    assert wait_until(lambda: ends(mid) == [books.SEEN])
    assert len(host.put) == 1


def test_a_hand_written_before_the_daemon_died_is_never_had_put_back_and_goes_once(
        rig, launch):
    """The daemon ends between writing the row and its answer. The next question
    brings the hand back (`look`); the host never had it, so it is put back, pushed
    again at once, also in an idle session, and goes in once."""
    host = Played()
    host.can = PutIn(REFUSED, TURN_RUNS, "a turn runs")
    a = launch(host=host)
    mid = post(rig, "written, not answered")
    assert wait_until(lambda: mid in a.pushed)
    taken = rig.daemon.books.take_hand(RECIPIENT, mid, launch=a.claims.key, adapter="grok")
    host.sights[str(taken.id)] = [Shown("never-had-it")]
    host.can = PutIn("can")
    reboot(rig)
    assert wait_until(lambda: host.shown_asked(taken.id) >= 1)
    ref = hand_of(a)
    assert ref != str(taken.id)
    assert ends(mid) == [books.NEVER_HAD_IT, None]
    see(a, ref)
    assert wait_until(lambda: ends(mid) == [books.NEVER_HAD_IT, books.SEEN])
    assert [p.ref for p in host.put] == [ref]


def test_a_second_never_had_it_in_a_row_for_one_message_waits_the_minute(rig, launch):
    a = launch()
    mid = post(rig, "never had, twice")
    first = hand_of(a)
    a.host.sights[first] = [Shown("never-had-it")]
    tick(a)
    second = hand_of(a, 1)
    a.host.sights[second] = [Shown("never-had-it")]
    tick(a)
    assert wait_until(lambda: place(mid) == "queue")
    settle(a)
    for _ in range(5):
        tick(a)
    assert len(a.host.put) == 2
    tick(a, REFUSED_WAIT_S)
    assert wait_until(lambda: len(a.host.put) == 3)


def test_a_message_that_shows_while_the_daemon_is_down_is_seen_at_the_next_question(
        rig, launch):
    """The daemon restarts with the hand open, and the message showed
    while it was down. The loop asks the host: seen, with the text this process put in.
    The restart's routing leaves the sent message alone: no queue row."""
    a = launch()
    mid = post(rig, "shows while down")
    ref = hand_of(a)
    rig.daemon.stop()
    a.host.sights[ref] = [Shown("shown")]
    reboot(rig)
    assert place(mid) in ("hand", "neither")
    assert wait_until(lambda: ends(mid) == [books.SEEN])
    assert rig.daemon.books.last_digest(RECIPIENT)["text"] == a.host.put[0].text
    assert len(a.host.put) == 1


@pytest.mark.parametrize("fault", ["raises", "no-answer"])
def test_put_in_that_raises_after_the_host_took_it_is_never_put_in_again(rig, launch,
                                                                         fault):
    """`put_in` gets no answer, or raises, after the host took the text: the hand
    stays open, no second `put_in`, and the next `shown(ref)` decides."""
    host = Played()
    host.takes = [TurnsError("the terminal host did not answer") if fault == "raises"
                  else TimeoutError("no answer in 5 s")]
    a = launch(host=host)
    mid = post(rig, "taken, unanswered")
    ref = hand_of(a)
    tick(a)
    tick(a)
    assert ends(mid) == [None] and len(host.put) == 1
    see(a, ref)
    assert wait_until(lambda: ends(mid) == [books.SEEN])
    assert rig.daemon.books.last_digest(RECIPIENT)["text"] == host.put[0].text
    assert len(host.put) == 1


def test_a_text_turns_wont_take_is_reported_refused_and_waits_the_minute(rig, launch):
    host = Played()
    host.takes = [ValueError("ref is longer than 256 bytes")]
    a = launch(host=host)
    mid = post(rig, "turns refuses it here")
    hand_of(a)
    assert wait_until(lambda: place(mid) == "queue")
    assert "ref is longer than 256 bytes" in hands_of(mid)[0].refused
    settle(a)
    for _ in range(5):
        tick(a)
    assert len(host.put) == 1
    tick(a, REFUSED_WAIT_S)
    assert wait_until(lambda: len(host.put) == 2)


def test_a_shown_that_raises_reports_nothing_and_asks_again_two_seconds_later(rig,
                                                                             launch):
    """Grok's client dies during the hand: `shown` raises and nothing is
    reported; 2 s later the host has read the conversation again and says shown."""
    a = launch()
    mid = post(rig, "client restarts")
    ref = hand_of(a)
    a.host.sights[ref] = [TurnsError("the terminal host did not answer"),
                          Shown("shown")]
    tick(a)
    assert ends(mid) == [None]
    tick(a)
    assert wait_until(lambda: ends(mid) == [books.SEEN])


def test_when_the_adapter_dies_the_hand_and_the_queue_stay_and_the_name_is_offline(
        rig, launch):
    """The adapter dies, the window lives: its open hand stays open, the next
    message stays queued, and the name is offline."""
    a = launch()
    sent, behind = post(rig, "in hand"), post(rig, "behind it")
    hand_of(a)
    assert wait_until(lambda: behind in a.pushed)
    a.stop()
    assert wait_until(lambda: RECIPIENT not in rig.daemon.bindings)
    assert (ends(sent), place(behind)) == ([None], "queue")


def test_a_new_launch_of_the_name_leaves_the_old_hand_and_takes_the_queue(rig, launch):
    """The old launch's hand stays open; the new session gets what is queued."""
    a = launch()
    old, waiting = post(rig, "for the old launch"), post(rig, "for the new one")
    hand_of(a)
    a.stop()
    assert wait_until(lambda: RECIPIENT not in rig.daemon.bindings)
    b = launch()
    ref = hand_of(b)
    assert b.host.put[0].text.count(waiting) and ends(old) == [None]
    assert hands_of(waiting)[0].id == int(ref)
    assert all(p.ref != str(hands_of(old)[0].id) for p in b.host.put)


@pytest.mark.parametrize("restart", ["none", "daemon", "adapter", "both"])
def test_send_again_puts_it_back_with_the_marked_words_and_let_go_moves_the_next(
        rig, launch, restart):
    """Send again ends the hand, the message is queued and goes in
    as a new hand whose text carries the mark; let go ends it and the next goes. Between
    the choice and the next question (the host can't take a text meanwhile) the daemon,
    the adapter or both may restart: the choice is in the store and nothing else is
    asked."""
    a = launch()
    first, second = post(rig, "one"), post(rig, "two")
    ref = hand_of(a)
    a = _choose(rig, launch, a, restart, ["--send-again", first])
    again = a.host.put[-1]
    assert again.ref != ref
    assert SENT_AGAIN_MARK in first_line(again.text) and first in first_line(again.text)
    assert ends(first) == [books.SENT_AGAIN, None]
    a = _choose(rig, launch, a, restart, ["--let-go", first])
    nxt = a.host.put[-1]
    assert second in first_line(nxt.text) and SENT_AGAIN_MARK not in nxt.text
    assert ends(first) == [books.SENT_AGAIN, books.LET_GO]
    assert hands_of(first)[1].ended_by == SENDER and ends(second) == [None]
    assert str(hands_of(second)[0].id) == nxt.ref


def _choose(rig, launch, a: TerminalAdapter, restart: str, choice: list) -> TerminalAdapter:
    """Make `choice` while the host can't take a text, restart as `restart` says, then
    let the host take one: the adapter that asks next puts exactly one more text in."""
    a.host.can = PutIn(REFUSED, TURN_RUNS, "a turn runs")
    settle(a)
    if restart in ("adapter", "both"):
        a.stop()
        a.host.gone("the adapter ended")
        assert wait_until(lambda: RECIPIENT not in rig.daemon.bindings)
    asked = a.host.questions()
    code, out = rig.cli(["unseen", *choice, RECIPIENT, "--as", SENDER])
    assert code == moxi_exit.OK, out
    if restart in ("daemon", "both"):
        reboot(rig)
    if restart in ("adapter", "both"):
        host = Played()
        host.can = PutIn(REFUSED, TURN_RUNS, "a turn runs")
        a = launch(host=host)
        asked = 0
    elif restart == "daemon":
        assert wait_until(lambda: rig.daemon.bindings.get(RECIPIENT) is not None)
    # The question the choice's push or the new bind's install brings, answered no. A
    # let go pushes nothing: the next question is the one 2 s on.
    if choice[0] == "--send-again" or restart != "none":
        assert wait_until(lambda: a.host.questions() > asked)
    settle(a)
    count = len(a.host.put)
    a.host.can = PutIn("can")
    tick(a)
    assert wait_until(lambda: len(a.host.put) == count + 1), a.host.put
    tick(a)
    assert len(a.host.put) == count + 1
    return a


def test_let_go_lets_the_next_go_within_two_seconds(rig, launch):
    a = launch()
    first, second = post(rig, "one"), post(rig, "two")
    hand_of(a)
    tick(a)
    assert len(a.host.put) == 1
    code, _ = rig.cli(["unseen", "--let-go", first, RECIPIENT, "--as", SENDER])
    assert code == moxi_exit.OK
    tick(a)
    hand_of(a, 1)
    assert second in first_line(a.host.put[1].text)


def test_a_choice_while_the_daemon_is_down_changes_nothing_and_the_hand_is_asked_again(
        rig, launch):
    """The chooser is told nothing changed (75); the hand stays open, and once
    the daemon is back the loop asks the host about the same hand."""
    a = launch()
    mid = post(rig, "one")
    ref = hand_of(a)
    settle(a)
    asked = a.host.shown_asked(ref)
    rig.daemon.stop()
    code, out = rig.cli(["unseen", "--let-go", mid, RECIPIENT, "--as", SENDER])
    assert code == moxi_exit.TEMPFAIL, out
    assert ends(mid) == [None]
    reboot(rig)
    # The new bind's install asks, and the daemon names the same open hand.
    assert wait_until(lambda: a.host.shown_asked(ref) > asked)
    settle(a)
    assert ends(mid) == [None] and len(a.host.put) == 1


def test_a_sighting_before_a_choice_wins_and_the_choice_is_told_when_it_was_seen(
        rig, launch):
    """It shows after the notice, before a choice: seen; a later choice says
    when, and changes nothing."""
    a = launch()
    mid = post(rig, "late")
    see(a, hand_of(a))
    assert wait_until(lambda: ends(mid) == [books.SEEN])
    code, out = rig.cli(["unseen", "--send-again", mid, RECIPIENT, "--as", SENDER])
    assert code == moxi_exit.OK and "It was seen at" in out, out
    tick(a)
    assert len(a.host.put) == 1 and place(mid) == "neither"


@pytest.mark.parametrize("choice", ["--let-go", "--send-again"])
def test_a_sighting_after_a_choice_leaves_the_choice_standing(rig, launch, choice):
    """A report for a hand a person ended meanwhile: the choice is made
    while the loop asks the host, which then says shown. The report is no error: the
    adapter forgets the hand and asks again at once."""
    a = launch()
    mid = post(rig, "one")
    ref = hand_of(a)
    a.host.on_shown = lambda _ref: rig.cli(["unseen", choice, mid, RECIPIENT,
                                            "--as", SENDER])
    a.host.sights[ref] = [Shown("shown")]
    tick(a)
    want = books.LET_GO if choice == "--let-go" else books.SENT_AGAIN
    assert wait_until(lambda: ends(mid)[:1] == [want])
    assert a.open_hand is None or a.open_hand != int(ref)
    if choice == "--send-again":
        assert wait_until(lambda: len(a.host.put) == 2)
        assert SENT_AGAIN_MARK in first_line(a.host.put[1].text)
    else:
        tick(a)
        assert len(a.host.put) == 1 and place(mid) == "neither"


def test_two_senders_messages_go_one_after_the_other_each_with_its_own_sender(rig,
                                                                             launch):
    """Two texts, one hand after the other, each naming its own sender in its
    first line and in `sender`."""
    a = launch()
    first, second = post(rig, "from the lead"), post(rig, "from the boss", author=OTHER)
    ref = hand_of(a)
    tick(a)
    assert len(a.host.put) == 1 and place(second) == "queue"
    see(a, ref)
    hand_of(a, 1)
    (one, two) = a.host.put
    assert (one.sender, two.sender) == (SENDER, OTHER)
    assert SENDER in first_line(one.text) and first in first_line(one.text)
    assert OTHER in first_line(two.text) and second in first_line(two.text)
    assert "from the boss" not in one.text and "from the lead" not in two.text


@pytest.mark.parametrize("outcome", ["interrupted", "failed"])
def test_a_turn_that_took_it_and_was_interrupted_is_seen_and_nothing_goes_again(
        rig, launch, outcome):
    """The turn that took it is interrupted or fails: seen, nothing sent again,
    and the turn's end changes no hand."""
    a = launch()
    mid = post(rig, "one")
    ref = hand_of(a)
    a.host.start_turn()
    a.host.end_turn(outcome)
    tick(a)
    assert ends(mid) == [None]
    see(a, ref)
    assert wait_until(lambda: ends(mid) == [books.SEEN])
    tick(a)
    assert len(a.host.put) == 1


def test_a_clear_with_a_hand_open_keeps_asking_about_the_same_hand(rig, launch):
    """`/clear` with the hand open: the hand stays, and the host still looks in
    the session it was put in."""
    a = launch()
    mid = post(rig, "one")
    ref = hand_of(a)
    a.host.ready("clear")
    tick(a)
    assert ends(mid) == [None] and a.host.shown_asked(ref) >= 1
    see(a, ref)
    assert wait_until(lambda: ends(mid) == [books.SEEN])


def test_a_message_behind_an_open_hand_waits_in_the_queue_until_it_is_seen(rig, launch):
    """Mail behind an open hand waits in the queue, and goes once the hand is seen."""
    a = launch()
    first = post(rig, "one")
    ref = hand_of(a)
    second = post(rig, "two")
    assert wait_until(lambda: second in a.pushed)
    for _ in range(3):
        tick(a)
    assert len(a.host.put) == 1 and place(second) == "queue"
    see(a, ref)
    hand_of(a, 1)
    assert (ends(first), place(second)) == ([books.SEEN], "hand")


def test_a_host_that_doesnt_answer_counts_as_a_no_and_nothing_is_written(rig, launch):
    """`put_in()` raises: a no, with the reason in plain words; queued."""
    host = Played()
    host.can = TurnsError("the terminal host did not answer")
    a = launch(host=host)
    mid = post(rig, "one")
    assert wait_until(lambda: host.questions() >= 2)
    tick(a)
    assert host.put == [] and place(mid) == "queue" and hands_of(mid) == []
    asked = rig.daemon.unseen.asked_at[RECIPIENT]
    assert asked.can is False
    assert "didn't answer" in rig.daemon.unseen.reason_for(RECIPIENT, mid)


def test_when_the_session_ends_with_mail_unsent_the_names_next_session_gets_it(rig,
                                                                              launch):
    """Mail a session never took waits in the queue for the name's next session."""
    host = Played()
    host.can = PutIn(REFUSED, TURN_RUNS, "a turn runs")
    a = launch(host=host)
    mid = post(rig, "one")
    assert wait_until(lambda: mid in a.pushed)
    host.gone("the window closed")
    a.stop()                    # its host's process ended with the window
    assert wait_until(lambda: RECIPIENT not in rig.daemon.bindings)
    assert place(mid) == "queue"
    b = launch()
    hand_of(b)
    assert place(mid) == "hand" and host.put == []


def test_a_message_removed_with_its_hand_open_is_dropped_when_put_back(rig, launch):
    """The sender removes it with the hand open: the hand stays; put back by a
    refusal, it is dropped as withdrawn and never goes in again."""
    rig.shim(name=SENDER)
    a = launch()
    mid = post(rig, "one")
    ref = hand_of(a)
    code, out = rig.cli(["remove", mid], name=SENDER)
    assert ends(mid) == [None], out
    assert hands_of(mid)[0].withdrawn_at is not None
    a.host.sights[ref] = [Shown(REFUSED, TOOL_REFUSED, "not now")]
    tick(a)
    assert wait_until(lambda: ends(mid) == [books.REFUSED])
    tick(a, REFUSED_WAIT_S + STEP_S)
    assert place(mid) == "neither" and len(a.host.put) == 1


def test_after_hours_asleep_the_host_is_asked_first(rig, launch):
    """The machine sleeps for hours: hand and queue unchanged, and the host is
    asked first."""
    a = launch()
    mid = post(rig, "one")
    ref = hand_of(a)
    second = post(rig, "two")
    assert wait_until(lambda: second in a.pushed)
    settle(a)
    before = tables()
    asked = len(a.host.asked)
    rig.clock.advance(6 * 3600)
    tick(a, 6 * 3600)
    assert a.host.asked[asked:asked + 2] == [("can", None), ("shown", ref)]
    assert tables()[0] == before[0] and ends(mid) == [None]


# --------------------------------------------------------------------------- the bind

@pytest.mark.parametrize("which", [1, 2])
def test_a_message_pushed_between_the_binds_answer_and_its_install_goes_in(
        rig, launch, monkeypatch, which):
    """On the first bind and on a later one, what the daemon pushes after the bind's
    answer and before its install is kept, and goes in. The bind's own catch-up pushes
    the queued row right after its answer; the install waits until the daemon has sent
    it (the adapter reads it once the install has let its lock go)."""
    real = binding.register_and_install
    binds = itertools.count(1)
    waited: list = []

    def sent(name: str, mid: str) -> bool:
        bound = rig.daemon.bindings.get(name)
        return bound is not None and mid in bound.delivered

    def wrapped(owner, *args, install, **kwargs):
        def late(client, resp):
            if next(binds) == which:
                waited.append(wait_until(lambda: sent(owner.agent.qualified, mid),
                                         timeout=10.0))
            install(client, resp)
        return real(owner, *args, install=late, **kwargs)

    monkeypatch.setattr(binding, "register_and_install", wrapped)
    a = launch(go=False)
    if which == 1:
        # A launch whose thread is known from its first bind: the read at the bind
        # passes, so the catch-up pushes what waits.
        mid = post(rig, "between, the first bind")
        a.thread_id = a.host.session_id
        a.start()
    else:
        a.start()
        assert wait_until(lambda: a.session is not None and a.host.questions() >= 1)
        rig.daemon.stop()
        mid = post(rig, "between, a later bind")
        reboot(rig)
    assert wait_until(lambda: waited == [True]), waited
    ref = hand_of(a)
    assert hands_of(mid)[0].id == int(ref)
    assert mid in first_line(a.host.put[0].text)


def test_with_nothing_waiting_the_loop_asks_once_after_the_install_and_then_nothing(
        rig, launch):
    a = launch()
    assert wait_until(lambda: a.host.questions() == 1)
    for _ in range(3):
        tick(a)
    assert a.host.questions() == 1 and a.host.put == []


@contextmanager
def _hold_first_reconnect(rig, monkeypatch, *, decline=False, legacy=False):
    """Lose or decline the first answer. Hold its connection in deregistration."""
    prior = rig.daemon
    closing = threading.Event()
    release = threading.Event()
    refusals: list[dict] = []
    real = DaemonClient.bind
    deregister = Daemon._deregister
    register = Daemon._register
    first = True

    def bind(client, **params):
        nonlocal first
        try:
            answer = real(client, **params)
        except DaemonError as exc:
            if exc.code == wire.NAME_HELD:
                refusals.append(exc.data["holder"])
            raise
        if first:
            first = False
            if decline:
                answer.pop("asks", None)
            else:
                raise DaemonTimeout("timeout waiting for bind")
        return answer

    def hold(daemon, conn):
        held = daemon.bindings.get(RECIPIENT)
        if daemon is not prior and held is not None and held.conn is conn:
            closing.set()
            release.wait(PROC_WAIT_S)
        return deregister(daemon, conn)

    def register_legacy(daemon, conn, frame):
        try:
            return register(daemon, conn, frame)
        except Refusal as exc:
            if exc.code == wire.NAME_HELD:
                exc.extra["holder"].pop("same_claim", None)
            raise

    prior.stop()
    with monkeypatch.context() as patch:
        patch.setattr(Daemon, "_deregister", hold)
        patch.setattr(DaemonClient, "bind", bind)
        if legacy:
            patch.setattr(Daemon, "_register", register_legacy)
        try:
            rig.daemon = Daemon(rig.record, clock=rig.clock, start_trim_thread=False)
            yield closing, release, refusals
        finally:
            release.set()


@pytest.mark.parametrize("which", ["claude", "terminal"])
@pytest.mark.parametrize("outcome", ["retry", "expired", "legacy"])
def test_a_reconnect_to_its_own_claim(rig, launch, monkeypatch, caplog, which, outcome):
    _check_own_claim_reconnect(rig, launch, monkeypatch, caplog, which, outcome)


def _check_own_claim_reconnect(
        rig, launch, monkeypatch, caplog, which, outcome, *, decline=False):
    retrying = threading.Event()
    next_try = threading.Event()
    ticks = Ticks()
    monkeypatch.setattr(binding, "monotonic", ticks, raising=False)

    def backoff():
        while True:
            if refusals:
                retrying.set()
                next_try.wait(PROC_WAIT_S)
            yield 0.02

    refusals: list[dict] = []
    if which == "claude":
        adapter = rig.shim(name=RECIPIENT, autoreconnect=True, backoff=backoff())
    else:
        adapter = launch(backoff=backoff())
    assert adapter.claims.state == "bound"

    try:
        with _hold_first_reconnect(rig, monkeypatch, decline=decline,
                                   legacy=outcome == "legacy") as held:
            closing, release, refusals = held
            mid = post(rig, "mail during the restart")
            rig.daemon.start()
            assert closing.wait(PROC_WAIT_S)
            if outcome == "legacy":
                assert wait_until(lambda: adapter.claims.state == "standby")
                assert refusals == [{"qualified": RECIPIENT,
                                     "adapter": rig.daemon.bindings[RECIPIENT].adapter}]
                return

            assert wait_until(lambda: retrying.is_set()
                              or adapter.claims.state == "standby")
            assert adapter.offline and adapter.claims.state == "offline"
            assert adapter.claims.lost is None
            assert refusals == [{"qualified": RECIPIENT, "same_claim": True,
                                 "adapter": rig.daemon.bindings[RECIPIENT].adapter}]
            assert "another session" not in caplog.text
            if outcome == "expired":
                ticks.advance(120)
                next_try.set()
                assert wait_until(lambda: adapter.claims.state == "standby"
                                  and "still held under its own claim key" in caplog.text)
                assert adapter.claims.lost == RECIPIENT
                assert len(refusals) == 2
                assert "another session" not in caplog.text
                return

            release.set()
            assert wait_until(lambda: RECIPIENT not in rig.daemon.bindings)
            next_try.set()
            assert wait_until(lambda: adapter.claims.state == "bound")
            if which == "claude":
                assert wait_until(lambda: any(p["message_id"] == mid for p in adapter.queue))
            else:
                hand_of(adapter)
                assert mid in adapter.host.put[0].text
    finally:
        next_try.set()


def test_an_older_daemon_after_a_restart_leaves_the_session_unbound_and_it_retries(
        rig, launch, monkeypatch, caplog):
    _check_own_claim_reconnect(
        rig, launch, monkeypatch, caplog, "terminal", "retry", decline=True)


def _previous_shim(rig):
    shim = rig.shim(name=RECIPIENT, claim_key="previous-shim",
                    claim_roots=[root_of(os.getpid())])
    shim.stop()
    assert wait_until(lambda: RECIPIENT not in rig.daemon.bindings)
    return shim


@pytest.mark.parametrize("outcome", ["retry", "expired"])
def test_a_replaced_shim_retries_its_own_timed_out_first_bind(
        rig, monkeypatch, caplog, outcome):
    caplog.set_level(logging.INFO, logger=claude_shim.log.name)
    prior = _previous_shim(rig)
    retrying = threading.Event()
    next_try = threading.Event()
    ticks = Ticks()
    monkeypatch.setattr(binding, "monotonic", ticks)

    def backoff():
        retrying.set()
        next_try.wait(PROC_WAIT_S)
        yield 0
        yield from itertools.repeat(PROC_WAIT_S)

    shim = rig.shim(start=False, autoreconnect=True, backoff=backoff(),
                    claim_key=prior.claims.key, session_id=prior.session_id)
    assert shim.identity is None and shim.claims.ever_held

    try:
        with _hold_first_reconnect(rig, monkeypatch) as (closing, release, refusals):
            mid = post(rig, "mail for the replacement")
            rig.daemon.start()
            shim.start(tolerate_offline=True)
            assert closing.wait(PROC_WAIT_S)
            assert wait_until(lambda: retrying.is_set() or shim.claims.state == "standby")
            assert refusals == [{"qualified": RECIPIENT, "adapter": "claude-shim",
                                 "same_claim": True}]
            assert shim.offline and shim.claims.state == "offline"
            assert shim.claims.lost is None
            assert shim.statuses == [claude_shim.TOLERATED_OFFLINE_MESSAGE]
            assert "another session" not in caplog.text

            if outcome == "expired":
                ticks.advance(binding.OWN_CLAIM_RETRY_S)
                next_try.set()
                assert wait_until(lambda: binding.OWN_CLAIM_STILL_HELD in shim.statuses)
                assert shim.claims.state == "standby" and shim.claims.lost == RECIPIENT
                assert shim.ended_because == binding.OWN_CLAIM_STILL_HELD
                assert binding.OWN_CLAIM_STILL_HELD in caplog.text
                assert "another session" not in caplog.text
                assert len(refusals) == 2
            else:
                release.set()
                assert wait_until(lambda: RECIPIENT not in rig.daemon.bindings)
                next_try.set()
                assert wait_until(lambda: any(p["message_id"] == mid for p in shim.queue))
                assert shim.claims.state == "bound" and shim.identity == RECIPIENT
    finally:
        shim.stop()
        next_try.set()


@pytest.mark.parametrize("previously_held", [
    pytest.param(True, id="replacement"),
    pytest.param(False, id="never-held"),
])
def test_a_shim_supervisor_refused_by_another_session(rig, monkeypatch, previously_held):
    prior = _previous_shim(rig) if previously_held else None
    holder = rig.shim(name=RECIPIENT)
    shim = rig.shim(start=False, name=RECIPIENT, autoreconnect=True,
                    backoff=itertools.repeat(PROC_WAIT_S),
                    claim_key=prior.claims.key if prior else None)
    assert shim.identity is None and shim.claims.ever_held is previously_held
    assert holder.claims.key != shim.claims.key
    real = DaemonClient.bind
    attempts = []

    def bind(client, **params):
        attempts.append(params)
        if len(attempts) == 1:
            raise DaemonTimeout("timeout waiting for bind")
        return real(client, **params)

    monkeypatch.setattr(DaemonClient, "bind", bind)
    shim.start(tolerate_offline=True)
    status = claude_shim.REFUSED_TERMINAL if previously_held else claude_shim.REFUSED_WAITING
    assert wait_until(lambda: len(shim.statuses) == 2)
    assert shim.statuses == [claude_shim.TOLERATED_OFFLINE_MESSAGE, status]
    assert len(attempts) == 2
    if previously_held:
        assert shim.claims.state == "standby" and shim.claims.lost == RECIPIENT
        assert wait_until(lambda: not shim._supervisor.is_alive())
        assert shim.ended_because.startswith("name held by another session")
    else:
        assert shim.claims.state == "waiting" and shim.claims.lost is None
        assert shim.claims.may_register() and shim._supervisor.is_alive()


def test_a_different_refusal_starts_a_new_own_claim_retry_window(monkeypatch):
    ticks = Ticks()
    monkeypatch.setattr(binding, "monotonic", ticks)
    retry = binding.OwnClaimRetry()
    own = DaemonError("held", wire.NAME_HELD, {"holder": {"same_claim": True}})
    other = DaemonError("reserved", wire.NAME_RESERVED)
    assert retry.on_refused(own, ever_held=True) == binding.RETRY_OWN_CLAIM
    ticks.advance(119)
    assert retry.on_refused(other, ever_held=True) is None
    ticks.advance(1)
    assert retry.on_refused(own, ever_held=True) == binding.RETRY_OWN_CLAIM
    ticks.advance(120)
    assert retry.on_refused(own, ever_held=True) == binding.OWN_CLAIM_EXPIRED


@pytest.mark.parametrize("which", ["claude", "terminal"])
@pytest.mark.parametrize("same", [False, True], ids=["other-claim", "same-claim"])
def test_a_launch_refuses_a_held_name_in_one_attempt(rig, launch, monkeypatch, which, same):
    holder = rig.shim(name=RECIPIENT)
    if which == "claude":
        adapter = rig.shim(name=RECIPIENT, autoreconnect=True, start=False)
        monkeypatch.setattr(adapter, "WAIT_WHEN_HELD", False)
        monkeypatch.setattr(adapter, "listen_claims", False)
    else:
        adapter = launch(go=False)
    attempts = []
    bind = DaemonClient.bind

    def count(client, **params):
        attempts.append(params)
        if same:
            params["claim"] = holder.claims.key
        return bind(client, **params)

    monkeypatch.setattr(DaemonClient, "bind", count)
    with pytest.raises(DaemonError) as refused:
        adapter.start()
    assert len(attempts) == 1
    assert refused.value.data["holder"].get("same_claim") is (True if same else None)
    assert str(refused.value) == f"{RECIPIENT} is already bound (adapter claude-shim)"
    assert word.exit_of(word.word_for(refused.value)) == 3


# --------------------------------------------------------------------------- answers

class _Client:
    """A daemon client whose answers the test sets, method by method."""

    def __init__(self, answers):
        self.answers = answers
        self.calls: list = []
        self.connected = True

    def call(self, method, params=None):
        self.calls.append((method, dict(params or {})))
        answer = self.answers[method]
        if isinstance(answer, list):
            answer = answer.pop(0) if len(answer) > 1 else answer[0]
        if isinstance(answer, BaseException):
            raise answer
        return answer


def _bare(tmp_path, host: Played) -> TerminalAdapter:
    agent = AcpAgent(qualified=RECIPIENT, name=RECIPIENT, scope="global",
                     cwd=str(tmp_path), harness="grok", directors=[])
    a = TerminalAdapter(agent, find=fake_find(host), harness_pid=os.getpid(),
                        autoreconnect=False, ask_clock=Ticks())
    a.session = host
    return a


HAND = {"hand": 7, "message_id": "123", "recipient": RECIPIENT, "state": "open",
        "adapter": "grok", "queued_at": "2026-01-01T00:00:00Z",
        "sent_at": "2026-01-01T00:00:01Z", "told_at": None, "told_to": None,
        "ended_at": None, "ended_by": None, "refused": None, "withdrawn_at": None}


def test_a_hand_with_told_to_and_a_key_this_adapter_doesnt_know_reads_fine(tmp_path):
    host = Played()
    host.sights["7"] = [Shown("shown")]
    a = _bare(tmp_path, host)
    looked = {**HAND, "do": "look", "told_to": [SENDER, "herald"], "colour": "new"}
    ended = {**HAND, "state": "seen", "told_to": [SENDER, "herald"], "moved": True,
             "dropped": None, "later": {"x": 1}}
    client = _Client({"hand_next": looked, "hand_report": ended})
    a._daemon = client
    a.step()
    assert [m for m, _ in client.calls] == ["hand_next", "hand_report"]
    assert client.calls[1][1] == {"hand": 7, "state": "shown"}
    assert a.open_hand is None and host.put == []


def test_a_daemon_error_is_logged_once_and_the_next_step_tries_again(tmp_path, caplog):
    host = Played()
    a = _bare(tmp_path, host)
    a.pushed.add("123")
    a._daemon = _Client({"hand_next": [DaemonError("disk full"), DaemonError("disk full"),
                                       {"do": "nothing"}]})
    with caplog.at_level(logging.WARNING, logger=terminal_session.log.name):
        a.step()
        a.step()
    said = [r for r in caplog.records if "disk full" in r.getMessage()]
    assert len(said) == 1
    a.step()
    assert len(a._daemon.calls) == 3 and host.put == []


def test_the_turns_code_and_reason_go_to_the_daemon_as_they_came(tmp_path):
    host = Played()
    host.can = PutIn(REFUSED, "which-session", "two new sessions at once")
    a = _bare(tmp_path, host)
    a._daemon = client = _Client({"hand_next": {"do": "nothing"}})
    a.pushed.add("12")
    a.step()
    assert client.calls == [("hand_next", {"can": False, "code": "which-session",
                                           "reason": "two new sessions at once",
                                           "message_id": "12"})]


def test_a_look_never_puts_a_text_in(tmp_path):
    host = Played()
    a = _bare(tmp_path, host)
    a._daemon = _Client({"hand_next": {**HAND, "do": "look"},
                         "hand_report": {**HAND}})
    a.step()
    assert [c for c, _ in host.asked] == ["can", "shown"] and host.put == []


# --------------------------------------------------------------------------- reasons

def test_the_hosts_reason_shows_in_explain_and_agents_and_goes_once_it_was_seen(
        rig, launch):
    host = Played()
    host.can = PutIn(REFUSED, "which-session", "two sessions look resident")
    a = launch(host=host)
    mid = post(rig, "one")
    assert wait_until(lambda: host.questions() >= 2)

    def reasons():
        info = rig.daemon._explain_query({"identity": RECIPIENT, "message_id": mid})
        mine = next(b for b in rig.daemon._agents_query({})["bindings"]
                    if b["qualified"] == RECIPIENT)
        return info["delivery"].get("unsent_reason"), mine["unsent_reason"]

    assert reasons() == ("two sessions look resident", "two sessions look resident")
    code, out = rig.cli(["agents"])
    assert code == moxi_exit.OK
    assert f"unsent: {RECIPIENT}: its session's words: two sessions look resident" in out
    host.can = PutIn("can")
    tick(a)
    ref = hand_of(a)
    assert ends(mid) == [None] and reasons() == (None, None)
    see(a, ref)
    assert wait_until(lambda: ends(mid) == [books.SEEN])
    assert reasons() == (None, None)
    code, out = rig.cli(["agents"])
    assert "unsent:" not in out


def test_the_tools_reason_from_a_later_look_reaches_the_row_explain_and_agents(
        rig, launch):
    """The host took the text, and the tool refuses it afterwards: `shown` says so, and
    its words stay while the message waits, also over a hand the host never had."""
    a = launch()
    mid = post(rig, "one")
    ref = hand_of(a)
    a.host.sights[ref] = [Shown(REFUSED, TOOL_REFUSED, "Grok says: queue is full")]
    tick(a)
    assert wait_until(lambda: ends(mid) == [books.REFUSED])
    assert hands_of(mid)[0].refused == "Grok says: queue is full"
    settle(a)

    def reasons():
        info = rig.daemon._explain_query({"identity": RECIPIENT, "message_id": mid})
        mine = next(b for b in rig.daemon._agents_query({})["bindings"]
                    if b["qualified"] == RECIPIENT)
        return info["delivery"].get("unsent_reason"), mine["unsent_reason"]

    assert reasons() == ("Grok says: queue is full", "Grok says: queue is full")
    tick(a, REFUSED_WAIT_S + STEP_S)
    a.host.sights[hand_of(a, 1)] = [Shown("never-had-it")]
    a.host.can = PutIn(REFUSED, "turn-runs")
    tick(a)
    assert wait_until(lambda: ends(mid) == [books.REFUSED, books.NEVER_HAD_IT])
    assert reasons() == ("Grok says: queue is full", "Grok says: queue is full")
    a.host.can = PutIn("can")
    tick(a)
    see(a, hand_of(a, 2))
    assert wait_until(lambda: ends(mid)[-1] == books.SEEN)
    assert reasons() == (None, None)


def test_a_reason_shows_in_agents_only_while_mail_waits(rig, launch):
    host = Played()
    host.can = PutIn(REFUSED, "no-session", "no session is shown yet")
    launch(host=host)
    assert wait_until(lambda: host.questions() >= 1)
    _code, out = rig.cli(["agents"])
    assert "unsent:" not in out


# --------------------------------------------------------------------------- the send

def _asking_binding(rig, launch) -> TerminalAdapter:
    host = Played()
    host.can = PutIn(REFUSED, TURN_RUNS, "a turn runs")
    rig.shim(name=SENDER)
    return launch(host=host)


def test_a_send_to_a_session_that_asks_says_handed_over_and_never_delivered(rig, launch):
    _asking_binding(rig, launch)
    words = sending.HANDED_NOTE.format(name=RECIPIENT)
    for argv in (["send", "--posture", "none", RECIPIENT, "one"],
                 ["send", "--check", "--posture", "none", RECIPIENT, "one"]):
        code, out = rig.cli(argv, name=SENDER)
        assert code == moxi_exit.OK, out
        assert words in out and "delivered" not in out, out
    from moxi_comms import api
    from test_api import _sender

    with rig.session_holding(_sender(rig, SENDER)) as path:
        got = api.send(api.Sender.socket(path), RECIPIENT, "two", posture="none")
        checked = api.check(api.Sender.socket(path), RECIPIENT, "three", posture="none")
    for result in (got, checked):
        (r,) = result.recipients
        assert (r.delivery, r.reason) == (sending.DELIVERY_WAITING, words)
        assert all("delivered" not in line for line in result.lines())


def test_a_send_to_every_other_harness_reads_as_before(rig, launch):
    _asking_binding(rig, launch)
    rig.shim(name="reviewer")
    code, out = rig.cli(["send", "--posture", "none", "reviewer", "one"], name=SENDER)
    assert code == moxi_exit.OK and "handed over" not in out, out
    from moxi_comms import api
    from test_api import _sender

    with rig.session_holding(_sender(rig, SENDER)) as path:
        got = api.send(api.Sender.socket(path), f"reviewer,{RECIPIENT}", "two",
                       posture="none")
    assert [(r.qualified, r.delivery) for r in got.recipients] == [
        ("reviewer", "live"), (RECIPIENT, sending.DELIVERY_WAITING)]
    assert got.recipients[0].reason is None


def test_held_and_unbound_come_before_the_handed_words(rig, launch):
    _asking_binding(rig, launch)
    code, out = rig.cli(["send", "--held", "--posture", "none", RECIPIENT, "one"],
                        name=SENDER)
    assert code == moxi_exit.OK, out
    assert "handed over" not in out and sending.HELD_NOTE.format(name=RECIPIENT) in out


def test_an_older_daemons_session_answer_without_asks_reads_as_today(rig, launch,
                                                                     monkeypatch):
    _asking_binding(rig, launch)
    real = rig.daemon._session_query

    def older(frame):
        answer = real(frame)
        answer.pop("asks", None)
        return answer

    monkeypatch.setattr(rig.daemon, "_session_query", older)
    code, out = rig.cli(["send", "--posture", "none", RECIPIENT, "one"], name=SENDER)
    assert code == moxi_exit.OK and "handed over" not in out, out


def test_a_send_to_a_session_that_asks_queries_no_bindings(rig, launch, monkeypatch):
    """The handed words come from the `session` answer the cache read already has: a
    send to a bound name still makes no `agents` query."""
    _asking_binding(rig, launch)
    original = DaemonClient.call

    def refusing_lookup(self, kind, params=None, **kw):
        if kind == "agents":
            raise AssertionError("a bound send must not query bindings")
        return original(self, kind, params, **kw)

    monkeypatch.setattr(DaemonClient, "call", refusing_lookup)
    code, out = rig.cli(["send", "--posture", "none", RECIPIENT, "one"], name=SENDER)
    assert code == moxi_exit.OK and "handed over" in out, out


# --------------------------------------------------------------------------- open sessions

LEFT = sending.HANDED_NOTE.format(name=RECIPIENT) + sending.LEFT_SESSION


class _Found:
    """What turns' `find` hands the send: a session of its own on the played host, which
    the send closes when it is done."""

    def __init__(self, host: Played):
        self.host = host
        self.closed = False

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self.closed = True

    def put_in(self, *args, **kw):
        return self.host.put_in(*args, **kw)


def _hosts_by_session(monkeypatch, *hosts, raises=None) -> list:
    """turns' `find(session_id=)` finds each played host by its session id, or raises
    `raises`; the ids asked, in order, are kept."""
    import moxi_turns

    by_id = {host.session_id: host for host in hosts}
    asked: list = []

    def find(*, session_id=None, **_kw):
        asked.append(session_id)
        if raises is not None:
            raise raises
        found = by_id.get(session_id)
        return None if found is None else _Found(found)

    monkeypatch.setattr(moxi_turns, "find", find)
    return asked


def _reported(rig, host: Played, name: str = RECIPIENT) -> None:
    """Wait until the daemon's `session` answer for `name` names the host's session."""
    assert wait_until(lambda: rig.daemon._session_query({"identity": name}).get(
        "session_id") == host.session_id)


def _counted(rig, launch, monkeypatch, sessions) -> Played:
    host = Played()
    host.can = PutIn(REFUSED, TURN_RUNS, "a turn runs", sessions=sessions)
    rig.shim(name=SENDER)
    launch(host=host)
    _reported(rig, host)
    _hosts_by_session(monkeypatch, host)
    return host


def _what_a_sender_reads(rig) -> list:
    """The NOTE lines and the recipient's data of `send`, `send --check`, a reply and
    the message tools, each to RECIPIENT."""
    from moxi_comms import api
    from test_api import _sender

    read = []
    for argv in (["send", "--posture", "none", RECIPIENT, "one"],
                 ["send", "--check", "--posture", "none", RECIPIENT, "one"]):
        code, out = rig.cli(argv, name=SENDER)
        assert code == moxi_exit.OK, out
        read.append([line for line in out.splitlines() if RECIPIENT + ":" in line])
    mid = post(rig, "a question", to=SENDER, author=RECIPIENT)
    code, out = rig.cli(["reply", "--posture", "none", mid, "an answer"], name=SENDER)
    assert code == moxi_exit.OK, out
    read.append([line for line in out.splitlines() if RECIPIENT + ":" in line])
    with rig.session_holding(_sender(rig, SENDER)) as path:
        got = api.send(api.Sender.socket(path), RECIPIENT, "two", posture="none")
        checked = api.check(api.Sender.socket(path), RECIPIENT, "three", posture="none")
    for result in (got, checked):
        (r,) = result.recipients
        assert r.delivery == sending.DELIVERY_WAITING
        read.append([r.reason])
    return read


def test_several_open_sessions_add_the_sentence_wherever_the_sender_reads(
        rig, launch, monkeypatch):
    _counted(rig, launch, monkeypatch, "several")
    assert _what_a_sender_reads(rig) == [[LEFT]] * 5


@pytest.mark.parametrize("sessions", ["one", "unknown", "two-or-so", None])
def test_any_other_count_gives_the_handed_words_word_for_word(rig, launch, monkeypatch,
                                                              sessions):
    host = _counted(rig, launch, monkeypatch, sessions)
    before = host.questions()
    words = sending.HANDED_NOTE.format(name=RECIPIENT)
    assert _what_a_sender_reads(rig) == [[words]] * 5
    assert host.questions() > before


@pytest.mark.parametrize("how", ["no-host", "raises", "find-raises", "older-turns"])
def test_no_host_an_error_or_an_older_turns_gives_the_handed_words(rig, launch,
                                                                   monkeypatch, how):
    host = Played()
    host.can = PutIn(REFUSED, TURN_RUNS, "a turn runs", sessions="several")
    rig.shim(name=SENDER)
    launch(host=host)
    _reported(rig, host)
    if how == "no-host":
        _hosts_by_session(monkeypatch)
    elif how == "find-raises":
        _hosts_by_session(monkeypatch, host, raises=TurnsError("an endpoint too old"))
    else:
        _hosts_by_session(monkeypatch, host)
    if how == "raises":
        host.can = TurnsError("the host didn't answer")
    if how == "older-turns":
        monkeypatch.setattr(sending, "SESSIONS_TURNS_INTERFACE", 999)
    code, out = rig.cli(["send", "--posture", "none", RECIPIENT, "one"], name=SENDER)
    assert code == moxi_exit.OK, out
    assert sending.HANDED_NOTE.format(name=RECIPIENT) in out
    assert sending.LEFT_SESSION.strip() not in out


def test_held_unbound_and_other_harnesses_are_not_asked(rig, launch, monkeypatch):
    host = _counted(rig, launch, monkeypatch, "several")
    asked = _hosts_by_session(monkeypatch, host)
    rig.shim(name="reviewer")
    for argv in (["send", "--held", "--posture", "none", RECIPIENT, "one"],
                 ["send", "--posture", "none", "reviewer", "one"],
                 ["send", "--new-name", "--posture", "none", "nobody-bound", "one"]):
        code, out = rig.cli(argv, name=SENDER)
        assert code == moxi_exit.OK, out
        assert sending.LEFT_SESSION.strip() not in out
    assert asked == []


class _Silent:
    """A terminal host found by its session id whose `put_in` never answers until the
    test lets it go."""

    def __init__(self, session_id: str, let_go):
        self.session_id = session_id
        self.let_go = let_go

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False

    def put_in(self, *_args, **_kw):
        self.let_go.wait(30)
        return PutIn(REFUSED, TURN_RUNS, sessions="several")


def test_one_deadline_bounds_every_question_of_a_send(rig, launch, monkeypatch):
    """Three hosted recipients that say `several` and three whose host never answers:
    the send waits once, not once for each, and the silent ones get B2's words."""
    import threading

    import moxi_turns

    monkeypatch.setattr(sending, "SESSIONS_WAIT_S", 0.5)
    let_go = threading.Event()
    rig.shim(name=SENDER)
    talking = [f"talk{n}" for n in range(3)]
    silent = [f"mute{n}" for n in range(3)]
    found = {}
    for name in talking + silent:
        host = Played(session_id=f"ses-{name}")
        host.can = PutIn(REFUSED, TURN_RUNS, "a turn runs", sessions="several")
        launch(host=host, name=name)
        _reported(rig, host, name)
        found[host.session_id] = (_Found(host) if name in talking
                                  else _Silent(host.session_id, let_go))
    monkeypatch.setattr(moxi_turns, "find", lambda *, session_id=None, **_kw:
                        found.get(session_id))
    real, spent = sending._several_open, []

    def timed(targets):
        began = time.monotonic()
        try:
            return real(targets)
        finally:
            spent.append(time.monotonic() - began)

    monkeypatch.setattr(sending, "_several_open", timed)
    try:
        code, out = rig.cli(["send", "--posture", "none", ",".join(talking + silent),
                             "one"], name=SENDER)
    finally:
        let_go.set()
    assert code == moxi_exit.OK, out
    for name in talking:
        assert sending.HANDED_NOTE.format(name=name) + sending.LEFT_SESSION in out
    for name in silent:
        line = next(line for line in out.splitlines() if f"NOTE: {name}:" in line)
        assert line == sending.HANDED_NOTE.format(name=name)
    # The silent hosts' wait once, not once for each of the three.
    (took,) = spent
    assert sending.SESSIONS_WAIT_S * 0.9 <= took < 2 * sending.SESSIONS_WAIT_S, took


# --------------------------------------------------------------------------- the launch

@pytest.mark.skipif(sys.platform == "win32",
                    reason="the record was taken on Linux, and its paths are POSIX paths")
def test_moxi_comms_acp_composes_and_prints_what_it_did_before(tmp_path, capsys,
                                                               monkeypatch):
    """Its composed command, printed plan, environment, Windows spawn and the adapter's
    spec, normalised, equal the record in `fixtures/acp_compose.json`."""
    assert compose(tmp_path, capsys, monkeypatch) == json.loads(
        FIXTURE.read_text(encoding="utf-8"))


def test_the_terminal_dry_run_shows_the_hosts_words_no_tools_and_the_cli_layer_one(
        tmp_path, capsys):
    extra = tmp_path / "seat.md"
    extra.write_text("Seat instructions here.\n", encoding="utf-8")
    code = cli.main(["terminal", "--harness", "grok", "--name", RECIPIENT,
                     "--cwd", str(tmp_path), "--instructions-file", str(extra),
                     "--dry-run", "--", "grok", "--model", "grok-code", "--", "x"],
                    prog="moxi comms")
    assert code == moxi_exit.OK
    out = capsys.readouterr().out
    assert "terminal   grok (in this terminal, a new session at this launch)" in out
    assert "  tools " not in out and "token" not in out
    launch_line = next(line for line in out.splitlines() if line.startswith("  launch"))
    words = launch_line.split()
    assert Path(words[1]).stem == acp_wrapper.TERMINAL_HOST   # `.exe` on Windows
    assert words[2:6] == ["--harness", "grok", "--cwd", str(tmp_path)]
    assert words[-6:] == ["--", "grok", "--model", "grok-code", "--", "x"]
    told = words[words.index("--instructions-file") + 1]
    args = acp_wrapper.terminal_args(["--harness", "grok", "--name", RECIPIENT,
                                      "--cwd", str(tmp_path), "--instructions-file",
                                      str(extra), "--", "grok"])
    item = acp_wrapper.plan(args, check_profile=lambda *_: None, host=acp_wrapper.TERMINAL)
    content = open(told, encoding="utf-8").read()
    assert content == acp_wrapper.render_instructions(item, None, form=None)
    assert "moxi comms send" in content and "Seat instructions here." in content
    assert item.tools_url is None and item.writes_layer_one


@pytest.mark.parametrize("argv, words", [
    (["--harness", "grok", "--name", RECIPIENT, "--dry-run"], "after --"),
    (["--harness", "grok", "--name", RECIPIENT, "--dry-run", "--"], "after --"),
    (["--harness", "grok", "--name", RECIPIENT, "--resume", "s", "--", "grok"],
     "unrecognized arguments"),
    (["--harness", "grok", "--name", RECIPIENT, "--mode", "m", "--", "grok"],
     "unrecognized arguments"),
    (["--harness", "grok", "--name", RECIPIENT, "--agent-arg", "w", "--", "grok"],
     "unrecognized arguments"),
    (["--harness", "grok", "--name", RECIPIENT, "--model", "m", "--", "grok"],
     "unrecognized arguments"),
    (["--harness", "grok", "--name", RECIPIENT, "--effort", "high", "--", "grok"],
     "unrecognized arguments"),
    (["--harness", "grok", "--name", RECIPIENT, "--add-dir", "d", "--", "grok"],
     "unrecognized arguments"),
    (["--harness", "grok", "--name", RECIPIENT, "--off-posture", "--", "grok"],
     "unrecognized arguments"),
])
def test_the_terminal_command_takes_its_options_and_a_command_after_the_dashes(
        capsys, argv, words):
    with pytest.raises(SystemExit) as raised:
        acp_wrapper.terminal_main(argv)
    assert raised.value.code == moxi_exit.USAGE
    assert words in capsys.readouterr().err


def test_the_acp_hosts_options_after_the_dashes_reach_the_terminal_host_untouched(
        tmp_path):
    """After `--` the ACP host's options are the tool's own words: the terminal host
    gets them as given, nothing of them goes before `--`, and the launch is stamped
    with no shell reach, as it carries no comms tools."""
    tail = ["grok", "--model", "m", "--effort", "high", "--add-dir", "d",
            "--off-posture", "--mode", "auto", "--agent-arg", "w"]
    args = acp_wrapper.terminal_args(["--harness", "grok", "--name", RECIPIENT,
                                      "--cwd", str(tmp_path), "--", *tail])
    item = acp_wrapper.plan(args, check_profile=lambda *_: None,
                            endpoint=lambda: ("http://127.0.0.1:9/mcp", ""),
                            host=acp_wrapper.TERMINAL)
    argv = item.host_argv("moxi-turns-terminal-host")
    at = argv.index("--")
    assert argv[at + 1:] == tail
    assert argv[1:5] == ["--harness", "grok", "--cwd", str(tmp_path)]
    assert argv[5:at] == ["--instructions-file", str(item.instructions)]
    assert item.flags == [] and item.tools_url is None and not item.shell_reach_off
    assert SHELL_REACH_ENV not in item.env({SHELL_REACH_ENV: SHELL_REACH_OFF})


def test_a_harness_comms_has_no_adapter_kind_for_is_refused(capsys, monkeypatch):
    monkeypatch.setattr(acp_wrapper, "start", _never_started)
    code = acp_wrapper.terminal_main(["--harness", "nothing-known", "--name", RECIPIENT,
                                      "--", "tool"])
    assert code == moxi_exit.USAGE
    assert "comms has no adapter for 'nothing-known'" in capsys.readouterr().err


def test_a_turns_without_interface_12_is_refused_before_anything_starts(capsys,
                                                                        monkeypatch):
    real = modules.load

    def older(name, *args, interface=None, **kwargs):
        if name == "turns" and interface == acp_wrapper.TERMINAL_TURNS_INTERFACE:
            return SimpleNamespace(ok=False, reason="it offers interfaces up to 11",
                                   api=None, state="no-interface")
        return real(name, *args, interface=interface, **kwargs)

    monkeypatch.setattr(modules, "load", older)
    monkeypatch.setattr(acp_wrapper, "start", _never_started)
    code = acp_wrapper.terminal_main(["--harness", "grok", "--name", RECIPIENT, "--",
                                      "grok"])
    assert code == moxi_exit.ERROR
    err = capsys.readouterr().err
    assert "needs turns' interface 12" in err and "it offers interfaces up to 11" in err


def test_this_turns_offers_interface_12():
    assert modules.load("turns", interface=acp_wrapper.TERMINAL_TURNS_INTERFACE).ok


def _never_started(*_args, **_kwargs):
    raise AssertionError("the host was started")


_LAUNCH_CHILD = textwrap.dedent("""
    import json, sys
    from moxi_comms.adapters import acp_wrapper
    from moxi_comms.client import DaemonClient

    cwd, how, host = sys.argv[1], sys.argv[2], sys.argv[3]
    execs = []
    if how == "older":
        real = DaemonClient.bind

        def older(self, *args, **kwargs):
            answer = real(self, *args, **kwargs)
            answer.pop("asks", None)
            return answer

        DaemonClient.bind = older

    def exec_(binary, argv, env):
        execs.append([str(binary), list(argv)])
        print(json.dumps({"execs": execs, "env": sorted(env)}), flush=True)
        return 0

    args = acp_wrapper.terminal_args(["--harness", "grok", "--name", "helper",
                                      "--cwd", cwd, "--", "grok", "--model", "x"])
    item = acp_wrapper.plan(args, check_profile=lambda *_: None, host=acp_wrapper.TERMINAL)
    print(json.dumps({"claim": str(item.claim_socket), "dir": str(item.dir)}), flush=True)
    kwargs = {} if how == "refuses" else {"exec_": exec_}
    code = acp_wrapper.start(item, host, prog="moxi-comms-terminal", ready_wait_s=8.0,
                             roster={}, **kwargs)
    print(json.dumps({"code": code, "execs": execs}), flush=True)
    raise SystemExit(code)
""")


def _launch_child(tmp_path, how: str, host: str = "/opt/terminal-host"):
    proc = subprocess.run(
        [sys.executable, "-c", _LAUNCH_CHILD, str(tmp_path), how, host],
        env=dict(os.environ), capture_output=True, text=True, timeout=60)
    lines = [json.loads(line) for line in proc.stdout.splitlines() if line.startswith("{")]
    return proc, lines


@LAUNCHES
def test_an_older_daemon_refuses_the_launch_before_the_host_starts(rig, tmp_path):
    proc, lines = _launch_child(tmp_path, "older")
    assert proc.returncode == moxi_exit.TEMPFAIL, proc.stderr
    assert lines[-1] == {"code": moxi_exit.TEMPFAIL, "execs": []}
    assert OLDER_DAEMON in proc.stderr
    assert wait_until(lambda: RECIPIENT not in rig.daemon.bindings)


@LAUNCHES
def test_a_taken_name_refuses_the_launch_before_the_host_starts(rig, tmp_path):
    rig.shim(name=RECIPIENT)
    proc, lines = _launch_child(tmp_path, "taken")
    assert proc.returncode == moxi_exit.REFUSED, proc.stderr
    assert lines[-1] == {"code": moxi_exit.REFUSED, "execs": []}


@LAUNCHES
def test_a_daemon_that_is_down_refuses_the_launch_before_the_host_starts(rig, tmp_path):
    rig.daemon.stop()
    proc, lines = _launch_child(tmp_path, "down")
    assert proc.returncode == moxi_exit.TEMPFAIL, proc.stderr
    assert lines[-1] == {"code": moxi_exit.TEMPFAIL, "execs": []}


@LAUNCHES
def test_the_launch_binds_before_the_host_starts_and_stamps_no_tools(
        rig, tmp_path):
    proc = subprocess.Popen(
        [sys.executable, "-c", _LAUNCH_CHILD + "\nsys.stdin.readline()\n", str(tmp_path),
         "binds", "/opt/terminal-host"],
        env=dict(os.environ), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, text=True)
    try:
        told = {}
        while "execs" not in told:
            line = proc.stdout.readline()
            assert line, proc.stderr.read()
            told = json.loads(line)
        ((binary, argv),) = told["execs"]
        assert binary == "/opt/terminal-host"
        assert argv[-4:] == ["--", "grok", "--model", "x"]
        assert "--instructions-file" in argv
        assert not {"MOXI_COMMS_TOOLS_URL", "MOXI_COMMS_TOOLS_TOKEN"} & set(told["env"])
        from moxi_comms.mcp import additions
        assert additions.TOKEN_ENV not in told["env"]
        assert additions.URL_ENV not in told["env"]
        b = rig.daemon.bindings[RECIPIENT]
        assert (b.adapter, b.asks) == ("grok", True)
    finally:
        proc.communicate("\n", timeout=30)
    assert wait_until(lambda: RECIPIENT not in rig.daemon.bindings)


@LAUNCHES
def test_a_host_that_refuses_to_start_gives_its_exit_code_and_frees_the_name(
        rig, tmp_path):
    host = tmp_path / "refusing-host"
    host.write_text(f"#!{sys.executable}\nimport sys\n"
                    "print('Grok 0.9 is too old for this', file=sys.stderr)\n"
                    "raise SystemExit(2)\n", encoding="utf-8")
    host.chmod(0o755)
    proc, lines = _launch_child(tmp_path, "refuses", str(host))
    assert proc.returncode == 2, proc.stderr
    assert "Grok 0.9 is too old for this" in proc.stderr
    assert wait_until(lambda: RECIPIENT not in rig.daemon.bindings, timeout=20.0)
    # The adapter is gone: it removes its claim socket and the launch's folder as it
    # ends.
    made = lines[0]
    assert wait_until(lambda: not os.path.exists(made["claim"])
                      and not os.path.exists(made["dir"]), timeout=20.0)
