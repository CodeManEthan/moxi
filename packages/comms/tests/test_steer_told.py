"""What a send that asks to steer is told, and what each adapter tells the daemon so it
can be.

With every bind an adapter tells the daemon who may steer its session (`steering`), and,
once its session is found, whether that session takes a message mid-turn
(`takes_steer`). A send that asks to steer (`--interrupt`, the tools' `interrupt`, the
connector's `steer`) adds the question to each bound recipient's `session` read, and the
daemon answers by the one rule (`directors.may_steer`). For each recipient it says can't
be steered, the send says so in one NOTE; nothing a send prints says that a message
steers, since the recipient's adapter decides when the message comes.
"""

from __future__ import annotations

import itertools
import json
import logging
import os
import re
import time
from types import SimpleNamespace

import pytest
from conftest import wait_until, write_config
from fake_turns import fake_find
from test_api_operator_words import APP, BODY, RELAY, held, relays, stand
from test_claude_headless import endpoints, headless_adapter, warm  # noqa: F401 -- fixtures
from test_steered_acp import acp_launched, planned  # noqa: F401 -- `acp_launched` is one
from test_steered_adapters import (  # noqa: F401 -- `_warm` and `launched` are fixtures
    LEAD,
    OTHER,
    SESSION,
    WORKER,
    _warm,
    after_the_turn,
    interrupt,
    is_waiting,
    launched,
    steered,
)
from test_steered_launch import _outside_any_session, wrapped  # noqa: F401 -- fixtures
from test_terminal_session import Played, Ticks, told  # noqa: F401 -- `told` is one

from moxi_comms import api, cache, daemon as daemon_mod, delivered, machine_line, sending
from moxi_comms import secrets, words_rights
from moxi_comms.adapters.claude_shim import lower_barred_interrupts
from moxi_comms.adapters.terminal_session import TerminalAdapter
from moxi_comms.client import DaemonClient
from moxi_comms.mcp import tools as mcp_tools
from moxi_comms.paths import daemon_socket
from moxi_comms.sender import SenderIdentity

#: The four recipients of one send: one for each reason it can't steer, and one it may.
BUILDER, TIMER, MAKER, CODER = ("builder@proj-a", "timer@proj-a", "maker@proj-a",
                                "coder@proj-a")
HERALD = {"name": "herald", "scope": "proj-a"}
CHIEF, FLEET, SQUAD, TICKER = "chief@proj-a", "fleet", "squad", "ticker"

DIRECTOR_NOTE = ("NOTE: only its lead can steer {name}; if it is in a turn, this waits "
                 "until the turn ends.")
NOBODY_NOTE = ("NOTE: {name} takes no message mid-turn from another agent; if it is in "
               "a turn, this waits until the turn ends.")
HARNESS_NOTE = ("NOTE: {name}'s session{on} takes no message mid-turn; if it is in a "
                "turn, this waits until the turn ends.")
#: What no line a send prints may say: that the message steers, or went into a turn.
PROMISES = re.compile(r"\bsteers\b|\bsteered\b|went into|goes into|into (its|the) "
                      r"(running )?turn", re.IGNORECASE)


@pytest.fixture
def backend():
    return "local"


def agent(rig, qualified: str, *, takes_steer=None, **launch):
    """A Claude Code session's shim bound as `qualified`, telling `launch`'s setting and,
    when given, `takes_steer`, as its adapter would once it found the session."""
    name, _, scope = qualified.partition("@")
    shim = rig.shim(name=name, scope=scope or None, global_=not scope, start=False,
                    **launch)
    shim.takes_steer = takes_steer
    shim.start()
    assert wait_until(lambda: qualified in rig.daemon.bindings)
    return shim


def four(rig) -> None:
    """BUILDER: only its lead steers; TIMER: nobody; MAKER: its session takes no message
    mid-turn; CODER: anyone, in a session that does."""
    agent(rig, BUILDER, steered_by="director", lead=LEAD, takes_steer=True)
    agent(rig, TIMER, steered_by="nobody", takes_steer=True)
    agent(rig, MAKER, takes_steer=False)
    agent(rig, CODER, steered_by="anyone", takes_steer=True)


def three_notes(*, on: str = " on Claude Code", tail: str = "") -> list[str]:
    return [DIRECTOR_NOTE.format(name=BUILDER) + tail, NOBODY_NOTE.format(name=TIMER) + tail,
            HARNESS_NOTE.format(name=MAKER, on=on) + tail]


def notes_of(out: str) -> list[str]:
    return [line for line in out.splitlines() if line.startswith("NOTE:")]


def no_promise(*texts) -> None:
    for text in texts:
        for line in str(text).splitlines():
            assert not PROMISES.search(line), line


def questions(monkeypatch) -> list:
    """Every `session` frame any `DaemonClient` sends from here on."""
    asked: list = []
    real = DaemonClient.call

    def call(self, method, params=None, **kw):
        if method == "session":
            asked.append(dict(params or {}))
        return real(self, method, params, **kw)

    monkeypatch.setattr(DaemonClient, "call", call)
    return asked


def bound(rig, qualified: str):
    return rig.daemon.bindings[qualified]


