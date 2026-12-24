"""A granted send's kind, from each hosted adapter's queue to its turns session.

A child's granted send is a `finding` (more may follow) or the final `report`. The digest
goes from the adapter's queue through the base's flush to the session's `deliver`, which
here stands in for turns' endpoint: a hand-in with an invocation and no kind is the
report, and the report ends the call.
"""

from __future__ import annotations

import inspect
import os
from types import SimpleNamespace

import pytest
from fake_turns import FakeSession, fake_find

from moxi_comms import codex_threads
from moxi_comms.adapters import harness
from moxi_comms.adapters.acp import AcpAdapter, AcpAgent
from moxi_comms.adapters.codex import CodexAdapter
from moxi_comms.adapters.codex_roster import CodexAgent
from moxi_comms.adapters.opencode_hosted import OpenCodeHostedAdapter
from moxi_comms.adapters.pi_adapter import PiAdapter, PiAgent

RECIPIENT = "builder@acme"
SENDER = "builder-subconscious@acme"
INVOCATION = "inv-1"


class CallSession(FakeSession):
    """A turns session that keeps one call open until its report: a hand-in that names
    the invocation with no kind is the report, as turns' endpoint reads it."""

    def __init__(self, harness_name: str):
        super().__init__(f"{harness_name}-ses-1")
        self.harness = harness_name
        self.kinds: list[str] = []
        self.ended: list[str] = []
        self.steers = 0

    def deliver(self, text, *, report=None, report_kind=None, **kwargs):
        if report is not None:
            kind = report_kind or "report"
            self.kinds.append(kind)
            if kind == "report":
                self.ended.append(report)
        return super().deliver(text, **kwargs)

    def steer(self, text, *, report=None, report_kind=None, **kwargs):
        self.steers += 1
        return super().steer(text, **kwargs)


def codex(tmp_path, session):
    agent = CodexAgent(qualified=RECIPIENT, name="builder", scope="acme",
                       cwd=str(tmp_path), thread_file=codex_threads.path(RECIPIENT),
                       directors=[])
    return CodexAdapter(agent, find=fake_find(session), harness_pid=4242,
                        autoreconnect=False)


def opencode(tmp_path, session):
    from moxi_comms.adapters import opencode_roster
    from moxi_comms.adapters.opencode_roster import OpenCodeAgent

    agent = OpenCodeAgent(
        qualified=RECIPIENT, name="builder", scope="acme", cwd=str(tmp_path),
        session_file=opencode_roster.session_path(RECIPIENT),
        models=["opencode/minimax-m3.1-flash-free"], directors=[])
    return OpenCodeHostedAdapter(agent, find=fake_find(session), autoreconnect=False)


def acp(tmp_path, session):
    agent = AcpAgent(qualified=RECIPIENT, name="builder", scope="acme",
                     cwd=str(tmp_path), harness="muse", directors=[])
    return AcpAdapter(agent, find=fake_find(session), harness_pid=os.getpid(),
                      autoreconnect=False)


def pi(tmp_path, session):
    agent = PiAgent(qualified=RECIPIENT, name="builder", scope="acme", cwd=str(tmp_path),
                    session_id="sess-1", env={})
    return PiAdapter(agent, harness_pid=123, find=fake_find(session),
                     autoreconnect=False)


#: Each hosted adapter that takes a digest from its queue. The terminal session's adapter
#: runs no queue and no `deliver`: it puts one message at a time in through `put_in`.
ADAPTERS = {"acp": acp, "codex": codex, "opencode": opencode, "pi": pi}


def payload(mid: int, kind: str | None) -> dict:
    row = {"message_id": str(mid), "channel_id": "c1", "room": "#names",
           "author": {"name": SENDER, "tier": "send-only", "attribution": "verified"},
           "recipients": [RECIPIENT], "posture": "none", "backlog": False,
           "text": f"body {mid}", "reply_to": None, "audience": None,
           "audience_source": None, "timestamp": "2026-09-30T12:00:00Z",
           "interrupt": True, "report": INVOCATION}
    if kind is not None:
        row["report_kind"] = kind
    return row


