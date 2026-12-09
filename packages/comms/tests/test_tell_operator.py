"""`api.tell_operator`: one teller copy to the connector identity, then a ring of the chat
only when that copy is new; a short `too-soon` rung once more on a fake clock, `off` and
`failed` returned and not repeated, and nothing sent without a connector identity.

The teller runs for real against a fake `send_as` and a fake clock; the ring is a
scripted stand-in for `ring.ring_chat`, so no `claude` runs."""

from __future__ import annotations

import pytest

from moxi_comms import api, config, ring, sending, teller
from moxi_comms.api import operator
from moxi_comms.sending import Recipient, Refusal, SendResult

from conftest import FakeClock

MODULE = "launcher"
NAME = "console"
KEY = ("stuck", "req_1", "sess-1")
LINE = "a session is stuck"


class Comms:
    """A fake `send_as`: every call answers `outcome` and is kept."""

    def __init__(self, outcome="sent"):
        self.outcome = outcome
        self.calls = []

    def __call__(self, module, name, to, text, *, expires, interrupt):
        self.calls.append((module, name, tuple(to), text))
        if self.outcome == "sent":
            return SendResult("sent", message_id=f"m{len(self.calls)}",
                              recipients=tuple(Recipient(n, "live") for n in to))
        return SendResult(self.outcome, refusal=Refusal(self.outcome, "said no"))


class Rings:
    """A stand-in for `ring.ring_chat`: each call takes the next scripted `Ringing`."""

    def __init__(self, *answers):
        self.script = list(answers) or [ring.Ringing("rung")]
        self.calls = []

    def __call__(self, *, by, what, identity=None):
        self.calls.append((by, what, identity))
        return self.script.pop(0) if len(self.script) > 1 else self.script[0]


@pytest.fixture
def clock(monkeypatch):
    now = FakeClock()
    monkeypatch.setattr(teller, "_clock", now)
    monkeypatch.setattr(teller, "_sleep", now.advance)
    monkeypatch.setattr(operator, "_sleep", now.advance)
    return now


@pytest.fixture
def comms(monkeypatch):
    fake = Comms()
    monkeypatch.setattr(teller, "_send_as", fake)
    return fake


def rings(monkeypatch, *answers):
    fake = Rings(*answers)
    monkeypatch.setattr(ring, "ring_chat", fake)
    return fake


def test_a_new_key_copies_to_the_connector_identity_and_rings(clock, comms, monkeypatch):
    rung = rings(monkeypatch)
    got = api.tell_operator(MODULE, NAME, KEY, "the session is stuck on a request", LINE)
    assert (got.copy_state, got.ring_state, got.rings, got.why) == ("sent", "rung", 1, "")
    assert got.identity == "claude-app" and got.told.reached == ("claude-app",)
    assert comms.calls == [(MODULE, NAME, ("claude-app",), "the session is stuck on a "
                                                           "request")]
    assert rung.calls == [(MODULE, LINE, "claude-app")]
    assert [told.key for told in api.told_records(MODULE)] == [KEY]


def test_no_heads_up_goes_with_the_copy(clock, comms, monkeypatch):
    rings(monkeypatch)
    api.tell_operator(MODULE, NAME, KEY, "text", LINE)
    assert [told.key for told in api.told_records(MODULE)] == [KEY]
    assert len(comms.calls) == 1


def test_an_already_told_key_copies_nothing_new_and_does_not_ring(clock, comms,
                                                                    monkeypatch):
    rung = rings(monkeypatch)
    api.tell_operator(MODULE, NAME, KEY, "text", LINE)
    again = api.tell_operator(MODULE, NAME, KEY, "text", LINE)
    assert (again.copy_state, again.ring_state, again.rings) == (
        "already-told", "not-rung", 0)
    assert again.told.already_told and again.ringing is None
    assert len(comms.calls) == 1 and len(rung.calls) == 1


def test_ring_false_copies_and_does_not_ring(clock, comms, monkeypatch):
    rung = rings(monkeypatch)
    got = api.tell_operator(MODULE, NAME, KEY, "text", LINE, ring=False)
    assert (got.copy_state, got.ring_state) == ("sent", "not-rung")
    assert len(comms.calls) == 1 and rung.calls == []


