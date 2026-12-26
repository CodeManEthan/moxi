"""Which interrupt mail an agent's own adapter lets into the running turn, by the launch's
`steered_by` and `lead`.

Each adapter runs on the rig's daemon and reaches a stand-in endpoint of its harness
(`turns_endpoint.FakeEndpoint`) through turns' real library. The rule's whole table is
`test_may_steer.py`'s; here a message that may goes into the turn, and one that may not
waits for the turn's end, arrives once and carries no `[interrupt]`.
"""

from __future__ import annotations

import os
import sys
import time
from types import SimpleNamespace

import pytest
from conftest import clock_reads_warm, wait_until
from test_api_operator_words import APP, BODY, RELAY, held, relays, stand
from turns_endpoint import CLAUDE, CODEX, OPENCODE, FakeEndpoint, refuse

import moxi_turns
from moxi_comms import api, codex_threads, directors, machine_line
from moxi_comms.adapters import codex_roster, opencode_roster, session
from moxi_comms.adapters.acp import AcpAdapter, AcpAgent
from moxi_comms.adapters.claude_adapter import ClaudeAdapter
from moxi_comms.adapters.codex import CodexAdapter
from moxi_comms.adapters.opencode_hosted import OpenCodeHostedAdapter
from moxi_comms.adapters.pi_adapter import PiAdapter, PiAgent

WORKER = "worker@proj-a"
SESSION = "5e55a1d0-0000-4000-8000-000000000002"
LEAD, OTHER = "lead@proj-a", "herald@proj-a"
#: What each harness's host offers. Pi's and an ACP agent's take a steer as Codex's does.
OFFERS = {"claude": CLAUDE, "codex": CODEX, "pi": CODEX, "opencode": OPENCODE,
          "muse": CODEX}
#: The harnesses whose running turn takes a message.
STEERED = ["claude", "codex", "pi"]


@pytest.fixture
def backend():
    return "local"


@pytest.fixture(autouse=True)
def _warm(monkeypatch):
    clock_reads_warm(monkeypatch, "claude-shim", "codex", "pi", "opencode", "acp")


def hosted_agent(harness: str, cwd: str, **launch):
    ident = {"qualified": WORKER, "name": "worker", "scope": "proj-a", "cwd": cwd}
    if harness == "codex":
        return codex_roster.CodexAgent(**ident, thread_file=codex_threads.path(WORKER),
                                       **launch)
    if harness == "opencode":
        return opencode_roster.OpenCodeAgent(**ident, **launch,
                                             session_file=opencode_roster.session_path(WORKER))
    if harness == "pi":
        return PiAgent(**ident, session_id=SESSION, **launch)
    return AcpAgent(**ident, harness=harness, **launch)


HOSTED = {"codex": CodexAdapter, "opencode": OpenCodeHostedAdapter, "pi": PiAdapter,
          "muse": AcpAdapter}


@pytest.fixture
def launched(rig, tmp_path):
    """`launched(harness, **launch)`: the worker's adapter and its endpoint, with a turn
    running. `launch` is what the launch says of who leads and steers the agent; `of`
    is a wrapper's own launch instead, its Claude `Session` or its harness's agent. With
    `mail_first`, that call sends its mail before the adapter can find the session, so
    the first look at the running turn meets the whole queue at once."""
    adapters, endpoints = [], []

    def make(harness: str, *, mail_first=None, of=None, **launch):
        ep = FakeEndpoint(session_id=SESSION, harness=harness,
                          capabilities=OFFERS[harness])
        endpoints.append(ep)
        ep.turn = {"id": "running", "opening": None, "deliveries": [],
                   "started_at": time.time()}
        ep.turn_number = 1

        def open_session() -> None:
            """The mail that comes first, then the session the adapter looks for."""
            assert wait_until(lambda: WORKER in rig.daemon.bindings)
            if mail_first is not None:
                sent = mail_first()
                assert wait_until(lambda: len(holder.queue) == sent)
            ep.open()

        if harness == "claude":
            if of is None:
                holder = rig.shim(name="worker", scope="proj-a", session_id=None,
                                  start=False, **launch)
                holder.session_id = SESSION
            else:
                holder = session.adapter_shim(of, os.getpid(), clock=rig.clock)
            adapter = ClaudeAdapter(holder, os.getpid(), look_interval=0.05,
                                    idle_poll=0.02, idle_settle=0.05)
            adapters.append(adapter)
            adapter.start(tolerate_offline=False)
            open_session()
        else:
            def find(pid, timeout):
                open_session()            # the adapter is bound and looks once
                return moxi_turns.find(session_id=SESSION)

            adapter = holder = HOSTED[harness](
                of or hosted_agent(harness, str(tmp_path), **launch), find=find,
                autoreconnect=False, clock=rig.clock)
            adapters.append(adapter)
            adapter.start()
        assert wait_until(lambda: adapter.turn_open and bool(ep.watchers))
        return SimpleNamespace(ep=ep, adapter=adapter, holder=holder)

    yield make
    for adapter in adapters:
        adapter.stop()
    for ep in endpoints:
        ep.go_away("the test ended")