def test_tell_steering_checks_all_routes_as_the_send_only_name(rig, monkeypatch, request):
    from moxi_comms import reserved

    reserved.register(TICKER, chain=secrets.from_config())
    write_config(None, f'[policy]\ndirectors = ["{FLEET}"]\nqueue_owner = "{SQUAD}"\n')
    stand(FLEET)
    agent(rig, CHIEF, takes_steer=True, steered_by="director", lead=LEAD)
    agent(rig, FLEET, takes_steer=True, steered_by="nobody")
    agent(rig, CODER, takes_steer=True, steered_by="anyone")
    agent(rig, MAKER, takes_steer=False)
    agent(rig, SQUAD, takes_steer=False, steered_by="anyone")
    agent(rig, WORKER, steered_by="anyone")
    chat = DaemonClient(daemon_socket()).connect()
    request.addfinalizer(chat.close)
    chat.bind(name="console", scope="global", adapter="connector")

    calls = []
    call = DaemonClient.call

    def read(self, method, params=None, **kw):
        calls.append((method, params))
        return call(self, method, params, **kw)

    monkeypatch.setattr(DaemonClient, "call", read)
    routes = [dict(to=["missing", "operator", FLEET + "@global", CODER, MAKER, "console"]),
              dict(to_directors=True), dict(to_queue_owner=True),
              dict(to_live_agents=True)]
    assert api.check_tell_steering(TICKER, routes) == (
        (FLEET,), (FLEET,), (SQUAD,), tuple(sorted((CHIEF, FLEET, SQUAD))))
    assert calls == [("steering", {"sender": TICKER})]


def test_tell_steering_is_quiet_with_an_older_daemon(rig, monkeypatch):
    monkeypatch.delitem(rig.daemon._methods, "steering")
    assert api.check_tell_steering(TICKER, [{"to": [BUILDER]}]) == ()


def test_tell_steering_is_quiet_without_a_daemon(tmp_path, monkeypatch):
    monkeypatch.setattr(api._paths, "daemon_socket", lambda **kw: tmp_path / "absent")
    assert api.check_tell_steering(TICKER, [{"to": [BUILDER]}], timeout_s=0.25) == ()


# =========================================================================== the bind

def test_a_shims_bind_carries_its_setting_and_its_session_once_found(rig):
    shim = agent(rig, BUILDER, steered_by="director", lead=LEAD, directors=(CHIEF,),
                 policy_directors=())
    b = bound(rig, BUILDER)
    assert b.steering == {"steered_by": "director", "lead": LEAD, "directors": (CHIEF,),
                          "policy_directors": ()}
    assert b.takes_steer is None, "no session found yet"
    shim.notify_endpoint(present=True, takes_steer=True)
    assert wait_until(lambda: b.takes_steer is True)


def test_a_launch_with_no_setting_tells_it_too(rig):
    agent(rig, CODER)
    assert bound(rig, CODER).steering == {"steered_by": None, "lead": None,
                                          "directors": (), "policy_directors": ()}


@pytest.mark.parametrize("harness, takes", [("codex", True), ("opencode", False),
                                            ("pi", True), ("muse", True)])
def test_a_hosted_adapter_tells_its_setting_and_then_its_found_session(
        rig, monkeypatch, tmp_path, harness, takes):
    """Codex, OpenCode, Pi and an ACP agent: the binding holds the launch's setting from
    the bind, and `takes_steer` only once the session is found, by what it offers."""
    from test_steered_adapters import HOSTED, OFFERS, SESSION, hosted_agent
    from turns_endpoint import FakeEndpoint

    import moxi_turns

    ep = FakeEndpoint(session_id=SESSION, harness=harness, capabilities=OFFERS[harness])
    before = []

    def find(pid, timeout):
        assert wait_until(lambda: WORKER in rig.daemon.bindings)
        b = bound(rig, WORKER)
        before.append((dict(b.steering), b.takes_steer))
        ep.open()
        return moxi_turns.find(session_id=SESSION)

    adapter = HOSTED[harness](
        hosted_agent(harness, str(tmp_path), steered_by="director", lead=LEAD),
        find=find, autoreconnect=False, clock=rig.clock)
    try:
        adapter.start()
        assert wait_until(lambda: bound(rig, WORKER).takes_steer is takes)
        assert before == [({"steered_by": "director", "lead": LEAD, "directors": (),
                            "policy_directors": ()}, None)]
    finally:
        adapter.stop()
        ep.go_away("the test ended")


def test_a_claude_adapter_tells_its_found_session_and_not_before(rig, launched):
    before = []

    def first() -> int:
        b = bound(rig, WORKER)
        before.append((b.steering["steered_by"], b.takes_steer))
        return 0

    launched("claude", steered_by="director", lead=LEAD, mail_first=first)
    assert before == [("director", None)]
    assert wait_until(lambda: bound(rig, WORKER).takes_steer is True)


def test_a_headless_claude_session_says_it_takes_no_message_mid_turn(rig,
                                                                     headless_adapter):
    """It takes a steer and reads it at its next turn, as its launch's line says."""
    from moxi_comms.adapters import headless, session

    a = headless_adapter("done")
    assert wait_until(lambda: bound(rig, "reviewer@proj-a").takes_steer is False)
    assert a.takes_steer() is False
    assert headless.reads_steer_at_next_turn(headless=True)
    line = session.steering_line("anyone", (), headless=True)
    assert line.endswith("; read at the next turn")


