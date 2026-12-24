"""The `acp` target: turns' ACP host checked before the row is written, started
detached, always waited on for ready, its first turn sent once ready."""

from __future__ import annotations

import subprocess
import sys
from types import SimpleNamespace

import pytest

from moxi import exit as exits
from moxi_launcher import catalog, first, presets, store, targets, waiter

SID = "5f0c3a1e-7f43-4c8e-9e0a-1d2b3c4d5e6f"


class _Profile:
    name = "claude"


class _Turns:
    """turns' API as the launcher reaches it for the ACP host: its profile lookup and its
    command, read as the host reads it."""

    def __init__(self, profile, command=("claude-agent-acp",), refusal=None):
        self.profile, self.command, self.refusal = profile, command, refusal
        self.asked = []

    def acp_profile(self, harness):
        return self.profile

    def acp_command(self, profile, env):
        self.asked.append((profile, dict(env)))
        if self.refusal:
            raise ValueError(self.refusal)
        return self.command


def test_the_command_is_turns_own_read_of_the_profile(monkeypatch):
    import sys
    turns = _Turns(_Profile(), command=(sys.executable, "--x"))
    monkeypatch.setattr(presets, "_turns_acp", lambda: turns)
    assert presets.acp_command("claude", {"A": "1"}) == (sys.executable, "--x")
    assert turns.asked == [(turns.profile, {"A": "1"})]


def test_a_profile_command_that_is_not_installed_is_refused_before_the_row(monkeypatch, tmp_path):
    missing = str(tmp_path / "moxi-acp-command-that-does-not-exist")
    turns = _Turns(_Profile(), command=(missing,))
    monkeypatch.setattr(presets, "_turns_acp", lambda: turns)
    with pytest.raises(presets.NotYet) as caught:
        presets.acp_command("claude", {"PATH": str(tmp_path)})
    assert caught.value.row == "target" and missing in caught.value.problem


def test_a_profile_command_found_on_the_launch_path_is_taken(monkeypatch, tmp_path):
    import sys
    turns = _Turns(_Profile(), command=(sys.executable,))
    monkeypatch.setattr(presets, "_turns_acp", lambda: turns)
    assert presets.acp_command("claude", {"PATH": str(tmp_path)}) == (sys.executable,)


@pytest.mark.parametrize("turns", [
    None,
    _Turns(None),
    _Turns(_Profile(), refusal="the turns settings ask ACP v2 of claude"),
    _Turns(_Profile(), refusal="the claude ACP command is empty"),
])
def test_a_launch_the_host_would_refuse_is_refused_before_its_row(monkeypatch, turns):
    monkeypatch.setattr(presets, "_turns_acp", lambda: turns)
    with pytest.raises(presets.NotYet) as caught:
        presets.acp_command("claude", {})
    assert caught.value.row == "target"
    if turns is not None and turns.refusal:
        assert turns.refusal in caught.value.problem


def test_turns_finds_any_acp_launch_by_its_host():
    assert catalog.turns_by("grok", "acp") == "host"
    assert catalog.turns_by("claude", "acp") == "host"
    assert catalog.turns_by("claude", "slot") == catalog.traits("claude").turns


@pytest.fixture
def conn():
    conn = store.connect()
    yield conn
    conn.close()


def _launch(conn, *, brief=None):
    store.insert(conn, request_id="r-1", by="ada", harness="claude", target="acp",
                 cwd="/work", values={"mode": "acp"}, argv=["moxi-turns-acp-host"], env={},
                 posture="go", brief=brief)
    composition = SimpleNamespace(first="go" if brief else None, harness="claude",
                                  target="acp", argv=("moxi-turns-acp-host",), values={})
    return targets.Launch(conn=conn, request_id="r-1", composition=composition,
                          argv=("moxi-turns-acp-host",), command="moxi-turns-acp-host",
                          env={}, cwd="/work")


@pytest.fixture
def started(monkeypatch, conn):
    """The host 'started' under its waiter as pid 4242; every SIGTERM recorded."""
    ended = []

    def under_waiter(launch, _argv, _output):
        store.set_state(launch.conn, launch.request_id, "started", pid=4242)
        return 4242

    monkeypatch.setattr(targets, "_under_waiter", under_waiter)
    monkeypatch.setattr(targets, "_end_process", ended.append)
    monkeypatch.setattr(targets, "_settings", lambda: None)
    monkeypatch.setattr(first, "turns_api", lambda **_kw: object())
    return ended


def test_a_launch_with_no_first_turn_still_waits_for_ready_and_learns_the_id(
        monkeypatch, conn, started):
    def ready(c, row, *, turns, pid, timeout):
        store.learn_session(c, row.request_id, SID, first.learned_by(row))
        return SimpleNamespace(session_id=SID)

    monkeypatch.setattr(first, "wait_ready", ready)
    got = targets.get("acp").start(_launch(conn))
    assert (got.state, got.pid) == ("started", 4242) and started == []
    assert store.get(conn, "r-1").session_id == SID
    assert store.session_ids(conn, "r-1") == [(SID, "acp")]


