"""comms' listener for a Claude Code session that goes without comms' start text
(`context.leaves_start_text_out`): its start answers nothing and loses nothing, and its
prompts leave out the joins and leaves alone. `test_claude_launch.py` replaces a killed
adapter at such a start for real."""

from __future__ import annotations

import os

import moxi_turns
import pytest
from conftest import wait_until
from turns_endpoint import FakeEndpoint

from moxi_comms import claimfile, listener, paths
from moxi_comms.adapters import respawn, session, shim_roster, word
from moxi_comms.adapters.claude_adapter import ClaudeAdapter
from moxi_comms.membership import DEFAULT_PROC, TREE

SID = "5e55a1d0-0000-4000-8000-0000000000e1"
#: What a launch stamps, by whether it names comms.
OFF = '["memory", "comms"]'
OTHER = '["memory"]'
JOINED = ("(comms roster update: peer [chosen] is now reachable — `moxi comms agents` is "
          "always current.)")


def launched(stamp: str | None = OFF) -> dict:
    """The environment of a session `moxi comms claude` launched as `planner`."""
    s = session.Session(SID, name="planner", global_=True)
    s.write()
    env = {**os.environ, **s.env()}
    env.pop(moxi_turns.START_TEXT_OFF_ENV, None)
    return env if stamp is None else {**env, moxi_turns.START_TEXT_OFF_ENV: stamp}


def event(name: str, env: dict) -> moxi_turns.SessionEvent:
    return moxi_turns.SessionEvent(event=name, harness="claude", session_id=SID, env=env)


def ask(name: str, env: dict) -> str | None:
    return listener.answer(event(name, env))


def note(env: dict, name: str = respawn.NOTE, line: str = "comms: a note") -> None:
    respawn.write_note(listener.session_dir_of(env), line, name=name)


def gone(monkeypatch, said=None) -> list:
    """The session's adapter is gone: its claim file is there, under this process, and
    nothing answers its socket. A new one's word is `said`; answers the keys one was
    started for."""
    calls: list = []

    def start(env, key, record, *, wait_s):
        calls.append(key)
        return said

    claimfile.write(SID, {
        "kind": respawn.CLAUDE_KIND, "socket": str(paths.claim_socket(SID)),
        "claim": {"qualified": "planner", "name": "planner"}, "state": "bound",
        "roots": [{"pid": os.getpid(), "start": DEFAULT_PROC.start_time(os.getpid()),
                   "reach": TREE}]})
    monkeypatch.setattr(respawn, "WRAPPER_REPLACES", False)
    monkeypatch.setattr(respawn, "respawn_adapter", start)
    return calls


# ------------------------------------------------------------------ the start

@pytest.mark.parametrize("name", [respawn.NOTE, respawn.REFUSED_NOTE])
def test_a_start_answers_nothing_and_leaves_a_waiting_note_for_the_next_prompt(rig, name):
    env = launched()
    note(env, name)
    assert ask("start", env) is None
    assert ask("prompt", env) == "comms: a note"
    assert ask("prompt", env) is None, "once"


def test_a_start_seeds_the_roster_memory_as_it_does_with_the_text_on(rig):
    rig.shim(name="peer", global_=True)
    kept = []
    for stamp in (None, OFF):
        env = launched(stamp)
        assert (ask("start", env) is None) == (stamp == OFF)
        memory = listener.memory_path(env)
        kept.append(memory.read_text())
        memory.unlink()
    assert kept[0] == kept[1] and "peer" in kept[0]


def test_an_offline_word_at_a_start_is_told_at_the_next_prompt(rig, monkeypatch):
    calls = gone(monkeypatch, (word.OFFLINE, ""))
    env = launched()
    assert ask("start", env) is None
    assert calls == [SID]
    monkeypatch.setattr(listener, "respawn_gone_adapter", lambda env, wait_s: None)
    assert ask("prompt", env) == listener.respawn_line("planner", (word.OFFLINE, ""))
    assert ask("prompt", env) is None, "once"


@pytest.mark.parametrize("said", [(word.BOUND, ""), (word.STARTING, ""), None])
def test_an_adapter_that_bound_or_still_binds_at_a_start_leaves_no_note(
        rig, monkeypatch, said):
    calls = gone(monkeypatch, said)
    env = launched()
    assert ask("start", env) is None
    assert calls == [SID]
    assert not (listener.session_dir_of(env) / respawn.NOTE).exists()