def test_a_terminal_says_false_from_its_first_bind(rig, monkeypatch):
    at = planned("--steered-by", "nobody", "--lead", LEAD, terminal=True)
    host, ticks = Played(), Ticks()
    at_find = []
    real_find = fake_find(host)

    def find(*args, **kw):
        assert wait_until(lambda: WORKER in rig.daemon.bindings)
        at_find.append(bound(rig, WORKER).takes_steer)
        return real_find(*args, **kw)

    adapter = TerminalAdapter(at.agent, find=find, harness_pid=os.getpid(),
                              autoreconnect=True, backoff=itertools.repeat(0.05),
                              clock=rig.clock, ask_clock=ticks, find_step_s=0.05)
    try:
        adapter.start()
        assert wait_until(lambda: adapter.session is not None)
        assert at_find and at_find[0] is False
        assert bound(rig, WORKER).steering["steered_by"] == "nobody"
        assert bound(rig, WORKER).takes_steer is False
    finally:
        adapter.stop()
        host.gone("the test ended")


def test_after_a_restart_of_the_daemon_each_bind_tells_both_again(rig):
    again = agent(rig, BUILDER, steered_by="nobody", takes_steer=True,
                  autoreconnect=True, backoff=itertools.repeat(0.05))
    rig.daemon.stop()
    fresh = daemon_mod.Daemon(rig.record, clock=rig.clock, start_trim_thread=False).start()
    rig.daemon = fresh
    assert wait_until(lambda: BUILDER in fresh.bindings, timeout=10)
    b = fresh.bindings[BUILDER]
    assert b.steering["steered_by"] == "nobody" and b.takes_steer is True
    assert again.identity == BUILDER


# ------------------------------------------------------------------- what isn't told

def raw_bind(qualified: str, **fields):
    """A bind as an adapter that tells neither field sends it, of a warm Claude Code
    session; `fields` go into the frame as they are."""
    from conftest import projects_root, warm_session

    name, _, scope = qualified.partition("@")
    params = {"name": name, "scope": scope, "project": scope, "global": False,
              "adapter": "claude-shim", "session_id": warm_session(),
              "projects_root": str(projects_root()), "turned": True, **fields}
    client = DaemonClient(daemon_socket()).connect()
    client.call("bind", params)
    return client


@pytest.mark.parametrize("steering", [
    "director",
    {"steered_by": "director"},
    {"steered_by": "sometimes", "lead": None, "directors": [], "policy_directors": []},
    {"steered_by": None, "lead": 7, "directors": [], "policy_directors": []},
    {"steered_by": None, "lead": None, "directors": [""], "policy_directors": []},
], ids=["not-a-table", "a-part", "an-unknown-value", "a-lead-not-a-name",
        "an-empty-director"])
def test_a_steering_comms_cant_read_counts_as_not_told_and_the_bind_works(
        rig, caplog, steering):
    with caplog.at_level(logging.WARNING, logger="comms.daemon"):
        client = raw_bind(BUILDER, steering=steering)
    try:
        assert bound(rig, BUILDER).steering is None
        said = [r for r in caplog.records if "`steering`" in r.getMessage()]
        assert len(said) == 1
    finally:
        client.close()


def test_a_key_it_doesnt_know_is_passed_over(rig):
    client = raw_bind(BUILDER, steering={"steered_by": "anyone", "lead": None,
                                         "directors": [], "policy_directors": [],
                                         "later": True},
                      unknown_field=1, takes_steer=True)
    try:
        b = bound(rig, BUILDER)
        assert b.steering["steered_by"] == "anyone" and b.takes_steer is True
    finally:
        client.close()


def test_takes_steer_counts_only_as_a_bool(rig):
    client = raw_bind(BUILDER)
    try:
        client.notify("activity", {"identity": BUILDER, "takes_steer": "yes"})
        client.notify("activity", {"identity": BUILDER, "takes_steer": 1})
        time.sleep(0.2)
        assert bound(rig, BUILDER).takes_steer is None
        client.notify("activity", {"identity": BUILDER, "takes_steer": False})
        assert wait_until(lambda: bound(rig, BUILDER).takes_steer is False)
    finally:
        client.close()


def test_a_connection_that_doesnt_hold_the_binding_changes_nothing(rig):
    agent(rig, BUILDER, steered_by="nobody", takes_steer=True)
    other = DaemonClient(daemon_socket()).connect()
    try:
        other.notify("activity", {"identity": BUILDER, "takes_steer": False,
                                  "steering": {"steered_by": "anyone", "lead": None,
                                               "directors": [], "policy_directors": []}})
        time.sleep(0.2)
        b = bound(rig, BUILDER)
        assert b.takes_steer is True and b.steering["steered_by"] == "nobody"
    finally:
        other.close()


def test_the_connectors_binding_tells_neither(rig):
    client = DaemonClient(daemon_socket()).connect()
    try:
        client.bind(name="console", scope="global", adapter="connector")
        b = bound(rig, "console")
        assert (b.steering, b.takes_steer) == (None, None)
    finally:
        client.close()


# =========================================================================== the answer

def ask(rig, identity: str, question=None) -> dict:
    client = DaemonClient(daemon_socket()).connect()
    try:
        frame = {"identity": identity}
        if question is not None:
            frame["steer"] = question
        return client.call("session", frame)
    finally:
        client.close()


def q(sender: str, *, operator: bool = False, words: bool = False) -> dict:
    return {"sender": sender, "operator": operator, "words": words}


def test_the_answer_by_its_order(rig):
    agent(rig, BUILDER, steered_by="director", lead=LEAD, takes_steer=True)
    agent(rig, TIMER, steered_by="nobody", takes_steer=False)
    agent(rig, CODER, steered_by="anyone")
    raw = raw_bind("older@proj-a")
    try:
        got = ask(rig, TIMER, q(LEAD))
        assert (got["steers"], got["steers_not"]) == (False, "harness")
        assert ask(rig, "older@proj-a", q(LEAD))["steers"] is None
        got = ask(rig, BUILDER, q(OTHER))
        assert (got["steers"], got["steers_not"]) == (False, "director")
        got = ask(rig, BUILDER, q(LEAD))
        assert got["steers"] is True and "steers_not" not in got
        assert ask(rig, CODER, q(OTHER))["steers"] is None, "its session isn't found yet"
        assert ask(rig, "nobody-holds@proj-a", q(OTHER))["steers"] is None
    finally:
        raw.close()


