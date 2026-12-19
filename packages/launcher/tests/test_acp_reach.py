"""What reaches a launch on the `acp` target whatever its harness's traits say: resume,
the wrap-up's session lookup, steer and turn end, the exit's host and the directed-waits
read. turns' ACP host serves every such session and is found by its process."""

from __future__ import annotations

import os
from types import SimpleNamespace

import pytest

from moxi import proc
from moxi_launcher import catalog, exits, presets, resume, store, target, waits, wrapup

SID = "acp-session-0001"
#: A harness turns reaches by no endpoint of its own: plain, turns `none`, no resume.
PLAIN = next(name for name in catalog.HARNESSES if catalog.traits(name).turns == "none")


@pytest.fixture
def conn():
    conn = store.connect()
    yield conn
    conn.close()


def acp_row(conn, harness=PLAIN, request_id="a1", **overrides):
    args = {"request_id": request_id, "by": "someone", "harness": harness,
            "target": "acp", "cwd": "/work", "values": {"mode": "acp"},
            "argv": ["moxi-turns-acp-host", "--harness", harness],
            "env": {"MOXI_LAUNCHER_REQUEST": request_id}, "posture": "go",
            "session_id": SID}
    args.update(overrides)
    return store.insert(conn, **args).row


class _Profile:
    def __init__(self, resume=None, load=None):
        self.sessions = SimpleNamespace(resume=resume, load=load)


def test_the_plain_harness_is_reached_by_no_trait_of_its_own():
    assert catalog.traits(PLAIN).turns == "none"
    assert not catalog.traits(PLAIN).resume


@pytest.mark.parametrize("profile", [_Profile(), _Profile(resume=True, load=False),
                                     _Profile(resume=False, load=True)])
def test_an_acp_launch_resumes_by_its_profile_whatever_the_traits(monkeypatch, conn,
                                                                    profile):
    monkeypatch.setattr(presets, "acp_profile", lambda _harness: profile)
    assert resume.static_refusal(acp_row(conn), SID) is None


@pytest.mark.parametrize("profile", [None, _Profile(resume=False, load=False)])
def test_an_acp_launch_without_a_resuming_profile_is_refused(monkeypatch, conn, profile):
    monkeypatch.setattr(presets, "acp_profile", lambda _harness: profile)
    refused = resume.static_refusal(acp_row(conn), SID)
    assert refused is not None
    assert refused.code == catalog.not_reached(PLAIN, "resume").code


def test_the_same_harness_on_another_target_is_still_refused_by_its_traits(conn):
    row = acp_row(conn, target="terminal", values={"mode": "interactive"})
    assert resume.static_refusal(row, SID) is not None


def hosted(conn):
    """An acp row whose host is this test process."""
    acp_row(conn)
    store.set_facts(conn, "a1", pid=os.getpid())
    return store.get(conn, "a1")


class _Turns:
    def __init__(self):
        self.asked = []

    def find(self, **where):
        self.asked.append(where)
        return SimpleNamespace(facts=lambda: SimpleNamespace(
            turn_number=1, turn_open=False, agents=0), close=lambda: None)


def test_the_wrapup_finds_an_acp_session_by_its_host_process(conn):
    row = hosted(conn)
    turns = _Turns()
    assert wrapup.session_of(row, turns) is not None
    assert "session_id" not in turns.asked[0]


def test_the_turn_end_reads_an_acp_session_of_a_plain_harness(conn):
    row = hosted(conn)
    assert wrapup.first_turn_ended(row, turns=_Turns()) is True


def test_a_steer_is_not_refused_unreachable_for_an_acp_launch(conn):
    row = hosted(conn)
    outcome = wrapup._steer(row, "the window closes", turns=SimpleNamespace(
        find=lambda **_where: None))
    assert not (outcome[0] == "unreachable" and "reaches no" in (outcome[1] or ""))


def test_the_exit_names_an_acp_launch_host_by_its_claim(conn):
    me = proc.identity(os.getpid())
    acp_row(conn)
    endpoint = f"{me.pid}@{me.started:.6f}"
    store.claim(conn, "a1", harness=PLAIN, session_id=SID, endpoint=endpoint, parent=None)
    # The claim holds the start time to six decimals; Windows gives seven.
    claimed = proc.ProcId(me.pid, float(f"{me.started:.6f}"))
    assert exits.codex_host(store.get(conn, "a1")) == claimed


def test_a_session_turns_found_works_by_its_open_turn_whatever_the_traits():
    facts = SimpleNamespace(turn_open=True)
    assert waits.works(facts, PLAIN) is False
    assert waits.works(facts, PLAIN, reached=True) is True


def test_an_acp_claude_launch_is_never_replaced_by_parent(conn):
    row = acp_row(conn, harness="claude")
    store.set_facts(conn, "a1", pid=os.getppid())
    row = store.get(conn, "a1")
    assert target.replaces(row, proc.identity(os.getpid())) is False