def interrupt(rig, sender: str, text: str) -> None:
    name, _, scope = sender.partition("@")
    code, out = rig.send(WORKER, text, "--interrupt", sender={"name": name, "scope": scope})
    assert code == 0, out


def interrupt_as_app(rig, name: str = APP, body: str = BODY) -> None:
    rig.post_as(name, machine_line.compose(
        [WORKER], body, posture=machine_line.POSTURE_NONE, interrupt=True), raw=True)


def helper_reports(text: str) -> None:
    got = api.claim(api.grant_sender(WORKER, "helper", "launch-1", unclaimed_s=60))
    assert api.deliver(got, "call-1", text).outcome == "posted"


def is_waiting(at, count: int = 1) -> bool:
    """The adapter holds `count` messages, judged, and none of them is interrupt mail."""
    return wait_until(lambda: len(at.holder.queue) == count
                      and not any(p.get("interrupt") for p in at.holder.queue))


def steered(at, text: str) -> None:
    """The one hand-in so far put `text` into the running turn, marked."""
    assert wait_until(lambda: len(at.ep.calls) == 1)
    method, _did, _ref, digest = at.ep.calls[0]
    assert method == "steer" and text in digest and "[interrupt]" in digest


def after_the_turn(at, *texts: str, before: int = 0) -> None:
    """`before` hand-ins went into the turn. At its end `texts` come in one digest, in
    this order, unmarked, and nothing comes again after it."""
    time.sleep(0.2)
    assert len(at.ep.calls) == before, "what may not steer waits"
    at.ep.end_turn("answer")
    assert wait_until(lambda: len(at.ep.calls) == before + 1)
    method, did, _ref, digest = at.ep.calls[before]
    assert method == "deliver" and "[interrupt]" not in digest
    places = [digest.find(text) for text in texts]
    assert -1 not in places and places == sorted(places), digest
    if at.ep.turn is not None and at.ep.turn["opening"] == did:
        at.ep.end_turn("answer")
    time.sleep(0.3)
    assert len(at.ep.calls) == before + 1, "each arrives once"


# --------------------------------------------------------------------------- who steers

@pytest.mark.parametrize("harness", STEERED)
@pytest.mark.parametrize("launch", [{"directors": [LEAD]}, {"lead": LEAD}],
                         ids=["a-director", "the-lead"])
def test_the_launchs_lead_steers_and_another_agent_waits(rig, launched, harness, launch):
    at = launched(harness, steered_by="director", **launch)
    interrupt(rig, OTHER, "from another agent")
    assert is_waiting(at)
    interrupt(rig, LEAD, "from the lead")
    steered(at, "from the lead")
    assert "from another agent" not in at.ep.calls[0][3]
    after_the_turn(at, "from another agent", before=1)


@pytest.mark.parametrize("harness", STEERED)
def test_one_queue_is_split_and_what_waits_keeps_its_order(rig, launched, harness):
    def mail() -> int:
        interrupt(rig, OTHER, "waits first")
        interrupt(rig, LEAD, "goes in")
        rig.send(WORKER, "waits second", sender={"name": "lead", "scope": "proj-a"})
        interrupt(rig, OTHER, "waits third")
        return 4

    at = launched(harness, steered_by="director", directors=[LEAD], mail_first=mail)
    steered(at, "goes in")
    assert "waits" not in at.ep.calls[0][3]
    after_the_turn(at, "waits first", "waits second", "waits third", before=1)


@pytest.mark.parametrize("harness", STEERED)
def test_nobody_keeps_the_lead_out_too(rig, launched, harness):
    at = launched(harness, steered_by="nobody", directors=[LEAD])
    interrupt(rig, LEAD, "from the lead")
    assert is_waiting(at)
    after_the_turn(at, "from the lead")