def test_an_endpoint_that_went_away_answers_null(rig):
    shim = agent(rig, CODER, steered_by="anyone", takes_steer=True)
    assert ask(rig, CODER, q(OTHER))["steers"] is True
    shim.notify_endpoint(present=False)
    assert wait_until(lambda: bound(rig, CODER).endpoint is False)
    assert ask(rig, CODER, q(OTHER))["steers"] is None


def test_a_read_that_didnt_ask_answers_as_it_did(rig):
    agent(rig, BUILDER, steered_by="director", takes_steer=True)
    got = ask(rig, BUILDER)
    assert "steers" not in got and "steers_not" not in got
    assert "steers" not in ask(rig, "nobody-holds@proj-a")


def test_the_answer_changes_nothing(rig):
    agent(rig, BUILDER, steered_by="director", takes_steer=True)
    before = dict(vars(bound(rig, BUILDER)))
    ask(rig, BUILDER, q(OTHER))
    after = dict(vars(bound(rig, BUILDER)))
    assert {k: v for k, v in after.items() if k != "session_seen_at"} == {
        k: v for k, v in before.items() if k != "session_seen_at"}


# ------------------------------------------------------------- the table of senders

#: Each launch of the recipient, and the senders it lets in.
LAUNCHES = {
    "anyone": dict(steered_by="anyone", directors=(CHIEF,)),
    "director": dict(steered_by="director", directors=(CHIEF, FLEET, SQUAD),
                     policy_directors=(FLEET, SQUAD)),
    "director-led": dict(steered_by="director", directors=(FLEET, SQUAD),
                         policy_directors=(FLEET, SQUAD), lead=LEAD),
    "nobody": dict(steered_by="nobody", directors=(CHIEF,), lead=LEAD),
    "no-setting": dict(directors=(CHIEF,)),
}
SENDERS = ("operator", CHIEF, LEAD, FLEET, SQUAD, OTHER, TICKER, "app-words",
           "relay-words", "app-plain")
LET_IN = {
    "anyone": set(SENDERS),
    "director": {"operator", CHIEF, FLEET, "app-words"},
    "director-led": {"operator", LEAD, FLEET, "app-words"},
    "nobody": {"operator", "app-words"},
    "no-setting": set(SENDERS),
}


def _post(rig, sender: str, text: str):
    """Post one interrupt message to WORKER as `sender`, the way it reaches the record;
    and the question its send would ask, by the send's own words test."""
    body = machine_line.compose([WORKER], text, posture=machine_line.POSTURE_NONE,
                                interrupt=True)
    if sender == "operator":
        msg = rig.record.post_as_user(rig.prov.operator_user_id, rig.names_channel, body,
                                      token=rig.operator_token)
        return msg, q("operator", operator=True)
    if sender == TICKER:
        return rig.record.post_as_reserved(TICKER, rig.names_channel, body), q(TICKER)
    name, words_text = {"app-words": (APP, BODY), "relay-words": (RELAY, BODY),
                        "app-plain": (APP, "the app's own note")}.get(sender,
                                                                      (sender, text))
    if words_text is not text:
        body = machine_line.compose([WORKER], words_text,
                                    posture=machine_line.POSTURE_NONE, interrupt=True)
    msg = rig.post_as(name, body, raw=True)
    said = ["Yes, \"B\" first."] if words_text == BODY else None
    args = SimpleNamespace(words=said, asked=None)
    ctx = SimpleNamespace(env=dict(os.environ), clock=time.time)
    sender_id = SenderIdentity.for_agent(*((name, "global") if "@" not in name
                                           else name.split("@")))
    question, known = sending._steer_question(args, ctx, sender_id, operator=False)
    assert known
    return msg, question


@pytest.mark.parametrize("launch", list(LAUNCHES))
def test_the_daemons_answer_and_the_adapters_act_agree_for_each_sender(rig, launch):
    """For each sender, the daemon's `steers` and what the adapter then does with that
    very message in a running turn (`lower_barred_interrupts`, which a flush runs) say
    the same; the table says which ones it is."""
    stand(APP)
    stand(RELAY)
    stand(FLEET)
    relays(RELAY)
    held(rig, APP)
    held(rig, RELAY)
    secrets_chain = secrets.from_config()
    from moxi_comms import reserved

    reserved.register(TICKER, chain=secrets_chain)
    setting = LAUNCHES[launch]
    agent(rig, WORKER, takes_steer=True, **setting)
    let_in = set()
    for sender in SENDERS:
        msg, question = _post(rig, sender, f"from {sender}")
        payload = dict(rig.daemon._payload_of(str(msg.id)), interrupt=True)
        lower_barred_interrupts([payload], setting.get("steered_by"),
                                directors=setting.get("directors", ()),
                                policy=setting.get("policy_directors", ()),
                                lead=setting.get("lead"))
        answer = ask(rig, WORKER, question)
        assert answer["steers"] is payload["interrupt"], (sender, answer, payload["author"])
        if answer["steers"]:
            let_in.add(sender)
        else:
            assert answer["steers_not"] == setting["steered_by"]
    assert let_in == LET_IN[launch]


