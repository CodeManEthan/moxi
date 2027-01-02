"""The terminal host with Grok: the launch, the two calls and what they rest on, the
client and which session, the environment, the refusals, the leader left behind, the
turns, the endpoint, and nothing of the person's written.

Grok is played by `fake_grok_leader` in its three roles; a test chooses its case and
drives the person's side through its `Control`. The host runs in the test's process
(`host.launch`) where a test reads its record, and as a process of its own where it
tests signals, a kill or the exit code. Nothing here depends on the system: the systems
Grok was tried on are set to this one.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

import fake_grok_leader
from fake_grok_leader import Control
from moxi import proc
from moxi_turns import client as turns_client
from moxi_turns import protocol
from moxi_turns.adapters import ADAPTER_CLASSES, adapter_capabilities
from moxi_turns.results import ERROR_CAPABILITY, PUT_IN_CODES, PutIn, Shown
from moxi_turns.terminal import grok, host, rows

#: How long a test waits for the fake or the host to reach a state, in seconds.
WAIT_S = 30.0
#: How long a host process may take to end, in seconds.
END_S = 60.0

#: The host as a process of its own, with this system among those Grok was tried on.
HOST_CODE = ("import sys; from moxi_turns.terminal import grok, host; "
             "grok.SEEN_ON = (sys.platform,); sys.exit(host.main())")


def until(check, *, timeout_s: float = WAIT_S, what: str = "the state"):
    """Poll `check` until it gives a true value, which is returned."""
    deadline = time.monotonic() + timeout_s
    while True:
        found = check()
        if found:
            return found
        if time.monotonic() >= deadline:
            raise AssertionError(f"timed out waiting for {what}")
        time.sleep(0.02)


class Fake:
    """The fake Grok of one test: its folders, its control and its home."""

    def __init__(self, root: Path):
        self.root = root
        self.bin_dir = root / "bin"
        self.state = root / "state"
        self.home = root / "grokhome"
        self.cwd = root / "work"
        self.control = Control(str(self.state))

    def argv_log(self) -> list[list[str]]:
        return [r["argv"] for r in self.control.records("argv.jsonl")]

    def started(self) -> list[list[str]]:
        """Every start but `grok --version`."""
        return [argv for argv in self.argv_log() if "--version" not in argv]

    def leader_pids(self) -> list[int]:
        return [r["pid"] for r in self.control.records("leaders.jsonl")]


@pytest.fixture
def fake(tmp_path, monkeypatch, turns_env):
    """The fake `grok` first on PATH, its state in the test's folder, a Grok home of its
    own with a config file, and this system among those Grok was tried on."""
    made = Fake(tmp_path)
    made.bin_dir.mkdir()
    made.cwd.mkdir()
    made.home.mkdir()
    (made.home / "config.toml").write_text("[ui]\ntheme = \"dark\"\n", encoding="utf-8")
    fake_grok_leader.install(str(made.bin_dir), str(made.state))
    monkeypatch.setenv("PATH", f"{made.bin_dir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv(fake_grok_leader.STATE_ENV, str(made.state))
    monkeypatch.setenv("GROK_HOME", str(made.home))
    monkeypatch.delenv("GROK_SANDBOX", raising=False)
    monkeypatch.setattr(grok, "SEEN_ON", (sys.platform,))
    yield made
    _end_leaders(made)


def _end_leaders(made: Fake) -> None:
    """End every leader the fake started that still runs, so none outlives its test."""
    for pid in made.leader_pids():
        found = proc.identity(pid)
        if found is not None and grok.is_leader(proc.cmdline(pid)):
            proc.end_tree(found)


def leader_gone(pid: int) -> bool:
    found = proc.identity(pid)
    return found is None or not proc.alive(found) or not grok.is_leader(proc.cmdline(pid))


@pytest.fixture
def start(fake):
    """`start(*words, instructions=None)`: a running launch of the fake Grok, ended with
    the test."""
    launches = []

    def make(*words: str, instructions: str | None = None) -> host.Launch:
        running = host.launch("grok", ["grok", *words], cwd=str(fake.cwd),
                              instructions=instructions)
        launches.append(running)
        return running

    yield make
    for running in launches:
        running.end("the test ended")


def shown_session(running: host.Launch) -> str:
    """Wait until the host's client has loaded the session the terminal shows."""
    way = running.host.way

    def ready():
        with way._lock:
            return way.current if way.current in way._open_sessions else None
    return until(ready, what="the shown session loaded")


def followed(running: host.Launch, sid: str) -> None:
    """Ask the list until the host's client follows `sid` and has loaded it: Grok tells
    nothing when `/clear` opens a session."""
    way = running.host.way

    def ready():
        put(running)
        with way._lock:
            return way.current == sid and sid in way._open_sessions
    until(ready, what=f"session {sid} followed")


def put(running: host.Launch, text: str | None = None, ref: str | None = None,
        sender: str | None = None) -> PutIn:
    return running.host.put_in(text, ref, sender)


def wait_shown(running: host.Launch, ref: str, state: str = "shown") -> Shown:
    return until(lambda: (lambda s: s if s.state == state else None)(
        running.host.shown(ref)), what=f"{ref} to read {state}")


def idle(running: host.Launch) -> None:
    """Wait until a text could go in: the turn before it ended."""
    until(lambda: put(running).state == "can", what="the turn to end")


def drained(running: host.Launch) -> None:
    """Wait until the host's thread has read every frame of Grok's that came before."""
    way = running.host.way
    way._events.put(("note", 0, ("x.test/drained", {})))
    until(way._events.empty, what="the host's thread to read Grok's frames")


def answered(running: host.Launch, ref: str) -> None:
    """Wait until Grok's answer to the ref's prompt came, then until it was read."""
    until(lambda: (lambda s: s is not None and s.future is not None and s.future.done())(
        running.host.way.sent(ref)), what=f"Grok's answer for {ref}")
    drained(running)


def kill_client(running: host.Launch) -> None:
    """Kill the host's client and wait for the next one to load the shown session."""
    way = running.host.way
    before = way._generations
    way._client.process.kill()
    until(lambda: way._generations > before and way.alive, what="a new client")
    shown_session(running)


def prompt_writes(fake: Fake) -> int:
    """How many `session/prompt` requests any client wrote."""
    return sum(data.count(b'"session/prompt"')
               for data in fake.control.client_bytes().values())


# -- the two calls, end to end -------------------------------------------------------------

def test_a_text_put_in_is_taken_and_then_shown_once_it_comes_back(start, fake):
    running = start()
    sid = shown_session(running)
    assert put(running, "hello from comms", "r1", "comms") == PutIn("taken")
    assert wait_shown(running, "r1") == Shown("shown")
    assert fake.control.conversation(sid) == ["hello from comms"]
    assert fake.control.prompts()[0]["session"] == sid