@pytest.mark.parametrize("harness", STEERED)
def test_anyone_lets_another_agent_in(rig, launched, harness):
    at = launched(harness, steered_by="anyone")
    interrupt(rig, OTHER, "from another agent")
    steered(at, "from another agent")


@pytest.mark.parametrize("harness", [*STEERED, "muse"])
def test_with_no_setting_another_agent_steers(rig, launched, harness):
    """An ACP agent has no such setting at all."""
    at = launched(harness, directors=[LEAD])
    interrupt(rig, OTHER, "from another agent")
    steered(at, "from another agent")


# --------------------------------------------------------------------------- whatever the value

@pytest.mark.parametrize("harness", STEERED)
@pytest.mark.parametrize("steered_by", ["director", "nobody"])
def test_the_agents_own_helper_steers(rig, launched, harness, steered_by):
    at = launched(harness, steered_by=steered_by)
    helper_reports("what the helper found")
    steered(at, "what the helper found")


@pytest.mark.parametrize("harness", STEERED)
@pytest.mark.parametrize("steered_by", ["director", "nobody"])
def test_the_app_with_the_operators_words_steers(rig, launched, harness, steered_by):
    stand(APP)
    held(rig, APP)
    at = launched(harness, steered_by=steered_by)
    interrupt_as_app(rig)
    steered(at, "The operator answered.")


@pytest.mark.parametrize("harness", STEERED)
def test_the_app_without_the_operators_words_waits(rig, launched, harness):
    stand(APP)
    held(rig, APP)
    at = launched(harness, steered_by="director")
    interrupt_as_app(rig, body="the app's own note")
    assert is_waiting(at)
    after_the_turn(at, "the app's own note")


@pytest.mark.parametrize("harness", STEERED)
def test_a_name_that_only_relays_words_waits(rig, launched, harness):
    relays(RELAY)
    stand(RELAY)
    held(rig, RELAY)
    at = launched(harness, steered_by="director")
    interrupt_as_app(rig, RELAY)
    assert is_waiting(at)
    after_the_turn(at, "The operator answered.")


# --------------------------------------------------------------------------- once

@pytest.mark.parametrize("harness", STEERED)
def test_a_message_that_may_not_steer_is_judged_once(rig, launched, harness, monkeypatch):
    judged = []
    real = directors.may_steer

    def counted(author, *args, **kw):
        # The adapter's judgments only: the daemon asks the same rule to answer the
        # sender (`session`'s `steers`), which is no judgment of the message.
        if sys._getframe(1).f_globals.get("__name__") != "moxi_comms.daemon":
            judged.append(author["name"])
        return real(author, *args, **kw)

    monkeypatch.setattr(directors, "may_steer", counted)
    at = launched(harness, steered_by="director", directors=[LEAD])
    interrupt(rig, OTHER, "from another agent")
    assert is_waiting(at)
    time.sleep(0.3)                       # many ticks of the Claude adapter
    interrupt(rig, LEAD, "from the lead")
    steered(at, "from the lead")
    assert judged.count(OTHER) == 1
    after_the_turn(at, "from another agent", before=1)
    assert judged.count(OTHER) == 1


@pytest.mark.parametrize("harness", STEERED)
def test_a_turn_that_ends_before_the_steer_lands_takes_the_message_next_once(
        rig, launched, harness):
    at = launched(harness, steered_by="director", directors=[LEAD])
    at.ep.script.append(refuse("idle"))
    interrupt(rig, LEAD, "raced the turn's end")
    assert wait_until(lambda: len(at.ep.calls) == 2)
    steer, deliver = at.ep.calls
    assert (steer[0], deliver[0]) == ("steer", "deliver")
    assert steer[2:] == deliver[2:], "the same digest"
    at.ep.end_turn("answer")
    assert wait_until(lambda: at.ep.turn is not None
                      and at.ep.turn["opening"] == deliver[1])
    at.ep.end_turn("answer")
    time.sleep(0.3)
    assert len(at.ep.calls) == 2, "the text ran once"


# --------------------------------------------------------------------------- no mid-turn mail

def test_opencode_takes_the_leads_and_anothers_at_the_turns_end(rig, launched):
    at = launched("opencode", steered_by="director", directors=[LEAD])
    interrupt(rig, LEAD, "from the lead")
    interrupt(rig, OTHER, "from another agent")
    assert wait_until(lambda: len(at.holder.queue) == 2)
    after_the_turn(at, "from the lead", "from another agent")