# ---------------------------------------------------------- the whole way, in a turn

def test_in_a_running_turn_the_note_and_the_adapter_agree(
        rig, launched, wrapped, mcp_planner):  # noqa: F811
    at = launched("claude", of=wrapped("claude", f"--lead={LEAD}").of)
    assert wait_until(lambda: bound(rig, WORKER).takes_steer is True)
    expected_note = DIRECTOR_NOTE.format(name=WORKER)
    code, out = interrupt_out(rig, WORKER, "--check")
    assert code == 0 and notes_of(out) == [expected_note]
    tool = tool_send(rig, [WORKER], interrupt=True)
    assert not tool.is_error
    assert tool.structured_content["notes"] == [expected_note]
    assert tool.structured_content["recipients"][0]["steers"] is False
    code, out = rig.send(WORKER, "from another agent", "--interrupt",
                         sender={"name": "herald", "scope": "proj-a"})
    assert code == 0 and notes_of(out) == [expected_note]
    assert is_waiting(at, 2)
    code, out = rig.send(WORKER, "from the lead", "--interrupt",
                         sender={"name": "lead", "scope": "proj-a"})
    assert code == 0 and notes_of(out) == []
    no_promise(out)
    steered(at, "from the lead")
    after_the_turn(at, "look", "from another agent", before=1)


def test_a_replaced_adapter_without_a_stamp_steers_and_gives_no_note(
        rig, launched, wrapped):  # noqa: F811
    from moxi_comms.adapters import respawn

    env = wrapped("claude").env
    assert env.pop(api.STEERED_BY_ENV) == "director"
    old_session = respawn.session_of(SESSION, env)
    assert old_session.steered_by is None
    at = launched("claude", of=old_session)
    code, out = interrupt_out(rig, WORKER, text="from another agent")
    assert code == 0 and notes_of(out) == []
    steered(at, "from another agent")


def test_an_opencode_session_is_named_in_the_note(rig, monkeypatch, tmp_path):
    from test_steered_adapters import HOSTED, OFFERS, SESSION, hosted_agent
    from turns_endpoint import FakeEndpoint

    import moxi_turns

    ep = FakeEndpoint(session_id=SESSION, harness="opencode",
                      capabilities=OFFERS["opencode"])

    def find(pid, timeout):
        ep.open()
        return moxi_turns.find(session_id=SESSION)

    adapter = HOSTED["opencode"](hosted_agent("opencode", str(tmp_path)), find=find,
                                 autoreconnect=False, clock=rig.clock)
    try:
        adapter.start()
        assert wait_until(lambda: bound(rig, WORKER).takes_steer is False)
        code, out = interrupt_out(rig, WORKER)
        assert code == 0
        assert notes_of(out) == [HARNESS_NOTE.format(name=WORKER, on=" on OpenCode")]
    finally:
        adapter.stop()
        ep.go_away("the test ended")


def interrupt_out(rig, to, *flags, text="look"):
    return rig.send(to, text, "--interrupt", *flags, sender=HERALD)


# =========================================================================== the NOTEs

def test_a_send_to_four_says_three_notes_in_line_zeros_order(rig):
    four(rig)
    code, out = interrupt_out(rig, ",".join([BUILDER, TIMER, MAKER, CODER]))
    assert code == 0, out
    assert notes_of(out) == three_notes()
    no_promise(out)
    got = api.send(api.Sender.operator(rig.prov.operator_user_id), [CODER], "x",
                   posture="none", interrupt=True)
    assert [r.steers for r in got.recipients] == [True]


def test_check_says_the_same_notes(rig):
    four(rig)
    code, out = interrupt_out(rig, ",".join([BUILDER, TIMER, MAKER, CODER]), "--check")
    assert code == 0 and out.startswith(sending.WOULD_SEND)
    assert notes_of(out) == three_notes()
    no_promise(out)


def test_a_reply_says_its_note(rig):
    four(rig)
    mid = rig.post_as(BUILDER, ["herald@proj-a"], "which one?",
                      ).id
    code, out = rig.cli(["reply", str(mid), "the second", "--interrupt"], **HERALD)
    assert code == 0, out
    assert notes_of(out) == [DIRECTOR_NOTE.format(name=BUILDER)]
    no_promise(out)


@pytest.mark.parametrize("flags, tail", [
    (("--expires", "30m"), " It expires in 30 minutes, whether or not that turn has ended."),
    (("--expires", "never"), ""),
    ((), ""),
], ids=["an-expiry", "never", "the-configs-default"])
def test_an_expiry_the_sender_set_goes_on_the_note(rig, flags, tail):
    four(rig)
    write_config(None, "[delivery]\nexpiry = \"2h\"\n")
    code, out = interrupt_out(rig, ",".join([BUILDER, TIMER, MAKER]), *flags)
    assert code == 0, out
    assert notes_of(out) == three_notes(tail=tail)