@pytest.mark.parametrize("chunk, state", [
    ("split", "shown"),
    ("no-index", "shown"),
    ("none", "not-yet"),
    ("altered", "not-yet"),
    ("elsewhere", "not-yet"),
])
def test_only_the_very_text_back_in_its_own_session_is_shown(start, fake, chunk, state):
    running = start()
    shown_session(running)
    fake.control.case(chunk=chunk)
    text = "line one of a message\nand its second line"
    assert put(running, text, "r1") == PutIn("taken")
    answered(running, "r1")
    assert running.host.shown("r1") == Shown(state)


@pytest.mark.parametrize("how", ["hold", "drop", "error", "silent"])
def test_a_queue_line_an_error_or_no_answer_is_not_yet(start, fake, how):
    running = start()
    shown_session(running)
    fake.control.case(prompt=how)
    assert put(running, "wait in line", "r1") == PutIn("taken")
    if how in ("drop", "error"):
        answered(running, "r1")
    else:
        until(fake.control.prompts, what="the prompt at the leader")
        drained(running)
    assert running.host.shown("r1") == Shown("not-yet")
    if how == "hold":
        assert running.host.way.sent("r1").sign


def test_a_prompt_refused_before_it_ran_gives_grok_s_own_words(start, fake):
    running = start()
    shown_session(running)
    fake.control.case(prompt="refuse", refuse_words="unknown session id: not here")
    answer = put(running, "no room", "r1")
    assert answer == PutIn("refused", "tool-refused", "unknown session id: not here")
    assert running.host.shown("r1") == Shown("refused", "tool-refused",
                                             "unknown session id: not here")
    assert put(running, "no room", "r1").code == "ref-ended"


def test_a_late_refusal_comes_back_in_shown(start, fake):
    running = start()
    shown_session(running)
    fake.control.case(prompt="refuse-held", refuse_words="unknown session id: gone")
    assert put(running, "later no", "r1") == PutIn("taken")
    assert running.host.shown("r1") == Shown("not-yet")
    fake.control.ask(control="release")
    assert wait_shown(running, "r1", "refused") == Shown("refused", "tool-refused",
                                                         "unknown session id: gone")


def test_an_error_after_a_sign_that_the_text_was_taken_is_not_yet(start, fake):
    running = start()
    shown_session(running)
    fake.control.case(prompt="refuse-late")
    assert put(running, "taken, then an error", "r1") == PutIn("taken")
    answered(running, "r1")
    assert running.host.way.sent("r1").sign
    assert running.host.shown("r1") == Shown("not-yet")


# -- the client dies, and the same words again ---------------------------------------------

def test_each_client_lives_as_long_as_the_host_however_it_started(start, fake):
    """The fake's client ends when the thread that started it ends, as Grok's does: the
    first client and each one started after a client went stay up, and a text goes in
    through each."""
    running = start()
    sid = shown_session(running)
    assert put(running, "through the first client", "r1") == PutIn("taken")
    assert wait_shown(running, "r1") == Shown("shown")
    for n in (2, 3):
        kill_client(running)
        assert put(running, f"through client {n}", f"r{n}") == PutIn("taken")
        assert wait_shown(running, f"r{n}") == Shown("shown")
    drained(running)
    assert running.host.way._generations == 3
    assert len(fake.control.envs("client")) == 3
    assert fake.control.conversation(sid) == [
        "through the first client", "through client 2", "through client 3"]


@pytest.mark.parametrize("when", ["before", "during", "after"])
def test_a_client_that_dies_around_the_text_leaves_one_copy_at_most(start, fake, when):
    running = start()
    sid = shown_session(running)
    generation = running.host.way._generations
    fake.control.case(client_dies=when)
    assert put(running, "through a dying client", "r1") == PutIn("taken")
    until(lambda: running.host.way._generations > generation and running.host.way.alive,
          what="the next client")
    shown_session(running)
    if when == "before":
        drained(running)
        assert running.host.shown("r1") == Shown("not-yet")
    else:
        assert wait_shown(running, "r1") == Shown("shown")
    assert put(running, "through a dying client", "r1") == PutIn("taken")
    drained(running)
    assert prompt_writes(fake) == 1
    assert fake.control.conversation(sid).count("through a dying client") <= 1


@pytest.mark.parametrize("chunk", ["whole", "no-index"])
def test_an_old_copy_of_the_same_words_does_not_prove_a_new_ref(start, fake, chunk):
    running = start()
    sid = shown_session(running)
    fake.control.case(chunk=chunk)
    fake.control.type("same words")
    idle(running)
    fake.control.case(prompt="hold")
    assert put(running, "same words", "r1") == PutIn("taken")
    drained(running)
    assert running.host.shown("r1") == Shown("not-yet")
    kill_client(running)
    drained(running)
    # The replay holds the person's copy only: it is not the ref's.
    assert running.host.shown("r1") == Shown("not-yet")
    fake.control.ask(control="release")
    assert wait_shown(running, "r1") == Shown("shown")
    assert fake.control.conversation(sid) == ["same words", "same words"]


def hold(way, monkeypatch, at: str) -> tuple[threading.Event, threading.Event]:
    """Hold the host's thread at the person's next frame: `first`, the turn's first
    notice, or `chunk`, the copy of the words. Gives the events `reached` and `gate`: the
    thread waits at the frame until the gate is set."""
    reached, gate = threading.Event(), threading.Event()
    name = {"first": "_note", "chunk": "_chunk"}[at]
    real = getattr(way, name)

    def held(*args):
        if not gate.is_set():
            reached.set()
            assert gate.wait(WAIT_S)
        return real(*args)
    monkeypatch.setattr(way, name, held)
    return reached, gate


def persons_turn(fake: Fake, sid: str, reached: threading.Event,
                 words: str = "same words") -> None:
    """The person types `words`, and the turn is over in Grok while the host's thread is
    held."""
    fake.control.type(words)
    assert reached.wait(WAIT_S)

    def over():
        found = fake.control.state_of()["sessions"][sid]
        return found["conversation"] == [words] and found["activity"] == "idle"
    until(over, what="the person's turn over in Grok")


def listing(way, monkeypatch) -> None:
    """Give the way's list the test's wait, `WAIT_S`, in place of the deadline it is
    asked with: the list comes back on any machine, and the wait for the host's thread
    after it keeps the product's deadline."""
    real = way._list

    def listed(*, deadline):
        return real(deadline=max(deadline, time.monotonic() + WAIT_S))
    monkeypatch.setattr(way, "_list", listed)


def late_list(fake: Fake) -> threading.Timer:
    """The fake holds the next list and answers it past the product's wait for it,
    `host.LIST_WAIT_S`, as a slow machine may. The test joins the timer it gives."""
    fake.control.ask(control="hold_list")
    timer = threading.Timer(host.LIST_WAIT_S + 0.5, fake.control.ask,
                            kwargs={"control": "release_list"})
    timer.start()
    return timer


