"""The `acp` target: turns' ACP host checked before the row is written, started
detached, always waited on for ready, its first turn sent once ready."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from moxi_launcher import catalog, first, presets, store, targets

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
                                  target="acp")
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