def test_none_for_a_send_that_didnt_ask_and_it_reads_as_it_did(rig, monkeypatch):
    """The same text whether or not the recipients' adapters told anything, the same
    `session` question and the same answer."""
    four(rig)
    raw = [raw_bind(f"old-{n}@proj-a") for n in ("builder", "timer", "maker", "coder")]
    try:
        asked = questions(monkeypatch)
        new = [BUILDER, TIMER, MAKER, CODER]
        old = [f"old-{n}@proj-a" for n in ("builder", "timer", "maker", "coder")]
        code, told_out = rig.send(",".join(new), "fyi", sender=HERALD)
        code_old, old_out = rig.send(",".join(old), "fyi", sender=HERALD)
        assert (code, code_old) == (0, 0)
        assert notes_of(told_out) == notes_of(old_out) == []

        def masked(text):
            text = re.sub(r"\d{6,}", "ID", text)
            for a, b in zip(new, old):
                text = text.replace(b, a)
            return text

        assert masked(told_out) == masked(old_out)
        assert asked and all(set(frame) == {"identity"} for frame in asked)
        got = api.send(api.Sender.operator(rig.prov.operator_user_id), new, "x",
                       posture="none")
        assert [r.steers for r in got.recipients] == [None] * 4
        code, out = rig.send(",".join(new), "fyi", "--check", sender=HERALD)
        assert notes_of(out) == []
        mid = rig.post_as(BUILDER, ["herald@proj-a"], "which one?").id
        code, out = rig.cli(["reply", str(mid), "the second"], **HERALD)
        assert code == 0 and notes_of(out) == []
        assert all(set(frame) == {"identity"} for frame in asked)
    finally:
        for client in raw:
            client.close()


def test_none_for_the_operator_an_unbound_name_or_a_session_not_found(rig):
    agent(rig, CODER, steered_by="anyone")
    code, out = interrupt_out(rig, f"operator,{CODER},nobody-holds@proj-a", "--new-name")
    assert code == 0, out
    assert sending.INTERRUPT_IGNORED_OPERATOR in out
    assert [n for n in notes_of(out) if "mid-turn" in n or "can steer" in n] == []


def test_none_for_a_recipient_whose_cache_holds_it(rig, monkeypatch):
    agent(rig, BUILDER, steered_by="director", takes_steer=True)
    real = cache.clock_state

    def reads(adapter, session_id, **kw):
        if kw.get("name") == BUILDER:
            return cache.Clock(cache.COLD, age_s=2 * 3600.0, ttl_s=3600.0)
        return real(adapter, session_id, **kw)

    monkeypatch.setattr(cache, "clock_state", reads)
    code, out = interrupt_out(rig, BUILDER)
    assert code == 0, out
    assert "held:" in out and notes_of(out) == []


def test_api_steers_true_false_and_none(rig):
    four(rig)
    got = api.send(api.Sender.operator(rig.prov.operator_user_id),
                   [BUILDER, TIMER, MAKER, CODER, "operator"], "x", posture="none",
                   interrupt=True)
    # The operator steers its own setting's recipients; the harness one it can't.
    assert {r.qualified: r.steers for r in got.recipients} == {
        BUILDER: True, TIMER: True, MAKER: False, CODER: True, "operator": None}
    assert list(got.notes) == [sending.NOT_BOUND_NOTE.format(name="operator"),
                               HARNESS_NOTE.format(name=MAKER, on=" on Claude Code"),
                               sending.INTERRUPT_IGNORED_OPERATOR]


# ---------------------------------------------------------------- comms' own tools

@pytest.fixture
def mcp_planner(rig, bind_answered):
    from conftest import projects_root, warm_session
    from moxi_comms.mcp import tokens

    client, _answer = bind_answered(
        name="planner", scope="proj-a", adapter="claude-shim", session_id=warm_session(),
        projects_root=str(projects_root()), turned=True, claim="tools-planner-1")
    client.mcp_token(tokens.digest(tokens.mint()))


def tool_send(rig, to, **kw):
    params = {"to": to, "text": "look", "posture": "none", "expires": None,
              "interrupt": False, "reply_to": None, "new": False, "new_name": False}
    params.update(kw)
    return mcp_tools.Tools(rig.daemon).send("planner@proj-a", "tools-planner-1", params)


def valid(schema: dict, value: dict) -> None:
    """Each recipient the answer gives holds the schema's required keys, and its
    `steers`, where given, is a boolean the schema names but doesn't require."""
    item = schema["properties"]["recipients"]["items"]
    assert "steers" not in item.get("required", ())
    assert item["properties"]["steers"] == {"type": "boolean"}
    for r in value["recipients"]:
        assert set(item.get("required", ())) <= set(r)
        assert set(r) <= set(item["properties"])
        assert type(r.get("steers", False)) is bool


def test_the_tools_say_the_notes_and_steers(rig, mcp_planner):
    four(rig)
    got = tool_send(rig, [BUILDER, TIMER, MAKER, CODER], interrupt=True)
    assert not got.is_error, got.content[0].text
    s = got.structured_content
    valid(mcp_tools.OUTPUTS["send"], s)
    assert [r.get("steers") for r in s["recipients"]] == [False, False, False, True]
    assert s["notes"] == three_notes()
    assert notes_of(got.content[0].text) == three_notes()
    no_promise(got.content[0].text)
    plain = tool_send(rig, [BUILDER, CODER]).structured_content
    valid(mcp_tools.OUTPUTS["send"], plain)
    assert all("steers" not in r for r in plain["recipients"])
    assert "steers" not in mcp_tools.OUTPUTS["send"]["properties"]["recipients"][
        "items"]["required"]
    mid = rig.post_as(BUILDER, ["planner@proj-a"], "which one?").id
    reply = mcp_tools.Tools(rig.daemon).reply("planner@proj-a", "tools-planner-1", {
        "message_id": str(mid), "text": "the second", "interrupt": True})
    valid(mcp_tools.OUTPUTS["reply"], reply.structured_content)
    assert reply.structured_content["notes"] == [DIRECTOR_NOTE.format(name=BUILDER)]
    assert reply.structured_content["recipients"][0]["steers"] is False