@pytest.mark.parametrize("listed", ["now", "late"])
@pytest.mark.parametrize("at", ["first", "chunk"])
@pytest.mark.parametrize("chunk", ["whole", "no-index", "split"])
def test_a_copy_the_host_has_not_read_yet_refuses_the_text(start, fake, monkeypatch,
                                                           chunk, at, listed):
    """The person's copy of the same words is in Grok and not yet read by the host's
    thread, which stays held: nothing is written, and the text is refused `no-answer`.
    Grok's list comes back first, answered at once or late."""
    running = start()
    sid = shown_session(running)
    way = running.host.way
    fake.control.case(chunk=chunk)
    reached, gate = hold(way, monkeypatch, at)
    persons_turn(fake, sid, reached)
    fake.control.case(prompt="hold")
    listing(way, monkeypatch)

    def put_now(*args) -> PutIn:
        timer = late_list(fake) if listed == "late" else None
        try:
            return put(running, *args)
        finally:
            if timer is not None:
                timer.join()
    try:
        first = put_now("same words", "r1")
        asked = put_now()
    finally:
        gate.set()
    drained(running)
    assert (first.state, first.code) == ("refused", "no-answer")
    assert "still reading what Grok sent" in first.reason
    assert (asked.state, asked.code, asked.sessions) == ("refused", "no-answer", "one")
    assert prompt_writes(fake) == 0
    assert put(running, "same words", "r2") == PutIn("taken")
    drained(running)
    assert running.host.shown("r2") == Shown("not-yet")
    fake.control.ask(control="release")
    assert wait_shown(running, "r2") == Shown("shown")
    assert fake.control.conversation(sid) == ["same words", "same words"]


@pytest.mark.parametrize("at", ["first", "chunk"])
@pytest.mark.parametrize("chunk", ["whole", "no-index", "split"])
def test_a_copy_read_before_the_write_does_not_prove_the_new_text(start, fake, monkeypatch,
                                                                 chunk, at):
    """The host's thread is let go by the write, or by the check's mark coming into its
    queue: the person's copy is counted before Moxi's text goes in, and only the text's
    own copy shows it."""
    monkeypatch.setattr(host, "LIST_WAIT_S", WAIT_S)
    monkeypatch.setattr(host, "PUT_IN_WAIT_S", WAIT_S)
    running = start()
    sid = shown_session(running)
    way = running.host.way
    fake.control.case(chunk=chunk)
    reached, gate = hold(way, monkeypatch, at)
    persons_turn(fake, sid, reached)
    fake.control.case(prompt="hold")
    write, events = way.write, way._events

    def writing(*args):
        sent = write(*args)
        gate.set()
        return sent

    class Queue:
        """The host's queue, which lets the thread go at the first item that is no
        frame of Grok's and no stop."""

        def put(self, item):
            events.put(item)
            if item[0] not in ("note", "answer", "loaded", "gone", "refresh", "stop"):
                gate.set()

        def __getattr__(self, name):
            return getattr(events, name)
    monkeypatch.setattr(way, "write", writing)
    monkeypatch.setattr(way, "_events", Queue())
    assert put(running, "same words", "r1") == PutIn("taken")
    drained(running)
    assert running.host.shown("r1") == Shown("not-yet")
    fake.control.ask(control="release")
    assert wait_shown(running, "r1") == Shown("shown")
    assert fake.control.conversation(sid) == ["same words", "same words"]


def test_a_second_ref_with_the_same_words_waits_for_its_own_copy(start, fake):
    running = start()
    shown_session(running)
    assert put(running, "again", "r1") == PutIn("taken")
    wait_shown(running, "r1")
    idle(running)
    fake.control.case(chunk="none")
    assert put(running, "again", "r2") == PutIn("taken")
    answered(running, "r2")
    kill_client(running)
    drained(running)
    # The replay now holds both copies: the second is the new ref's own.
    assert running.host.shown("r2") == Shown("shown")


# -- put_in without a text, never had it, shown at work ---------------------------------------

def test_put_in_without_a_text_puts_nothing_in_and_says_why(start, fake):
    fake.control.case(signin=True)
    running = start()
    until(lambda: put(running).code == "no-session", what="no session before the sign-in")
    fake.control.ask(control="sign_in")
    until(lambda: put(running).state == "can", what="can once signed in")
    fake.control.case(prompt="hold")
    fake.control.type("the person's own turn")
    until(lambda: put(running).code == "turn-runs", what="a turn that runs")
    fake.control.ask(control="release")
    until(lambda: put(running).state == "can", what="can once the turn ended")
    fake.control.case(list="silent")
    assert put(running).code == "no-answer"
    fake.control.case(list="ok")
    fake.control.ask(control="open_two")
    assert put(running).code == "which-session"
    assert fake.control.prompts() == []
    assert prompt_writes(fake) == 0


def test_a_shared_background_service_is_refused_as_not_certain(start, fake):
    running = start()
    shown_session(running)
    (fake.home / "config.toml").write_text("[features]\nshared_daemon = true\n",
                                           encoding="utf-8")
    answer = put(running, "where to?", "r1")
    assert (answer.state, answer.code) == ("refused", "which-session")
    assert "shared_daemon" in answer.reason
    assert prompt_writes(fake) == 0


def test_after_never_had_it_the_ref_is_refused_for_good(start, fake):
    running = start()
    shown_session(running)
    assert running.host.shown("late") == Shown("never-had-it")
    assert put(running, "a late copy", "late").code == "ref-ended"
    assert running.host.shown("late") == Shown("never-had-it")
    assert prompt_writes(fake) == 0


def test_shown_while_its_put_in_is_at_work_is_never_never_had_it(start, fake):
    running = start()
    shown_session(running)
    fake.control.case(list="silent")
    answers = []
    worker = threading.Thread(target=lambda: answers.append(put(running, "slow", "r1")))
    worker.start()
    until(lambda: "r1" in running.host._refs, what="the ref written down")
    asked = running.host.shown("r1")
    worker.join(WAIT_S)
    assert asked.state != "never-had-it"
    assert answers == [PutIn("refused", "no-answer", answers[0].reason)]
    assert asked == Shown("refused", "no-answer", answers[0].reason)


def test_a_text_behind_an_approval_open_for_hours_is_shown_at_last(start, fake, monkeypatch):
    running = start()
    sid = shown_session(running)
    fake.control.case(approval="person", person_first=True)
    assert put(running, "behind the approval", "r1") == PutIn("taken")
    until(lambda: "a turn the person typed" in fake.control.conversation(sid),
          what="the person's turn with its approval")

    # The host's clocks, 301 s on: past `deliver`'s 300 s, nothing gives up.
    clock = SimpleNamespace(monotonic=lambda: time.monotonic() + 301.0,
                            time=lambda: time.time() + 301.0, sleep=time.sleep)
    monkeypatch.setattr(host, "time", clock)
    monkeypatch.setattr(grok, "time", clock)
    assert running.host.shown("r1") == Shown("not-yet")
    assert put(running, "behind the approval", "r1") == PutIn("taken")
    fake.control.ask(control="approve")
    assert wait_shown(running, "r1") == Shown("shown")
    assert fake.control.records("replies.jsonl") == []


# -- no answer to any request of Grok's ----------------------------------------------------------

class _Failing:
    """The host's queue, failing for the notes of one method."""

    def __init__(self, inner, method):
        self.inner, self.method, self.failed = inner, method, []

    def put(self, item):
        if item[0] == "note" and item[2][0] == self.method:
            self.failed.append(item)
            raise RuntimeError("the handler's own code fails")
        self.inner.put(item)

    def get(self):
        return self.inner.get()

    def empty(self):
        return self.inner.empty()


