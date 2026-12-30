"""The person mark on the operator's lane: the terminal's `send` and `reply` run the person
test where they send, the daemon keeps the mark for that lane alone, and `attributed`
gives it. Every other caller of the API sends no mark."""

from __future__ import annotations

import moxi.terminal
import pytest
from claim_kit import World
from conftest import clock_reads_warm
from moxi_comms import api, wire
from moxi_comms.client import DaemonClient, DaemonError
from moxi_comms.paths import daemon_socket


@pytest.fixture
def backend():
    """The operator's credentialled lane is the local backend's (`test_operator_lane`)."""
    return "local"


@pytest.fixture
def test_holds(monkeypatch):
    """The core's person test, answering what `held[0]` says; each call is counted."""
    held = [True]
    calls = []

    def person(*_a, **_k):
        calls.append(1)
        return held[0]

    monkeypatch.setattr(moxi.terminal, "person", person)
    return held, calls


#: `moxi comms send` to `main`, a name the record holds but no session has bound yet.
SEND = ["send", "--posture", "none", "--new-name", "main"]


def operator_env(rig) -> dict:
    return {"MOXI_COMMS_OPERATOR": rig.prov.operator_user_id}


def sent_id(out: str) -> str:
    return out.split("sent ", 1)[1].split()[0]


def mark_of(message_id) -> object:
    return api.attributed(message_id)["person"]


# --- the terminal's doors -----------------------------------------------------------------

@pytest.mark.parametrize("holds", [True, False])
def test_the_terminals_send_marks_only_when_the_test_holds(rig, test_holds, holds):
    test_holds[0][0] = holds
    code, out = rig.cli([*SEND, "approve amber fox"], env=operator_env(rig))
    assert code == 0, out
    mid = sent_id(out)
    assert mark_of(mid) is holds
    assert rig.record.person_of(mid) is holds
    assert test_holds[1] == [1]


@pytest.mark.parametrize("holds", [True, False])
def test_the_terminals_reply_marks_only_when_the_test_holds(rig, test_holds, holds):
    asked = rig.post_as("main@proj-a", ["operator"], "may I turn it on?")
    test_holds[0][0] = holds
    code, out = rig.cli(["reply", str(asked.id), "approve amber fox"], env=operator_env(rig))
    assert code == 0, out
    assert mark_of(sent_id(out)) is holds


def test_a_check_runs_no_test_and_posts_nothing(rig, test_holds):
    before = rig.record.history(rig.names_channel)
    code, out = rig.cli([*SEND, "--check", "hello"], env=operator_env(rig))
    assert code == 0, out
    assert test_holds[1] == []
    assert rig.record.history(rig.names_channel) == before


def test_a_test_that_raises_sends_with_no_mark(rig, monkeypatch):
    def broken(*_a, **_k):
        raise OSError("no terminal")

    monkeypatch.setattr(moxi.terminal, "person", broken)
    code, out = rig.cli([*SEND, "hello"], env=operator_env(rig))
    assert code == 0, out
    assert mark_of(sent_id(out)) is False


def test_an_agents_send_runs_no_test_and_carries_no_mark(rig, test_holds, monkeypatch):
    clock_reads_warm(monkeypatch, "codex")
    world = World()
    try:
        s = world.real("planner")
        code, out = rig.cli(["send", "--posture", "none", "--new-name", "main", "hello"],
                            env={"MOXI_COMMS_CLAIM_SOCKET": s.socket})
        assert code == 0, out
        assert mark_of(sent_id(out)) is False
        assert test_holds[1] == []
    finally:
        world.stop()


def test_an_agents_session_is_refused_the_lane_whatever_the_test_says(rig, test_holds,
                                                                      monkeypatch):
    clock_reads_warm(monkeypatch, "codex")
    world = World()
    try:
        world.real("planner")        # this process is inside planner's session
        before = rig.record.history(rig.names_channel)
        code, out = rig.cli([*SEND, "approve amber fox"], env=operator_env(rig))
        assert code == 3 and "operator's lane is its own terminal" in out
        assert rig.record.history(rig.names_channel) == before
    finally:
        world.stop()


# --- the API ------------------------------------------------------------------------------

def test_an_api_caller_that_says_nothing_sends_no_mark(rig, test_holds):
    result = api.send(api.Sender.operator(rig.prov.operator_user_id), ["main"], "hello",
                      posture="none", new_name=True)
    assert result.outcome == "sent", result
    assert mark_of(result.message_id) is False
    assert test_holds[1] == []


def test_the_daemon_says_it_keeps_the_mark(rig):
    assert api.keeps_person_mark() is True


def test_an_older_daemon_keeps_no_mark(rig, monkeypatch):
    class Older:
        capabilities = frozenset(wire.CAPABILITIES - {"person-mark"})

        def close(self):
            pass

    monkeypatch.setattr(api, "_daemon", lambda deadline: Older())
    assert api.keeps_person_mark() is False


def test_an_older_daemons_answer_reads_as_no_mark(rig, monkeypatch):
    msg = rig.post_as_operator(["main"], "approve amber fox")
    real = DaemonClient.call

    def older(self, method, params=None, **kw):
        answer = real(self, method, params, **kw)
        if method == "attributed_message":
            answer = {k: v for k, v in answer.items() if k != "person"}
        return answer

    monkeypatch.setattr(DaemonClient, "call", older)
    assert mark_of(msg.id) is None


# --- the daemon ---------------------------------------------------------------------------

def _client():
    return DaemonClient(daemon_socket()).connect()


def test_the_daemon_keeps_a_mark_on_the_operators_lane(rig):
    client = _client()
    try:
        answer = client.send(as_="operator", token=rig.operator_token,
                             content="[to:main]\nhello", user=rig.prov.operator_user_id,
                             person=True)
    finally:
        client.close()
    assert mark_of(answer["message_id"]) is True


def test_a_mark_beside_an_agents_name_is_refused(rig):
    before = rig.record.history(rig.names_channel)
    client = _client()
    try:
        with pytest.raises(DaemonError) as caught:
            client.call("send", {"as": "planner@proj-a", "token": "a-session-token",
                                 "content": "[to:main]\nhello", "person": True})
    finally:
        client.close()
    assert caught.value.code == wire.INVALID_PARAMS
    assert "operator's lane" in str(caught.value)
    assert rig.record.history(rig.names_channel) == before


@pytest.mark.parametrize("value", ["yes", 1, [True]])
def test_a_mark_that_is_not_true_or_false_is_refused(rig, value):
    client = _client()
    try:
        with pytest.raises(DaemonError) as caught:
            client.call("send", {"as": "operator", "token": rig.operator_token,
                                 "user": rig.prov.operator_user_id,
                                 "content": "[to:main]\nhello", "person": value})
    finally:
        client.close()
    assert caught.value.code == wire.INVALID_PARAMS


def test_an_agents_message_reads_as_unmarked(rig):
    msg = rig.post_as("planner@proj-a", ["main"], "hello")
    assert mark_of(msg.id) is False


def test_the_mock_record_keeps_the_mark_as_the_local_one_does():
    from moxi_comms.mock_record import MockRecord

    record = MockRecord()
    marked = record.post_as_user("900001", "names", "[to:main]\nyes", person=True)
    plain = record.post_as_user("900001", "names", "[to:main]\nyes")
    assert record.person_of(marked.id) is True
    assert record.person_of(plain.id) is False