def test_the_tools_descriptions_say_where_interrupt_reaches(rig):
    text = mcp_tools.descriptions()["send"]
    assert ("Set interrupt to reach a busy recipient between its tool calls where its "
            "setup and harness allow; a NOTE says when not.") in text
    assert "OpenCode" not in text


# ------------------------------------------------------------------ the connector

@pytest.fixture
def app_tools(rig):
    pytest.importorskip("moxi_connector")
    from moxi import modules

    if not modules.load("connector", interface=1).ok:
        pytest.skip("the connector module is not installed")
    from test_connector_tools import fast, make_tools

    from moxi_comms.connector.link import Link

    link = Link(APP, backoff=fast, held_retry=0.2)
    link.start()
    assert wait_until(lambda: link.bound)
    yield make_tools(rig, link, 5)
    link.stop()


def app_call(tools, name, args):
    from test_connector_tools import call

    return call(tools, name, args)[0]


def test_the_connectors_send_says_the_harness_note_and_steers(rig, app_tools):
    four(rig)
    got = app_call(app_tools, "send", {"to": [BUILDER, TIMER, MAKER, CODER],
                                       "text": "B first.", "posture": "none",
                                       "words": ["B first."]})
    assert not got.is_error, got.text
    recipients = got.structured["recipients"]
    # The operator's words count from the app: only the session that takes no message
    # mid-turn is noted.
    assert [r.get("steers") for r in recipients] == [True, True, False, True]
    assert got.structured["notes"] == [HARNESS_NOTE.format(name=MAKER,
                                                           on=" on Claude Code")]
    no_promise(got.text)


def test_the_connector_with_words_that_dont_count_says_all_three(rig, app_tools,
                                                                 monkeypatch):
    monkeypatch.setattr(words_rights, "connector_words_count", lambda *a, **kw: False)
    four(rig)
    got = app_call(app_tools, "send", {"to": [BUILDER, TIMER, MAKER, CODER],
                                       "text": "B first.", "posture": "none",
                                       "words": ["B first."]})
    assert got.structured["notes"] == three_notes()
    assert [r.get("steers") for r in got.structured["recipients"]] == [False, False,
                                                                       False, True]


def test_where_the_words_test_cant_be_made_only_the_harness_is_said(rig, app_tools,
                                                                   monkeypatch):
    def broken(*args, **kw):
        raise api.DaemonError("comms' binding history can't be read")

    monkeypatch.setattr(words_rights, "tier_at", broken)
    four(rig)
    got = app_call(app_tools, "send", {"to": [BUILDER, TIMER, MAKER, CODER],
                                       "text": "B first.", "posture": "none",
                                       "words": ["B first."]})
    assert got.structured["notes"] == [HARNESS_NOTE.format(name=MAKER,
                                                           on=" on Claude Code")]
    # The setting's answer needs the words test, so it says nothing; anyone's doesn't.
    assert [r.get("steers") for r in got.structured["recipients"]] == [None, None,
                                                                       False, True]


@pytest.mark.parametrize("args, config_text", [
    ({}, None),
    ({"words": ["B first."]}, "[connector]\nsteer_words = false\n"),
    ({"words": ["B first."], "steer": False}, None),
], ids=["no-words", "switch-off", "steer-false"])
def test_none_for_the_apps_send_that_doesnt_ask(rig, app_tools, monkeypatch, args,
                                               config_text):
    four(rig)
    if config_text:
        write_config(None, config_text)
    asked = questions(monkeypatch)
    got = app_call(app_tools, "send", {"to": [BUILDER, TIMER, MAKER], "text": "B first.",
                                       "posture": "none", **args})
    assert got.structured["notes"] == []
    assert all("steers" not in r for r in got.structured["recipients"])
    assert all("steer" not in frame for frame in asked)


def test_send_and_wait_never_asks(rig, app_tools, monkeypatch):
    four(rig)
    asked = questions(monkeypatch)
    got = app_call(app_tools, "send_and_wait", {"to": BUILDER, "text": "which?",
                                                "wait_s": 1})
    assert got.structured["message_id"] is not None
    assert all("steers" not in r for r in got.structured["recipients"])
    assert not [n for n in got.structured["notes"] if "mid-turn" in n]
    assert all("steer" not in frame for frame in asked)


def test_none_for_the_connectors_own_name(rig, app_tools):
    code, out = interrupt_out(rig, APP)
    assert code == 0, out
    assert [n for n in notes_of(out) if "mid-turn" in n or "can steer" in n] == []


# ========================================================================= old and new

def test_an_older_daemon_with_a_new_adapter_and_a_new_send(rig, monkeypatch):
    """A daemon that knows neither field nor the question: the bind works, the send goes,
    nothing is said."""
    real_take = daemon_mod.Daemon._take_session
    real_session = daemon_mod.Daemon._session_query

    def take(self, b, frame, **kw):
        frame = {k: v for k, v in frame.items() if k not in ("steering", "takes_steer")}
        return real_take(self, b, frame, **kw)

    def session_query(self, frame):
        return real_session(self, {k: v for k, v in frame.items() if k != "steer"})

    monkeypatch.setattr(daemon_mod.Daemon, "_take_session", take)
    monkeypatch.setattr(daemon_mod.Daemon, "_session_query", session_query)
    four(rig)
    code, out = interrupt_out(rig, ",".join([BUILDER, TIMER, MAKER, CODER]))
    assert code == 0, out
    assert notes_of(out) == []
    got = api.send(api.Sender.operator(rig.prov.operator_user_id), [MAKER], "x",
                   posture="none", interrupt=True)
    assert [r.steers for r in got.recipients] == [None]