def ready(adapter, session) -> None:
    """The adapter bound and its session found, with no daemon: each digest opens as
    it is asked."""
    adapter.session = session
    adapter.identity = RECIPIENT
    adapter.offline = False
    adapter.open_digest = lambda ids: {"digest": max(int(i) for i in ids),
                                       "ids": [str(i) for i in ids]}


def end_turn(adapter, session) -> None:
    """The session's open turn ends, and the adapter reads its events."""
    session.end_turn()
    while not session._events.empty():
        adapter._on_event(session._events.get_nowait())


@pytest.mark.parametrize("name", sorted(ADAPTERS))
def test_streamed_findings_reach_the_session_as_findings_and_the_report_ends_the_call(
        name, tmp_path):
    session = CallSession(name)
    adapter = ADAPTERS[name](tmp_path, session)
    try:
        ready(adapter, session)
        for mid, kind in ((1, "finding"), (2, "finding"), (3, None)):
            adapter._on_push("deliver", {"payload": payload(mid, kind)})
            assert adapter.flush() is not None, (name, mid)
            assert adapter.queue == []
            end_turn(adapter, session)
        assert session.kinds == ["finding", "finding", "report"]
        assert session.ended == [INVOCATION]
        assert session.steers == 0
    finally:
        adapter.stop()


@pytest.mark.parametrize("name", sorted(ADAPTERS))
def test_queued_findings_go_as_one_finding_before_the_report(name, tmp_path):
    session = CallSession(name)
    adapter = ADAPTERS[name](tmp_path, session)
    try:
        ready(adapter, session)
        for mid, kind in ((1, "finding"), (2, "finding"), (3, None)):
            adapter._on_push("deliver", {"payload": payload(mid, kind)})
        assert adapter.flush() is not None
        end_turn(adapter, session)
        assert session.kinds == ["finding"] and session.ended == []
        assert adapter.flush() is not None
        end_turn(adapter, session)
        assert session.kinds == ["finding", "report"]
        assert session.ended == [INVOCATION]
    finally:
        adapter.stop()


class Port(harness.HarnessAdapter):
    """A port with no daemon, whose `deliver` takes what `takes` names."""

    KIND = "test"

    def __init__(self):
        super().__init__(SimpleNamespace(directors=()), autoreconnect=False)
        self.got: list = []
        self.identity = RECIPIENT
        self.offline = False

    def open_digest(self, ids):
        return {"digest": 1, "ids": [str(i) for i in ids]}


class ReportOnlyPort(Port):
    """A port whose `deliver` takes `report` and no `report_kind`."""

    def deliver(self, text, high, identity, count, *, report=None):
        self.got.append(report)
        return "receipt"


class KindPort(Port):
    def deliver(self, text, high, identity, count, *, report=None, report_kind=None):
        self.got.append((report, report_kind))
        return "receipt"


class PlainPort(Port):
    def deliver(self, text, high, identity, count):
        self.got.append(count)
        return "receipt"


def test_a_port_that_takes_no_report_kind_still_gets_the_granted_send():
    port = ReportOnlyPort()
    port._on_push("deliver", {"payload": payload(1, "finding")})
    assert port.flush() is not None
    assert port.got == [INVOCATION]


def test_the_base_flush_passes_the_kind_beside_the_invocation():
    port = KindPort()
    port._on_push("deliver", {"payload": payload(1, "finding")})
    port.flush()
    port._on_push("deliver", {"payload": payload(2, None)})
    port.flush()
    assert port.got == [(INVOCATION, "finding"), (INVOCATION, "report")]


def test_ordinary_mail_goes_with_neither_keyword():
    kind_port, plain_port = KindPort(), PlainPort()
    for port in (kind_port, plain_port):
        row = payload(1, None)
        del row["report"]
        row["interrupt"] = False
        port._on_push("deliver", {"payload": row})
        assert port.flush() is not None
    assert kind_port.got == [(None, None)]
    assert plain_port.got == [1]


def test_the_base_deliver_names_both_keywords():
    params = inspect.signature(harness.HarnessAdapter.deliver).parameters
    assert params["report"].default is None and params["report_kind"].default is None
    assert "report_kind" in (harness.HarnessAdapter.deliver.__doc__ or "")