def test_an_adapter_that_cannot_start_at_a_start_is_tried_again_and_told_at_the_prompt(
        rig, monkeypatch):
    gone(monkeypatch)

    def refuse(env, key, record, *, wait_s):
        raise respawn.CannotRespawn("no interpreter")

    monkeypatch.setattr(respawn, "respawn_adapter", refuse)
    env = launched()
    assert ask("start", env) is None
    assert "a new one can't be started: no interpreter" in ask("prompt", env)


def test_where_the_wrapper_replaces_a_start_leaves_its_ask_and_no_note(rig, monkeypatch):
    """The wrapper's new adapter leaves its word as the note itself."""
    gone(monkeypatch)
    monkeypatch.setattr(respawn, "WRAPPER_REPLACES", True)
    env = launched()
    assert ask("start", env) is None
    session_dir = listener.session_dir_of(env)
    assert (session_dir / respawn.ASK).exists()
    assert not (session_dir / respawn.NOTE).exists()


# ------------------------------------------------------------------ the prompt

def test_a_prompt_leaves_out_joins_and_leaves_and_the_memory_still_advances(rig):
    env = launched()
    ask("start", env)
    peer = rig.shim(name="peer", global_=True)
    assert ask("prompt", env) is None
    assert ask("prompt", launched(None)) is None, "that prompt's memory holds the join"
    peer.stop()
    assert wait_until(lambda: rig.daemon.bindings.get("peer") is None)
    assert ask("prompt", env) is None


def test_a_prompt_still_tells_of_an_unanswered_message_and_the_adapters_line(
        rig, monkeypatch):
    env = launched()
    ask("start", env)
    owing = rig.shim(name="reviewer", global_=True)
    sent = rig.send("reviewer", "build it", posture="open",
                    sender=dict(name="planner", scope="global"))
    assert sent[0] == 0, sent[1]
    message_id = rig.record.history(rig.names_channel)[-1].id
    owing._client.notify("unanswered", {"identity": "reviewer", "message_id": message_id,
                                        "author": "planner"})
    assert wait_until(lambda: rig.daemon.unanswered)
    gone(monkeypatch, (word.BOUND, ""))
    replaced = listener.respawn_line("planner", (word.BOUND, ""))
    owed = shim_roster.UNANSWERED_LINE.format(owing="reviewer", message_id=message_id)
    assert ask("prompt", env) == f"{replaced}\n{owed}"


# ------------------------------------------------------------------ the text on

@pytest.mark.parametrize("stamp", [None, OTHER])
def test_with_comms_text_on_a_start_and_a_prompt_answer_what_they_always_did(rig, stamp):
    env = launched(stamp)
    note(env)
    snapshot, _online = shim_roster.snapshot(env=env)
    assert ask("start", env) == f"comms: a note\n\n{snapshot}"
    rig.shim(name="peer", global_=True)
    note(env)
    assert ask("prompt", env) == f"comms: a note\n{JOINED}"


@pytest.mark.parametrize("stamp", [None, OTHER])
def test_with_comms_text_on_an_offline_word_is_told_at_once_and_leaves_no_note(
        rig, monkeypatch, stamp):
    gone(monkeypatch, (word.OFFLINE, ""))
    env = launched(stamp)
    line = listener.respawn_line("planner", (word.OFFLINE, ""))
    assert ask("start", env).startswith(f"{line}\n\n")
    assert not (listener.session_dir_of(env) / respawn.NOTE).exists()


# ------------------------------------------------------------------ its mail

def test_a_session_that_is_told_nothing_at_its_start_still_gets_its_mail(rig):
    env = launched()
    endpoint = FakeEndpoint(session_id=SID)
    endpoint.open()
    shim = rig.shim(name="planner", global_=True, session_id=SID, start=False)
    adapter = ClaudeAdapter(shim, os.getpid(), look_interval=0.05, idle_poll=0.02,
                            idle_settle=0.05)
    try:
        adapter.start(tolerate_offline=False)
        assert wait_until(lambda: adapter.session is not None and endpoint.watchers)
        assert ask("start", env) is None
        code, out = rig.send("planner", "the build is in",
                             sender=dict(name="peer", scope="global"))
        assert code == 0, out
        endpoint.wait_for(lambda: endpoint.texts)
        assert "the build is in" in endpoint.texts[0]
        assert ask("prompt", env) is None
    finally:
        adapter.stop()
        endpoint.go_away("the test ended")