def test_an_older_adapter_with_a_new_daemon_says_nothing(rig):
    raw = raw_bind(BUILDER)
    try:
        assert ask(rig, BUILDER, q(OTHER))["steers"] is None
        code, out = interrupt_out(rig, BUILDER)
        assert code == 0 and notes_of(out) == []
    finally:
        raw.close()


def test_an_older_send_asks_nothing_and_a_new_one_reads_an_answer_without_steers(rig):
    agent(rig, BUILDER, steered_by="director", takes_steer=True)
    target = cache.target_for_name(BUILDER, {"bound": True, "adapter": "claude-shim",
                                             "cache_kind": "warm"})
    assert (target.steers, target.steers_not) == (None, None)
    weird = cache.target_for_name(BUILDER, {"bound": True, "cache_kind": "warm",
                                            "steers": False, "steers_not": "later"})
    assert (weird.steers, weird.steers_not) == (None, None)


# ========================================================================= the roster

def agents_out(rig, *flags) -> str:
    code, out = rig.cli(["agents", *flags])
    assert code == 0, out
    return out


def row_of(out: str, qualified: str) -> str:
    [row] = [line for line in out.splitlines() if line.startswith(qualified + " ")]
    return row


def test_agents_says_each_setting_and_seats_the_lead(rig):
    agent(rig, BUILDER, steered_by="director", lead=LEAD, takes_steer=True)
    agent(rig, TIMER, steered_by="nobody", takes_steer=True)
    agent(rig, CODER, steered_by="anyone")
    agent(rig, MAKER, takes_steer=False)
    raw = raw_bind("older@proj-a")
    try:
        out = agents_out(rig)
        assert row_of(out, BUILDER).endswith("adapter claude-shim, steered by director")
        assert row_of(out, TIMER).endswith("adapter claude-shim, steered by nobody")
        assert row_of(out, CODER).endswith("adapter claude-shim, steered by anyone")
        assert row_of(out, MAKER).endswith("adapter claude-shim")
        assert row_of(out, "older@proj-a").endswith("adapter claude-shim")
        seats = agents_out(rig, "--seats")
        assert row_of(seats, BUILDER).endswith(f"steered by director ({LEAD})")
        assert row_of(seats, MAKER).endswith("adapter claude-shim, interrupt delivers "
                                             "at idle")
        assert row_of(seats, "older@proj-a").endswith("adapter claude-shim")
        from moxi_comms.adapters import shim_roster

        text, _ok = shim_roster.snapshot(daemon_socket())
        assert f"{BUILDER:<24} chosen     adapter claude-shim, steered by director" in text
        listed = mcp_tools.Tools(rig.daemon).agents("coder@proj-a", None, {})
        assert "steered by nobody" in listed.content[0].text
    finally:
        raw.close()


def test_a_director_with_a_declared_director_names_no_lead(rig):
    agent(rig, BUILDER, steered_by="director", lead=LEAD, directors=(CHIEF,))
    assert row_of(agents_out(rig, "--seats"), BUILDER).endswith("steered by director")


def test_agents_json_and_the_daemons_rows(rig):
    agent(rig, BUILDER, steered_by="director", lead=LEAD, takes_steer=False)
    agent(rig, CODER)
    raw = raw_bind("older@proj-a")
    try:
        client = DaemonClient(daemon_socket()).connect()
        try:
            rows = {b["qualified"]: b for b in client.call("agents")["bindings"]}
        finally:
            client.close()
        pick = ("steered_by", "lead", "takes_steer", "steering_told")
        assert [rows[BUILDER][k] for k in pick] == ["director", LEAD, False, True]
        assert [rows[CODER][k] for k in pick] == [None, None, None, True]
        assert [rows["older@proj-a"][k] for k in pick] == [None, None, None, False]
        doc = json.loads(agents_out(rig, "--json"))
        got = {r["qualified"]: r for r in doc["rows"]}
        assert (got[BUILDER]["steered_by"], got[BUILDER]["lead"],
                got[BUILDER]["takes_steer"]) == ("director", LEAD, False)
        assert (got["older@proj-a"]["steered_by"], got["older@proj-a"]["takes_steer"]) == (
            None, None)
        agents = {a.qualified: a for a in api.roster().bound}
        assert (agents[BUILDER].steered_by, agents[BUILDER].lead,
                agents[BUILDER].takes_steer) == ("director", LEAD, False)
        assert api.RosterRow("x", "x", None, live=False, kind=None, module=None,
                             tier=None, adapter=None).takes_steer is None
    finally:
        raw.close()


# ============================================================= an ACP lead, no start text

def test_on_acp_without_start_text_a_leads_mail_is_information(rig, acp_launched):
    """A lead steers and directs nothing: a session that never got comms' start text
    shows the line that mail is information under its message, as under another agent's."""
    from turns_endpoint import CODEX

    agent_ = planned("--steered-by", "director", "--lead", LEAD).agent
    agent_.without_start_text = True
    at = acp_launched(agent_, offers=CODEX)
    interrupt(rig, LEAD, "from the lead")
    steered(at, "from the lead")
    digest = at.ep.calls[0][3]
    lines = digest.splitlines()
    first = next(i for i, line in enumerate(lines) if LEAD in line and "[interrupt]" in line)
    assert lines[first + 1] == delivered.INFO_LINE