def test_a_host_never_ready_is_ended_and_the_row_failed(monkeypatch, conn, started):
    monkeypatch.setattr(first, "wait_ready", lambda *_a, **_kw: "not ready within 1 s")
    got = targets.get("acp").start(_launch(conn))
    assert (got.state, got.reason) == ("failed", first.NO_READY) and started == [4242]


def test_an_owed_first_turn_is_sent_once_ready(monkeypatch, conn, started):
    sent = []

    def send(c, rid, *, pid, turns, ready_wait_s, first_wait_s):
        sent.append((rid, pid))
        return first.Outcome(rid, "sent", "first-sent", session_id=SID)

    monkeypatch.setattr(first, "send", send)
    got = targets.get("acp").start(_launch(conn, brief="fix it"))
    assert sent == [("r-1", 4242)] and got.outcome.outcome == "sent" and started == []


def test_without_turns_the_host_is_ended(monkeypatch, conn, started):
    monkeypatch.setattr(first, "turns_api", lambda **_kw: None)
    got = targets.get("acp").start(_launch(conn))
    assert (got.state, got.reason) == ("failed", first.NO_TURNS) and started == [4242]


# -- a launch with a comms name ------------------------------------------------------------

WRAPPER = ("moxi", "comms", "acp", "--harness", "antigravity", "--name", "agy-probe",
           "--cwd", "/work")


def _ended_pid() -> int:
    """The pid of a process that has ended."""
    child = subprocess.Popen([sys.executable, "-c", "pass"])
    child.wait()
    return child.pid


def _named_launch(conn, *, rid="r-1"):
    store.insert(conn, request_id=rid, by="ada", harness="antigravity", target="acp",
                 cwd="/work", values={"mode": "acp", "identity": "agy-probe"},
                 argv=list(WRAPPER), env={}, posture="go", brief="go",
                 identity="agy-probe", scope=None)
    composition = SimpleNamespace(first="go", harness="antigravity", target="acp",
                                  argv=WRAPPER, values={"identity": "agy-probe"})
    return targets.Launch(conn=conn, request_id=rid, composition=composition,
                          argv=WRAPPER, command="moxi", env={}, cwd="/work")


def _name_state(name):
    return SimpleNamespace(qualified="agy-probe", state=name, holder=None, module=None,
                           reason=None, registered=False)


@pytest.mark.parametrize("status, reason, code", [
    (75, targets.COMMS_NO_ANSWER, exits.TEMPFAIL),
    (3, targets.IDENTITY_TAKEN, exits.REFUSED)])
def test_a_wrapper_that_ends_before_the_bind_ends_the_row_and_sends_no_first_turn(
        monkeypatch, conn, status, reason, code):
    pid = _ended_pid()

    def under_waiter(launch, _argv, _output):
        store.set_state(launch.conn, launch.request_id, "started", pid=pid)
        store.add_event(launch.conn, waiter.ENDED, waiter.ended_detail(status),
                        request_id=launch.request_id)
        return pid

    sent = []
    monkeypatch.setattr(targets, "_under_waiter", under_waiter)
    monkeypatch.setattr(targets, "_end_process", lambda _pid: None)
    monkeypatch.setattr(targets, "_settings", lambda: None)
    # comms lists no harness: on this target a 75 is "not bound" for every one.
    monkeypatch.setattr(targets, "_comms", lambda: SimpleNamespace(
        identity_state=lambda name, scope=None: _name_state("free"),
        ENDS_ON_BIND_TIMEOUT=frozenset(), BIND_WAIT=15.0))
    monkeypatch.setattr(first, "turns_api", lambda **_kw: object())
    monkeypatch.setattr(first, "send", lambda *a, **kw: sent.append(a))
    monkeypatch.setattr(first, "wait_ready", lambda *a, **kw: sent.append(a))
    got = targets.get("acp").start(_named_launch(conn))
    assert (got.state, got.reason, got.exit_code, got.pid) == ("failed", reason, code, pid)
    assert f"(exit {status})" in got.line and "in its run log" in got.line
    assert sent == [] and store.get(conn, "r-1").reason == reason


def test_a_bound_name_goes_on_to_the_first_turn(monkeypatch, conn):
    def under_waiter(launch, _argv, _output):
        store.set_state(launch.conn, launch.request_id, "started", pid=4242)
        return 4242

    sent = []
    monkeypatch.setattr(targets, "_under_waiter", under_waiter)
    monkeypatch.setattr(targets, "_settings", lambda: None)
    monkeypatch.setattr(targets, "settle_bind", lambda *a, **kw: None)
    monkeypatch.setattr(first, "turns_api", lambda **_kw: object())

    def send(conn_, rid, **_kw):
        sent.append(rid)
        return SimpleNamespace(outcome="sent", exit_code=exits.OK, reason=None,
                               line=lambda: "first turn sent")

    monkeypatch.setattr(first, "send", send)
    got = targets.get("acp").start(_named_launch(conn))
    assert sent == ["r-1"] and got.exit_code == exits.OK