def test_no_request_of_grok_s_gets_a_reply_of_any_kind(start, fake, monkeypatch):
    running = start()
    shown_session(running)
    way = running.host.way
    fake.control.ask(control="request", method="session/request_permission",
                     params={"options": [{"optionId": "yes", "kind": "allow_once"}]})
    fake.control.ask(control="request", method="x.test/unknown", params={})
    drained(running)
    failing = _Failing(way._events, "fs/read_text_file")
    monkeypatch.setattr(way, "_events", failing)
    fake.control.ask(control="request", method="fs/read_text_file", params={"path": "x"})
    until(lambda: failing.failed, what="the failing handler")
    monkeypatch.setattr(way, "_events", failing.inner)
    fake.control.ask(control="request", method="session/request_permission", params={})
    running.end("the test ends the host")
    frames = [json.loads(line) for data in fake.control.client_bytes().values()
              for line in data.splitlines() if line.strip()]
    assert frames and all("method" in frame for frame in frames)
    assert not any("result" in frame or "error" in frame for frame in frames)
    assert fake.control.records("replies.jsonl") == []


# -- which session ----------------------------------------------------------------------------

def test_another_windows_session_is_never_loaded_or_prompted(start, fake):
    fake.control.case(foreign=["another-window-session"])
    running = start()
    sid = shown_session(running)
    assert put(running, "first", "r1") == PutIn("taken")
    wait_shown(running, "r1")
    kill_client(running)
    idle(running)
    assert put(running, "second", "r2") == PutIn("taken")
    wait_shown(running, "r2")
    assert {load["session"] for load in fake.control.loads()} == {sid}
    assert {p["session"] for p in fake.control.prompts()} == {sid}
    assert all(load["params"]["mcpServers"] == [] for load in fake.control.loads())


def test_two_new_resident_sessions_at_once_are_refused(start, fake):
    running = start()
    shown_session(running)
    fake.control.ask(control="open_two")
    until(lambda: put(running).code == "which-session", what="the two sessions seen")
    answer = put(running, "which one?", "r1")
    assert (answer.state, answer.code) == ("refused", "which-session")
    assert prompt_writes(fake) == 0


def _endpoint_session_id() -> str | None:
    found = turns_client.find(harness_pid=os.getpid())
    if found is None:
        return None
    with found:
        return found.session_id


def test_after_clear_the_next_text_goes_to_the_new_session(start, fake):
    running = start()
    first = shown_session(running)
    [cleared] = fake.control.ask(control="clear")
    followed(running, cleared)
    assert put(running, "to the new one", "r1") == PutIn("taken")
    wait_shown(running, "r1")
    assert fake.control.prompts()[-1]["session"] == cleared != first
    until(lambda: _endpoint_session_id() == cleared, what="the endpoint's new session id")


def test_a_turn_of_the_person_in_another_resident_session_is_followed(start, fake):
    running = start()
    first = shown_session(running)
    [cleared] = fake.control.ask(control="clear")
    followed(running, cleared)
    fake.control.type("back in the first", session=first)
    until(lambda: shown_session(running) == first, what="the first session followed")
    until(lambda: put(running).state == "can", what="the person's turn to end")
    assert put(running, "here now", "r1") == PutIn("taken")
    wait_shown(running, "r1")
    assert fake.control.prompts()[-1]["session"] == first
    until(lambda: _endpoint_session_id() == first, what="the endpoint's session id")


@pytest.mark.parametrize("how, code", [("no-resident", "which-session"),
                                       ("broken", "no-answer"), ("silent", "no-answer")])
def test_a_list_the_host_cannot_read_writes_nothing(start, fake, how, code):
    running = start()
    shown_session(running)
    fake.control.case(list=how)
    answer = put(running, "not written", "r1")
    assert (answer.state, answer.code) == ("refused", code)
    assert prompt_writes(fake) == 0 and fake.control.prompts() == []