@pytest.mark.parametrize("wait_s", [1.0, 30.0, 65.0])
def test_a_short_too_soon_is_waited_out_and_rung_once_more(clock, comms, monkeypatch,
                                                           wait_s):
    rung = rings(monkeypatch, ring.Ringing("too-soon", wait_s=wait_s), ring.Ringing("rung"))
    start = clock()
    got = api.tell_operator(MODULE, NAME, KEY, "text", LINE)
    assert (got.ring_state, got.rings, got.why) == ("rung", 2, "")
    assert len(rung.calls) == 2
    assert clock() - start == pytest.approx(wait_s)


def test_a_second_too_soon_is_returned_not_rung_a_third_time(clock, comms, monkeypatch):
    rung = rings(monkeypatch, ring.Ringing("too-soon", wait_s=10.0))
    got = api.tell_operator(MODULE, NAME, KEY, "text", LINE)
    assert (got.ring_state, got.rings) == ("too-soon", 2)
    assert len(rung.calls) == 2 and "too soon" in got.why


def test_a_long_too_soon_is_returned_with_no_wait(clock, comms, monkeypatch):
    rung = rings(monkeypatch, ring.Ringing("too-soon", wait_s=65.5))
    start = clock()
    got = api.tell_operator(MODULE, NAME, KEY, "text", LINE)
    assert (got.copy_state, got.ring_state, got.rings) == ("sent", "too-soon", 1)
    assert len(rung.calls) == 1 and clock() == start


@pytest.mark.parametrize("state,why", [("off", "no chat address is recorded"),
                                       ("failed", "no claude command")])
def test_off_and_failed_are_returned_and_not_repeated(clock, comms, monkeypatch, state,
                                                      why):
    rung = rings(monkeypatch, ring.Ringing(state, why=why))
    got = api.tell_operator(MODULE, NAME, KEY, "text", LINE)
    assert (got.copy_state, got.ring_state, got.rings, got.why) == ("sent", state, 1, why)
    assert got.ringing == ring.Ringing(state, why=why)
    again = api.tell_operator(MODULE, NAME, KEY, "text", LINE)
    assert again.ring_state == "not-rung" and len(rung.calls) == 1


def test_a_copy_comms_blocked_is_still_new_and_rings(clock, comms, monkeypatch):
    comms.outcome = sending.OUTCOME_BLOCKED
    rung = rings(monkeypatch)
    got = api.tell_operator(MODULE, NAME, KEY, "text", LINE)
    assert got.copy_state != "already-told" and got.ring_state == "rung"
    assert len(rung.calls) == 1


def test_no_connector_identity_sends_nothing_and_says_so(clock, comms, monkeypatch):
    def unreadable(env=None):
        raise config.ConfigError("config.toml", "connector.identity", "is ''", "name one")

    monkeypatch.setattr(config, "load", unreadable)
    rung = rings(monkeypatch)
    got = api.tell_operator(MODULE, NAME, KEY, "text", LINE)
    assert (got.copy_state, got.ring_state, got.rings) == ("none", "off", 0)
    assert got.told is None and got.identity is None
    assert got.ringing.state == "off" and "no connector identity" in got.why
    assert comms.calls == [] and rung.calls == []
    assert api.told_records(MODULE) == ()


@pytest.mark.parametrize("line", ["x" * 121, "two\nlines"])
def test_a_ring_line_ring_chat_would_refuse_is_refused_before_any_copy(clock, comms,
                                                                       monkeypatch, line):
    rung = rings(monkeypatch)
    with pytest.raises(ValueError):
        api.tell_operator(MODULE, NAME, KEY, "text", line)
    assert comms.calls == [] and rung.calls == []


def test_the_signature_is_pinned():
    import inspect

    params = inspect.signature(api.tell_operator).parameters
    assert list(params) == ["module", "name", "key", "text", "ring_line", "ring"]
    assert params["ring"].kind is inspect.Parameter.KEYWORD_ONLY
    assert params["ring"].default is True
    assert api.OPERATOR_RING_WAIT_MAX_S == 65.0
    assert list(api.OperatorTell.__dataclass_fields__) == [
        "copy_state", "ring_state", "told", "ringing", "rings", "identity", "why"]