class _HostTurns:
    """turns as the bind wait reads it: `find` names a session only for the hosts in
    `hosts`, by whichever lookup `first.host_where` gives on this system."""

    def __init__(self, *hosts):
        self.hosts, self.looked = set(hosts), []

    def find(self, **where):
        (pid,) = where.values()
        self.looked.append(pid)
        return SimpleNamespace(session_id=f"ses-{pid}") if pid in self.hosts else None


def test_two_launches_of_one_name_give_exactly_one_a_first_turn(monkeypatch, conn):
    """Two launches of one free name at the same moment: one wrapper binds and becomes
    its host; the other's bind is refused and it ends with 3. comms says `held` to both
    while the second still runs, and no holder has an id yet, so only turns' finding the
    launch's own host makes the hold its own: the first gets its first turn, the second
    ends `IDENTITY_TAKEN` and gets none."""
    bound_pid, refused_pid = 4101, 4102
    pids = {"r-a": bound_pid, "r-b": refused_pid}
    # The refused wrapper still runs at the first look, then ends.
    looks = {bound_pid: 0, refused_pid: 0}

    def alive(ident):
        looks[ident.pid] += 1
        return ident.pid == bound_pid or looks[ident.pid] < 3

    def under_waiter(launch, _argv, _output):
        pid = pids[launch.request_id]
        store.set_state(launch.conn, launch.request_id, "started", pid=pid,
                        pid_started=1.0)
        if pid == refused_pid:
            store.add_event(launch.conn, waiter.ENDED, waiter.ended_detail(3),
                            request_id=launch.request_id)
        return pid

    turns = _HostTurns(bound_pid)
    sent = []

    def send(conn_, rid, **_kw):
        sent.append(rid)
        return SimpleNamespace(outcome="sent", exit_code=exits.OK, reason=None,
                               line=lambda: "first turn sent")

    monkeypatch.setattr(targets.proc, "alive", alive)
    monkeypatch.setattr(targets, "_under_waiter", under_waiter)
    monkeypatch.setattr(targets, "_end_process", lambda _pid: None)
    monkeypatch.setattr(targets, "_settings", lambda: None)
    monkeypatch.setattr(targets, "_comms", lambda: SimpleNamespace(
        identity_state=lambda name, scope=None: SimpleNamespace(
            qualified="agy-probe", state="held",
            holder=SimpleNamespace(adapter="antigravity", session_id=None),
            module=None, reason=None, registered=False),
        ENDS_ON_BIND_TIMEOUT=frozenset(), BIND_WAIT=15.0))
    monkeypatch.setattr(targets, "BIND_POLL_S", 0.0)
    monkeypatch.setattr(first, "turns_api", lambda **_kw: turns)
    monkeypatch.setattr(first, "send", send)
    got = {rid: targets.get("acp").start(_named_launch(conn, rid=rid)) for rid in pids}
    assert sent == ["r-a"]
    assert (got["r-a"].state, got["r-a"].exit_code) == ("started", exits.OK)
    assert (got["r-b"].state, got["r-b"].reason, got["r-b"].exit_code) == (
        "failed", targets.IDENTITY_TAKEN, exits.REFUSED)
    assert refused_pid in turns.looked, "the refused launch looked for its own host"


def test_an_acp_launch_turns_cannot_reach_counts_a_hold_as_before(monkeypatch, conn):
    """With no turns to look for the host in, the bind wait takes comms' hold as the
    launch's, as on any other target; the launch then ends for want of turns."""
    def under_waiter(launch, _argv, _output):
        store.set_state(launch.conn, launch.request_id, "started", pid=4242,
                        pid_started=1.0)
        return 4242

    ended = []
    monkeypatch.setattr(targets, "_under_waiter", under_waiter)
    monkeypatch.setattr(targets, "_end_process", ended.append)
    monkeypatch.setattr(targets, "_settings", lambda: None)
    monkeypatch.setattr(targets.proc, "alive", lambda ident: True)
    monkeypatch.setattr(targets, "_comms", lambda: SimpleNamespace(
        identity_state=lambda name, scope=None: SimpleNamespace(
            qualified="agy-probe", state="held", holder=None, module=None, reason=None,
            registered=False),
        ENDS_ON_BIND_TIMEOUT=frozenset(), BIND_WAIT=15.0))
    monkeypatch.setattr(first, "turns_api", lambda **_kw: None)
    got = targets.get("acp").start(_named_launch(conn))
    assert (got.state, got.reason) == ("failed", first.NO_TURNS) and ended == [4242]


def test_the_acp_wrapper_is_known_by_its_own_words():
    named = SimpleNamespace(harness="antigravity", target="acp", argv=WRAPPER,
                            values={"identity": "agy-probe"})
    assert targets._wrapped(named)
    plain_host = SimpleNamespace(harness="antigravity", target="acp",
                                 argv=("moxi-turns-acp-host", "--harness", "antigravity"),
                                 values={})
    assert not targets._wrapped(plain_host)