def test_a_leader_that_belongs_to_another_grok_window_is_refused(start, fake, turns_env):
    running = start()
    shown_session(running)
    socket = str(turns_env / "other.sock")
    window = subprocess.Popen(
        [str(fake.bin_dir / "grok"), "--leader", "--leader-socket", socket, "-s", "other",
         "--rules", "r"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL, cwd=str(fake.cwd))
    lock = Path(grok.lock_path(running.socket))
    own = lock.read_text(encoding="utf-8")
    try:
        other = until(lambda: grok.read_lock(grok.lock_path(socket)),
                      what="the other window's leader")
        lock.write_text(str(other), encoding="utf-8")
        answer = put(running, "to whom?", "r1")
        assert (answer.state, answer.code) == ("refused", "which-session")
        assert str(other) in answer.reason
    finally:
        lock.write_text(own, encoding="utf-8")
        window.kill()
        window.wait()
    assert put(running).state == "can"
    assert prompt_writes(fake) == 0


# -- how many sessions are open -----------------------------------------------------------------

def sessions(running: host.Launch) -> tuple[str, str | None, str | None]:
    """`put_in` with no text: its state, its code and how many sessions are open."""
    answer = put(running)
    return answer.state, answer.code, answer.sessions


def test_one_session_then_two_after_clear_and_the_same_two_after_going_back(start, fake):
    fake.control.case(foreign=["another-window-session"])
    running = start()
    first = shown_session(running)
    assert sessions(running) == ("can", None, "one")
    [cleared] = fake.control.ask(control="clear")
    followed(running, cleared)
    assert sessions(running) == ("can", None, "several")
    fake.control.type("back in the first", session=first)
    until(lambda: shown_session(running) == first, what="the first session followed")
    until(lambda: put(running).state == "can", what="the person's turn to end")
    assert sessions(running) == ("can", None, "several")


def test_the_count_comes_with_a_refusal_and_never_with_a_text(start, fake):
    running = start()
    shown_session(running)
    fake.control.case(prompt="hold")
    fake.control.type("the person's own turn")
    until(lambda: put(running).code == "turn-runs", what="a turn that runs")
    assert sessions(running) == ("refused", "turn-runs", "one")
    fake.control.ask(control="release")
    until(lambda: put(running).state == "can", what="can once the turn ended")
    taken = put(running, "a text", "r1")
    assert taken == PutIn("taken") and taken.sessions is None
    assert "sessions" not in taken.to_wire()


@pytest.mark.parametrize("how", ["no-resident", "broken", "silent"])
def test_a_list_that_does_not_read_counts_unknown(start, fake, how):
    running = start()
    shown_session(running)
    fake.control.case(list=how)
    state, _code, count = sessions(running)
    assert (state, count) == ("refused", "unknown")


def test_before_any_session_is_resident_the_count_is_unknown(start, fake):
    fake.control.case(signin=True)
    running = start()
    until(lambda: put(running).code == "no-session", what="no session before the sign-in")
    assert sessions(running)[2] == "unknown"


def test_a_shared_service_or_a_client_that_is_down_counts_unknown(start, fake):
    running = start()
    shown_session(running)
    (fake.home / "config.toml").write_text("[features]\nshared_daemon = true\n",
                                           encoding="utf-8")
    assert sessions(running) == ("refused", "which-session", "unknown")
    (fake.home / "config.toml").write_text("", encoding="utf-8")
    running.host.way.close()
    assert sessions(running) == ("refused", "no-answer", "unknown")


def test_a_foreign_leader_counts_unknown_also_when_the_session_is_refused(start, fake,
                                                                         turns_env):
    running = start()
    shown_session(running)
    fake.control.case(prompt="hold")
    fake.control.type("the person's own turn")
    until(lambda: put(running).code == "turn-runs", what="a turn that runs")
    socket = str(turns_env / "other.sock")
    window = subprocess.Popen(
        [str(fake.bin_dir / "grok"), "--leader", "--leader-socket", socket, "-s", "other",
         "--rules", "r"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL, cwd=str(fake.cwd))
    lock = Path(grok.lock_path(running.socket))
    own = lock.read_text(encoding="utf-8")
    try:
        other = until(lambda: grok.read_lock(grok.lock_path(socket)),
                      what="the other window's leader")
        lock.write_text(str(other), encoding="utf-8")
        assert sessions(running) == ("refused", "which-session", "unknown")
    finally:
        lock.write_text(own, encoding="utf-8")
        window.kill()
        window.wait()
    assert sessions(running) == ("refused", "turn-runs", "one")
    fake.control.ask(control="release")


# -- one environment ---------------------------------------------------------------------------

def test_the_client_and_a_leader_it_started_have_the_window_s_env(start, fake):
    fake.control.case(restart_leader_by="client")
    running = start()
    shown_session(running)
    [window_env] = fake.control.envs("window").values()
    clients = fake.control.envs("client")
    assert clients and all(env == window_env for env in clients.values())
    assert not any(name.startswith("MOXI_TURNS_GROK") for name in window_env)
    assert proc.LIFELINE_ENV not in window_env
    first = fake.leader_pids()
    fake.control.ask(control="crash")
    until(lambda: len(fake.leader_pids()) > len(first), what="a leader the client started")
    assert fake.control.records("starts.jsonl")[-1]["by"] == "client"
    new = fake.leader_pids()[-1]
    until(lambda: new in fake.control.envs("leader"), what="the new leader's environment")
    assert fake.control.envs("leader")[new] == window_env


# -- refused before anything starts ------------------------------------------------------------------

@pytest.mark.parametrize("flag", [*grok.HOST_FLAGS, *grok.FIGHTING_FLAGS])
@pytest.mark.parametrize("spelling", ["apart", "joined"])
def test_each_flag_the_host_sets_or_that_fights_it_is_refused_by_name(fake, flag, spelling):
    words = [flag, "value"] if spelling == "apart" else [f"{flag}=value"]
    with pytest.raises(host.Refused) as caught:
        host.launch("grok", ["grok", "--model", "m", *words], cwd=str(fake.cwd))
    assert caught.value.flags
    assert str(caught.value) in (grok.REFUSE_HOST_FLAG.format(flag=flag),
                                 grok.REFUSE_FIGHTING_FLAG.format(flag=flag))
    assert fake.argv_log() == []


@pytest.mark.parametrize("word", ["agent", "mcp", "login"])
def test_a_subcommand_as_the_first_word_is_refused(fake, word):
    with pytest.raises(host.Refused) as caught:
        host.launch("grok", ["grok", word, "list"], cwd=str(fake.cwd))
    assert str(caught.value) == grok.REFUSE_SUBCOMMAND.format(word=word)
    assert fake.argv_log() == []


# Grok 1.0.116's own list, by `grok --help`.
@pytest.mark.parametrize("word", [
    "agent", "clone", "completions", "dashboard", "doctor", "du", "export", "help", "inspect",
    "leader", "login", "logout", "mcp", "memory", "models", "plugin", "sessions", "setup",
    "trace", "update", "usage", "version", "worker", "worktree", "wrap"])
def test_each_subcommand_grok_has_is_refused(word):
    assert grok.flag_refusal(["grok", word]).message == \
        grok.REFUSE_SUBCOMMAND.format(word=word)


def test_fork_is_refused_as_fork_session_is():
    for flag in ("--fork", "--fork-session"):
        assert grok.flag_refusal(["grok", flag, "s1"]).message == \
            grok.REFUSE_FIGHTING_FLAG.format(flag=flag)


def test_a_stopped_client_is_told_in_plain_words(tmp_path):
    hosted = host.TerminalHost(grok, cwd=str(tmp_path), env={}, session_id="s1")
    waits = []
    hosted.on_restart = waits.append
    hosted.on_client_gone("the ACP agent closed stdout")
    assert waits == [host.RESTART_FIRST_S]
    assert hosted.client_down == \
        f"Grok's client for Moxi stopped; Moxi starts another in {host.RESTART_FIRST_S:g} s"


def test_a_short_flag_with_its_value_attached_is_refused_and_a_text_is_not():
    assert grok.flag_refusal(["grok", "-sabc"]).message == \
        grok.REFUSE_HOST_FLAG.format(flag="-s")
    assert grok.flag_refusal(["grok", "-r=x"]).message == \
        grok.REFUSE_FIGHTING_FLAG.format(flag="-r")
    assert grok.flag_refusal(["grok", "-p is a flag -s in a first prompt"]) is None
    assert grok.flag_refusal(["grok", "--model", "m", "--", "-s"]) is None


def test_the_words_are_passed_on_untouched_after_the_host_s_own(start, fake):
    running = start("--model", "grok-fake", "a first prompt -r with words",
                    instructions="Moxi's instructions")
    sid = shown_session(running)
    [window] = [argv for argv in fake.started() if "--rules" in argv]
    assert window[:5] == ["--leader", "--leader-socket", running.socket, "-s", sid]
    assert window[5] == "--rules" and window[6].startswith("Moxi's instructions")
    assert window[7:] == ["--model", "grok-fake", "a first prompt -r with words"]
    assert fake.control.state_of()["sessions"][sid]["rules"] == window[6]


@pytest.mark.parametrize("case, env, words, message", [
    ({"version": "1.0.91"}, {}, [], grok.REFUSE_OLD.format(version="1.0.91")),
    ({}, {"GROK_SANDBOX": "strict"}, [], grok.REFUSE_SANDBOX),
    ({}, {}, ["--sandbox", "strict"], grok.REFUSE_SANDBOX),
    ({}, {}, ["--sandbox=strict"], grok.REFUSE_SANDBOX),
    ({"version_exit": 2}, {}, [], None),
])
def test_the_refusals_come_before_any_start_but_the_version_s(fake, monkeypatch, case,
                                                              env, words, message):
    fake.control.case(**case)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    with pytest.raises(host.Refused) as caught:
        host.launch("grok", ["grok", *words], cwd=str(fake.cwd))
    assert not caught.value.flags
    if message is None:
        assert str(caught.value).startswith("Grok's version can't be read (")
        assert str(caught.value).endswith("1.0.92 or newer is needed. Update Grok. To use "
                                          "Grok without agents' messages, run `grok` by "
                                          "itself.")
    else:
        assert str(caught.value) == message
    assert fake.started() == []
    assert host.read_records() == []


def test_a_sandbox_profile_in_grok_s_config_is_refused(fake):
    (fake.home / "config.toml").write_text("[sandbox]\nprofile = \"strict\"\n",
                                           encoding="utf-8")
    with pytest.raises(host.Refused) as caught:
        host.launch("grok", ["grok"], cwd=str(fake.cwd))
    assert str(caught.value) == grok.REFUSE_SANDBOX
    assert fake.argv_log() == []


def test_a_system_grok_was_not_tried_on_is_refused(fake, monkeypatch):
    monkeypatch.setattr(grok, "SEEN_ON", ())
    with pytest.raises(host.Refused) as caught:
        host.launch("grok", ["grok"], cwd=str(fake.cwd))
    name = grok.SYSTEM_NAMES.get(sys.platform, sys.platform)
    assert str(caught.value) == (f"A named Grok session in its own terminal hasn't been "
                                 f"tried on {name}, so Moxi doesn't start one there. "
                                 "To use Grok without agents' messages, run `grok` by "
                                 "itself.")
    assert fake.argv_log() == []


def test_the_systems_grok_was_tried_on_are_linux_alone():
    # One constant, Linux alone, with no switch or variable round it.
    source = Path(grok.__file__).read_text(encoding="utf-8")
    assert 'SEEN_ON = ("linux",)\n' in source
    assert source.count("SEEN_ON") == 3


def test_the_exact_words_of_the_refusals():
    assert grok.REFUSE_OLD.format(version="1.0.91") == (
        "Grok 1.0.91 can't take agents' messages in its terminal: 1.0.92 or newer is "
        "needed. Update Grok. To use Grok without agents' messages, run `grok` by itself.")
    assert grok.REFUSE_NO_VERSION.format(why="no number") == (
        "Grok's version can't be read (no number), so Moxi can't tell whether its terminal "
        "takes agents' messages: 1.0.92 or newer is needed. Update Grok. To use Grok without "
        "agents' messages, run `grok` by itself.")
    assert grok.REFUSE_SANDBOX == (
        "Grok takes no messages in its terminal with a sandbox profile on. Leave "
        "sandbox_profile out. To use Grok without agents' messages, run `grok` by itself.")
    assert grok.REFUSE_SYSTEM.format(system="Windows") == (
        "A named Grok session in its own terminal hasn't been tried on Windows, so Moxi "
        "doesn't start one there. To use Grok without agents' messages, run `grok` by "
        "itself.")


def test_the_command_s_exit_codes_for_a_refusal(fake, capsys):
    cwd = str(fake.cwd)
    assert host.main(["--harness", "grok", "--cwd", cwd, "--", "grok", "--resume"]) == 2
    assert host.main(["--harness", "copilot", "--cwd", cwd, "--", "copilot"]) == 2
    fake.control.case(version="1.0.80")
    assert host.main(["--harness", "grok", "--cwd", cwd, "--", "grok"]) == 1
    err = capsys.readouterr().err
    assert "--resume doesn't go with" in err and "Grok 1.0.80 can't take" in err
    assert fake.started() == []


def test_a_start_text_too_long_is_refused_with_its_size(fake):
    instructions = "x" * (4 * 1024 * 1024)
    with pytest.raises(ValueError) as caught:
        host.launch("grok", ["grok"], cwd=str(fake.cwd), instructions=instructions)
    said = str(caught.value)
    assert "Moxi's start text for Grok is " in said and "more than this system takes" in said
    assert int(said.split("start text for Grok is ", 1)[1].split()[0]) >= len(instructions)
    assert fake.started() == []
    assert host.read_records() == []


# -- the leader left behind ---------------------------------------------------------------------

def run_host(fake: Fake, *words: str) -> subprocess.Popen:
    """The host as a process whose pid is the host's own.

    A virtual environment's `python.exe` on Windows is a launcher that keeps the real
    interpreter as its child, so there the base interpreter is started, told of the
    environment the way that launcher tells it.
    """
    python, env = sys.executable, None
    if os.name == "nt":
        python = getattr(sys, "_base_executable", None) or sys.executable
        env = {**os.environ, "__PYVENV_LAUNCHER__": sys.executable}
    with open(fake.root / "host.log", "ab") as log_fh:
        return subprocess.Popen(
            [python, "-c", HOST_CODE, "--harness", "grok", "--cwd", str(fake.cwd),
             "--", "grok", *words],
            stdin=subprocess.DEVNULL, stdout=log_fh, stderr=log_fh, env=env,
            start_new_session=os.name != "nt")


def host_ready(pid: int) -> turns_client.Session:
    def ready():
        found = turns_client.find(harness_pid=pid)
        if found is None:
            return None
        if found.put_in().state != "can":
            found.close()
            return None
        return found
    return until(ready, what="the host's session")


def stop(process: subprocess.Popen) -> None:
    if process.poll() is None:
        process.kill()
        process.wait()


def assert_cleaned(fake: Fake, socket: str) -> None:
    for pid in fake.leader_pids():
        assert leader_gone(pid), pid
    assert not os.path.exists(socket)
    assert not os.path.exists(grok.lock_path(socket))
    assert host.read_records() == []


@pytest.mark.parametrize("how", ["window", "hangup", "term", "two"])
def test_the_host_ends_its_leader_however_it_ends(fake, how):
    if how != "window" and os.name == "nt":
        pytest.skip("POSIX signals")
    process = run_host(fake)
    try:
        host_ready(process.pid).close()
        socket = fake.control.leader_socket()
        assert [r.pid for r in host.read_records()] == [process.pid]
        if how == "window":
            fake.control.ask(control="close_window", code=7)
        elif how == "hangup":
            process.send_signal(signal.SIGHUP)
        elif how == "term":
            process.send_signal(signal.SIGTERM)
        else:
            process.send_signal(signal.SIGTERM)
            process.send_signal(signal.SIGHUP)
        code = process.wait(END_S)
    finally:
        stop(process)
    if how == "window":
        assert code == 7
    assert_cleaned(fake, socket)


def test_a_leader_the_client_started_is_ended_too(fake):
    fake.control.case(restart_leader_by="client")
    process = run_host(fake)
    try:
        host_ready(process.pid).close()
        first = fake.leader_pids()
        fake.control.ask(control="crash")
        until(lambda: len(fake.leader_pids()) > len(first), what="the client's leader")
        host_ready(process.pid).close()
        socket = fake.control.leader_socket()
        fake.control.ask(control="close_window", code=0)
        assert process.wait(END_S) == 0
    finally:
        stop(process)
    assert fake.control.records("starts.jsonl")[-1]["by"] == "client"
    assert_cleaned(fake, socket)


@pytest.mark.skipif(os.name == "nt", reason="the fake's leader leaves its starter with fork, "
                    "which Windows lacks: there it ends with the killed host")
def test_a_killed_host_s_leader_is_listed_then_ended_by_the_next_start(fake, start):
    fake.control.case(leader_detach=True)
    process = run_host(fake)
    try:
        host_ready(process.pid).close()
    finally:
        process.kill()
        process.wait()
    socket = fake.control.leader_socket()
    [leader] = fake.leader_pids()
    until(lambda: [left.leader_pid for left in host.left_behind()] == [leader],
          what="the leader left behind")
    [row] = list(rows())
    assert f"pid {leader}" in row.detail and "next start of a terminal host" in row.fix
    # A sweep of the dead host's endpoint directory leaves the record and the leader.
    [record] = [r.path for r in host.read_records()]
    swept = 0
    for endpoint_dir in protocol.v2_endpoint_dirs(host.runtime_dir()):
        protocol.sweep(endpoint_dir, protocol.address(endpoint_dir.name))
        swept += 1
    assert swept and record.exists() and not leader_gone(leader)
    assert [left.leader_pid for left in host.left_behind()] == [leader]
    running = start()
    shown_session(running)
    assert leader_gone(leader)
    assert not record.exists() and not os.path.exists(socket)
    assert not os.path.exists(grok.lock_path(socket))
    assert list(rows()) == []


def test_another_host_s_leader_and_a_live_host_s_record_are_left(start, fake):
    first = start()
    shown_session(first)
    second = start()
    shown_session(second)
    second_leader = grok.read_lock(grok.lock_path(second.socket))
    first.end("the test ends the first")
    assert not leader_gone(second_leader)
    assert second.record.exists()
    third = start()
    shown_session(third)
    assert not leader_gone(second_leader) and second.record.exists()
    assert put(second).state == "can"


def test_a_process_that_took_the_pid_lives_on(start, fake):
    running = start()
    shown_session(running)
    leader = grok.read_lock(grok.lock_path(running.socket))
    gone = subprocess.Popen([sys.executable, "-c", "pass"])
    gone.wait()
    for name, pid, earlier in (("grok-leader-0000000000a1", os.getpid(), False),
                               ("grok-leader-0000000000a2", leader, True)):
        lock = Path(grok.lock_path(host.socket_for(name)))
        lock.parent.mkdir(parents=True, exist_ok=True)
        lock.write_text(str(pid), encoding="utf-8")
        if earlier:
            # The lock was written well before this leader started.
            os.utime(lock, (time.time() - 3600, time.time() - 3600))
        record = host.records_dir() / f"{name}.json"
        record.write_text(json.dumps({"pid": gone.pid, "started": time.time() - 7200,
                                      "harness": "grok", "name": name}), encoding="utf-8")
    assert host.left_behind() == []
    assert list(rows()) == []
    host.end_left_behind()
    assert not leader_gone(leader)
    assert put(running).state == "can"
    assert [r.name for r in host.read_records()] == [running.name]


# -- the turns -------------------------------------------------------------------------------------

def _kind(event) -> str:
    return type(event).__name__


def test_a_watcher_hears_the_person_s_turns_and_moxi_s(start, fake):
    running = start()
    first = shown_session(running)
    found = until(lambda: turns_client.find(harness_pid=os.getpid()), what="the endpoint")
    heard = []
    watch = found.watch()
    reader = threading.Thread(target=lambda: heard.extend(watch), daemon=True)
    reader.start()
    try:
        fake.control.type("the person's own turn")
        until(lambda: sum(_kind(e) == "TurnEnded" for e in heard) == 1, what="one turn")
        assert put(running, "Moxi's text", "r1") == PutIn("taken")
        wait_shown(running, "r1")
        until(lambda: sum(_kind(e) == "TurnEnded" for e in heard) == 2, what="two turns")
        [cleared] = fake.control.ask(control="clear")
        # Nobody asks the list: the turn's own notice is the first word of the session.
        fake.control.type("after the clear")
        until(lambda: sum(_kind(e) == "TurnEnded" for e in heard) == 3, what="three turns")
    finally:
        watch.close()
        found.close()
    turns = [(_kind(e), e.session_id) for e in heard
             if _kind(e) in ("TurnStarted", "TurnEnded")]
    assert turns == [("TurnStarted", first), ("TurnEnded", first),
                     ("TurnStarted", first), ("TurnEnded", first),
                     ("TurnStarted", cleared), ("TurnEnded", cleared)]
    ended = [e for e in heard if _kind(e) == "TurnEnded"]
    assert {e.outcome for e in ended} == {"answer"}
    assert [e.stop_reason for e in ended[:2]] == ["end_turn", "end_turn"]
    # The turn after `/clear` may be over before the client loads its session: then the
    # list that shows it idle ends it, with no reason of Grok's.
    assert ended[2].stop_reason in ("end_turn", None)
    assert any(_kind(e) == "Ready" and e.session_id == cleared and e.source == "clear"
               for e in heard)


def test_a_turn_typed_after_the_clear_before_the_client_loads_the_session_is_heard(
        start, fake):
    """A list asked before `/clear` and answered after it shows the new session idle, and
    the host follows it; the person types before the client's load of it is answered, so
    Grok tells this client none of the turn's notices. The lists end it."""
    running = start()
    shown_session(running)
    way = running.host.way
    heard: list = []
    found, watch = _watching(heard)
    try:
        fake.control.case(load_waits=True)
        [cleared] = fake.control.ask(control="clear")
        way._events.put(("refresh", 0, None))
        until(lambda: way.current == cleared, what="the cleared session followed")
        fake.control.type("after the clear")
        until(lambda: _turns(heard) == ["TurnStarted", "TurnEnded"], what="the turn")
        fake.control.ask(control="let_load_in")
        shown_session(running)
        idle(running)
    finally:
        watch.close()
        found.close()
    turns = [(_kind(e), e.session_id) for e in heard
             if _kind(e) in ("TurnStarted", "TurnEnded")]
    assert turns == [("TurnStarted", cleared), ("TurnEnded", cleared)]
    [ended] = [e for e in heard if _kind(e) == "TurnEnded"]
    assert (ended.outcome, ended.stop_reason) == ("answer", None)


def _watching(heard: list):
    found = until(lambda: turns_client.find(harness_pid=os.getpid()), what="the endpoint")
    watch = found.watch()
    threading.Thread(target=lambda: heard.extend(watch), daemon=True).start()
    return found, watch


def _turns(heard: list) -> list[str]:
    return [_kind(e) for e in heard if _kind(e) in ("TurnStarted", "TurnEnded")]


def test_a_turn_whose_end_the_dead_client_missed_ends_with_the_next_list(start, fake):
    """The client dies in the person's turn, and the turn ends before the next client
    loads the session: the next client's list shows the session idle, which ends it."""
    fake.control.case(approval="person")
    running = start()
    sid = shown_session(running)
    heard: list = []
    found, watch = _watching(heard)
    restarts: list = []
    try:
        fake.control.type("the person's turn")
        until(lambda: _turns(heard) == ["TurnStarted"], what="the person's turn")
        running.host.on_restart = restarts.append
        running.host.way._client.process.kill()
        until(lambda: restarts, what="the client gone")
        fake.control.ask(control="approve")
        until(lambda: fake.control.state_of()["sessions"][sid]["activity"] == "idle",
              what="the turn over in Grok")
        assert put(running).code == "no-answer"
        running.host.on_restart = running._restart_after
        running._restart_after(0)
        until(lambda: _turns(heard) == ["TurnStarted", "TurnEnded"], what="the turn's end")
        assert put(running).state == "can"
    finally:
        watch.close()
        found.close()
    [ended] = [e for e in heard if _kind(e) == "TurnEnded"]
    assert ended.session_id == sid and ended.outcome == "answer"


def test_a_turn_the_dead_leader_took_with_it_ends_once_the_client_joins_the_next(
        start, fake):
    """The leader dies in a turn, the client lives on and joins the leader the window
    started: nothing else says the turn is over, and the list asked then ends it."""
    fake.control.case(approval="person", restart_leader_by="window")
    running = start()
    sid = shown_session(running)
    generation = running.host.way._generations
    heard: list = []
    found, watch = _watching(heard)
    try:
        fake.control.type("the person's turn")
        until(lambda: _turns(heard) == ["TurnStarted"], what="the person's turn")
        first = fake.leader_pids()
        fake.control.ask(control="crash")
        until(lambda: len(fake.leader_pids()) > len(first), what="the window's new leader")
        until(lambda: _turns(heard) == ["TurnStarted", "TurnEnded"], what="the turn's end")
        # The client may join the new leader before the window has opened its session there.
        idle(running)
    finally:
        watch.close()
        found.close()
    assert running.host.way._generations == generation
    assert [e.session_id for e in heard if _kind(e) == "TurnEnded"] == [sid]


def test_a_new_leader_takes_no_text_until_the_window_has_its_session_there(start, fake):
    """The client joins the next leader ahead of the window: the turn the last one took
    with it is over, and a text goes in only once the window's session is there again."""
    fake.control.case(approval="person", restart_leader_by="window")
    running = start()
    sid = shown_session(running)
    heard: list = []
    found, watch = _watching(heard)
    try:
        fake.control.type("the person's turn")
        until(lambda: _turns(heard) == ["TurnStarted"], what="the person's turn")
        first = fake.leader_pids()
        fake.control.case(window_waits=True)
        fake.control.ask(control="crash")
        until(lambda: len(fake.leader_pids()) > len(first), what="the window's new leader")
        until(lambda: _turns(heard) == ["TurnStarted", "TurnEnded"], what="the turn's end")
        assert put(running).code == "no-session"
        fake.control.ask(control="let_window_in")
        idle(running)
        assert running.host.way.current == sid
        assert _turns(heard) == ["TurnStarted", "TurnEnded"]
    finally:
        watch.close()
        found.close()


def test_a_list_asked_before_a_turn_began_does_not_end_it(start, fake, monkeypatch):
    """A list asked while the session was idle, answered after the person's turn began,
    shows it idle: that turn runs on."""
    monkeypatch.setattr(host, "LIST_WAIT_S", WAIT_S)
    fake.control.case(approval="person")
    running = start()
    sid = shown_session(running)
    way = running.host.way
    heard: list = []
    found, watch = _watching(heard)
    answers: list = []
    try:
        fake.control.ask(control="hold_list")
        asking = threading.Thread(target=lambda: answers.append(put(running)), daemon=True)
        asking.start()
        until(lambda: any(r["event"] == "list-held" for r in fake.control.records(
            "events.jsonl")), what="the list held")
        fake.control.type("the person's turn")
        until(lambda: _turns(heard) == ["TurnStarted"], what="the person's turn")
        with way._lock:
            assert sid in way._open_turns
        fake.control.ask(control="release_list")
        asking.join(WAIT_S)
        drained(running)
        assert [(a.state, a.code) for a in answers] == [("refused", "turn-runs")]
        assert _turns(heard) == ["TurnStarted"]
        assert put(running).code == "turn-runs"
        fake.control.ask(control="approve")
        until(lambda: _turns(heard) == ["TurnStarted", "TurnEnded"], what="the turn's end")
    finally:
        watch.close()
        found.close()


def test_grok_s_stop_reasons_read_as_the_acp_host_reads_them():
    assert [grok.outcome(r) for r in ("end_turn", "cancelled", "refusal", "max_tokens")] \
        == ["answer", "aborted", "refusal", "error"]


# -- the endpoint ------------------------------------------------------------------------------------

def test_the_endpoint_is_found_by_the_host_s_pid_and_offers_put_in(start, fake):
    running = start()
    sid = shown_session(running)
    found = until(lambda: turns_client.find(pid=os.getpid()), what="the endpoint")
    with found:
        assert found.capabilities == frozenset({"put-in", "environ"})
        assert found.harness == "grok" and found.pid == os.getpid()
        assert found.transport == "terminal"
        assert found.put_in("over the socket", ref="w1", sender="comms") == PutIn("taken")
        until(lambda: found.shown("w1") == Shown("shown"), what="shown over the socket")
        with pytest.raises(turns_client.TurnsError) as caught:
            found.deliver("not here")
        assert (caught.value.code, caught.value.data) == (ERROR_CAPABILITY,
                                                          {"capability": "deliver"})
        with pytest.raises(turns_client.TurnsError) as caught:
            found.steer("not here")
        assert caught.value.code == ERROR_CAPABILITY
        assert found.env(["GROK_HOME"]) == {"GROK_HOME": str(fake.home)}
    assert running.host.live().agents == 0 and running.host.agents().entries == ()
    assert fake.control.conversation(sid) == ["over the socket"]


def test_no_existing_harness_offers_put_in():
    for name in ADAPTER_CLASSES:
        assert "put-in" not in adapter_capabilities(name), name
    assert host.TerminalHost.can == frozenset({"environ", "put-in"})
    assert set(PUT_IN_CODES) == {"turn-runs", "no-session", "which-session",
                                 "tool-refused", "no-answer", "ref-ended"}


def test_the_socket_lies_in_turns_runtime_dir_where_the_core_has_none(monkeypatch, turns_env):
    from moxi import paths

    def none(*_args, **_kwargs):
        raise NotImplementedError

    monkeypatch.setattr(paths, "socket_path", none)
    assert host.socket_for("grok-leader-ab") == str(host.runtime_dir() / "grok-leader-ab.sock")
    assert host.records_dir().parent == host.runtime_dir()


# -- nothing of the person's ---------------------------------------------------------------------------

def _snapshot(home_dir: Path) -> dict[str, bytes]:
    return {str(path.relative_to(home_dir)): path.read_bytes()
            for path in sorted(home_dir.rglob("*")) if path.is_file()}


def test_nothing_of_the_person_s_is_written_and_no_leader_kill_runs(start, fake):
    before = _snapshot(fake.home)
    running = start()
    shown_session(running)
    assert put(running, "a whole session", "r1") == PutIn("taken")
    wait_shown(running, "r1")
    fake.control.type("and the person's own")
    until(lambda: put(running).state == "can", what="the person's turn to end")
    running.end("the test ends it")
    assert _snapshot(fake.home) == before
    assert fake.argv_log() and not any("kill" in argv for argv in fake.argv_log())
