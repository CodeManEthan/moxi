"""comms' connector acting for several names: `[connector] identities`, the tools' optional
`identifier`, and what an older host does with names listed; then the app names a
sign-in acts as on a host offering interface 11, which name each call acts for, how an
app name joins and leaves, and the load on older hosts. Against a real daemon on the rig,
through the provider the host loads; nothing here starts the connector's listener."""

from __future__ import annotations

import asyncio
import os
import threading
import time

import pytest
from moxi import modules

from moxi_comms import api as comms_api
from moxi_comms import chat_address as address
from moxi_comms import cli, config, connector, directory, machine_line, mail_status
from moxi_comms import name_holders, wire
from moxi_comms.client import DaemonClient, DaemonError
from moxi_comms.config import APP_NAMES
from moxi_comms.connector import identities as identities_mod
from moxi_comms.connector import mail
from moxi_comms.connector import tools as tools_mod
from moxi_comms.connector.link import BOUND, HELD, WAITING, Link
from moxi_comms.paths import comms_db, daemon_socket

from connector_kit import check, host_at, interface_3
from conftest import wait_until, write_config

_host = modules.load("connector", interface=1)
if not _host.ok:
    pytest.skip(f"the connector module is not installed: {_host.reason}",
                allow_module_level=True)
api = _host.api
ME = "claude-app"
CALL = "claude-call"
LISTED = '[connector]\nidentities = ["claude-call"]\n'
ONE_NAME = '[connector]\nring_chat = false\n'
QUIET = '[connector]\nidentities = ["claude-call"]\nring_chat = false\n'
SESSION = "session_" + "a1" * 12


class Ctx:
    """What the connector gives one call, recorded."""

    def __init__(self):
        self.after, self.fields = [], {}
        self.grant_id, self.grant_label, self.request_id = "g1", "phone", "r1"

    def after_answer(self, fn):
        self.after.append(fn)

    def tracks(self):
        pass

    def did(self, text, key=None):
        pass

    def log(self, **fields):
        bad = api.refused_field(fields)
        assert bad is None, bad
        self.fields.update(fields)

    async def answered(self, *, written=True):
        for fn in self.after:
            await fn(written)


def fast():
    return iter(lambda: 0.05, None)


def make_link(name, operator):
    return Link(name, operator=operator, backoff=fast, held_retry=0.2)


def built(host=None):
    comms, provider = connector.build(host or api, make_link=make_link)
    return comms, provider, {t.name: t for t in provider.tools}


async def call(comms, tools, name, args=None, *, written=True):
    ctx = Ctx()
    got = await tools[name].call(dict(args or {}), ctx)
    if not got.is_error:
        check(comms.tools, name, got)
    await ctx.answered(written=written)
    return got, ctx


def in_daemon(rig, name):
    """The ids the daemon handed `name`'s binding and has had acked."""
    b = rig.daemon.bindings.get(name)
    return set() if b is None else {str(i) for i in b.handled}


def post(rig, to, text="hi"):
    return str(rig.post_as("planner@proj-a", [to], text).id)


ARGS = {"agents": {}, "send": {"to": "planner@proj-a", "text": "hi"},
        "check_messages": {}, "send_and_wait": {"to": "planner@proj-a", "text": "ok?",
                                                "wait_s": 1}}


# --------------------------------------------------------------------------- the inputs

def test_every_tool_takes_an_optional_identifier_with_the_hosts_pattern():
    schemas = tools_mod.inputs(identifier=api.IDENTIFIER_PATTERN)
    for name in tools_mod.NAMES:
        prop = schemas[name]["properties"]["identifier"]
        assert prop == {"type": "string", "maxLength": 64, "pattern": api.IDENTIFIER_PATTERN,
                        "description": "the Moxi identifier you passed to startup"}
        assert "identifier" not in schemas[name].get("required", ())
        assert tools_mod.DESCRIPTIONS[name].endswith(tools_mod.IDENTIFIER_LINE)
    assert "pattern" not in tools_mod.inputs()["send"]["properties"]["identifier"]
    _comms, provider, _tools = built()
    assert all("identifier" in t.input_schema["properties"] for t in provider.tools)


# --------------------------------------------------------------------------- one name

def test_with_one_name_every_valid_identifier_or_none_acts_for_identity(rig):
    write_config(None, ONE_NAME)
    comms, provider, tools = built()

    async def go():
        await provider.start(dict(os.environ))
        try:
            assert wait_until(lambda: comms.link.bound)
            assert list(comms.links) == [ME] and list(comms.named) == [ME]
            said = []
            for identifier in (None, ME, "grok", CALL):
                args = {} if identifier is None else {"identifier": identifier}
                got, ctx = await call(comms, tools, "agents", args)
                said.append((got.is_error, ctx.fields.get("identity")))
            got, ctx = await call(comms, tools, "agents", {"identifier": "Not An Id"})
            assert got.is_error and got.refusal == "bad-input"
            assert "identity" not in ctx.fields
            return said
        finally:
            await provider.stop()

    assert asyncio.run(go()) == [(False, ME)] * 4
    assert provider.on_identified_session == comms.take_identified


# --------------------------------------------------------------------------- two names

def test_each_name_reads_only_its_own_mail_and_settles_on_its_own_binding(rig):
    rig.shim(name="planner", scope="proj-a", project="proj-a")
    write_config(None, QUIET)
    comms, provider, tools = built()

    async def go():
        await provider.start(dict(os.environ))
        try:
            assert wait_until(lambda: all(link.bound for link in comms.links.values()))
            to_app, to_call = post(rig, ME, "for the app"), post(rig, CALL, "for the call")
            assert wait_until(lambda: comms.links[CALL].pending()
                              and comms.links[ME].pending())
            got_call, ctx = await call(comms, tools, "check_messages", {"identifier": CALL})
            assert ctx.fields["identity"] == CALL
            assert [m["id"] for m in got_call.structured["messages"]] == [to_call]
            assert wait_until(lambda: to_call in in_daemon(rig, CALL))
            assert to_call not in in_daemon(rig, ME)
            got_app, ctx = await call(comms, tools, "check_messages", {"identifier": "grok"})
            assert ctx.fields["identity"] == ME
            assert [m["id"] for m in got_app.structured["messages"]] == [to_app]
            sent, _ = await call(comms, tools, "send", {**ARGS["send"], "identifier": CALL})
            assert not sent.is_error, sent.text
            return sent.structured["message_id"]
        finally:
            await provider.stop()

    mid = asyncio.run(go())
    assert rig.record.get_message(mid).author_id == CALL


PLANNER = "planner@proj-a"


def ask_as(rig, name, text="status?"):
    body = machine_line.compose([PLANNER], text, posture=machine_line.POSTURE_ONCE)
    return str(rig.record.post_as_identity(name, rig.names_channel, body).id)


def post_to(rig, names, text, *, reply_to=None, interrupt=False):
    body = machine_line.compose(list(names), text, reply_to=reply_to, interrupt=interrupt)
    return str(rig.record.post_as_identity(PLANNER, rig.names_channel, body).id)


def seed_front(rig):
    """For each name: a late reply to its own ask, its own urgent mail and an ordinary
    message; `claude-call` gets a second urgent one, so the two names' counts differ."""
    seeded = {}
    for name, urgent in ((ME, 1), (CALL, 2)):
        asked = ask_as(rig, name)
        seeded[name] = {
            "reply": post_to(rig, [name], f"the answer for {name}", reply_to=asked),
            "urgent": [post_to(rig, [name], f"look now, {name}", interrupt=True)
                       for _ in range(urgent)],
            "plain": post_to(rig, [name], f"ordinary for {name}")}
    return seeded


def front_ids(seeded, name):
    return {seeded[name]["reply"], *seeded[name]["urgent"]}


def all_ids(seeded, name):
    return front_ids(seeded, name) | {seeded[name]["plain"]}


def settled(comms, seeded):
    """Whether each name's binding holds all its seeded mail, handed."""
    for name in (ME, CALL):
        got = comms.links[name].unread({"brief": True})
        if {m["message_id"] for m in got["messages"]} != all_ids(seeded, name):
            return False
    return True


def shown_ids(value):
    """Every message id a tool's structured value carries."""
    ids = set()
    for key in ("front", "messages"):
        ids |= {str(m["id"]) for m in value.get(key) or ()}
    reply = value.get("reply")
    if reply:
        ids.add(str(reply["id"]))
    return ids


@pytest.mark.parametrize("first", [ME, CALL])
@pytest.mark.parametrize("tool", ["send", "send_and_wait", "check_messages"])
def test_each_names_front_mail_stays_its_own_whichever_name_calls_first(rig, tool, first):
    # A recipient that ran and stopped: a send to it waits for its next session, so
    # `send_and_wait` answers at once, with no reply to wait for.
    planner = rig.shim(name="planner", scope="proj-a", project="proj-a")
    assert wait_until(lambda: PLANNER in rig.daemon.bindings)
    planner.stop()
    assert wait_until(lambda: PLANNER not in rig.daemon.bindings)
    write_config(None, QUIET)
    comms, provider, tools = built()
    other = CALL if first == ME else ME

    async def go():
        await provider.start(dict(os.environ))
        try:
            assert wait_until(lambda: all(link.bound for link in comms.links.values()))
            seeded = seed_front(rig)
            assert wait_until(lambda: settled(comms, seeded))
            counted = {}
            for name in (ME, CALL):
                got, _ = await call(comms, tools, "agents", {"identifier": name})
                counted[name] = (got.structured["front"], got.structured["late_replies"],
                                 got.structured["urgent"])
            assert counted == {ME: (2, 1, 1), CALL: (3, 1, 2)}

            got, ctx = await call(comms, tools, tool, {**ARGS[tool], "identifier": first},
                                  written=False)
            assert not got.is_error, got.text
            assert ctx.fields["identity"] == first
            assert {str(m["id"]) for m in got.structured["front"]} == front_ids(seeded, first)
            assert not shown_ids(got.structured) & all_ids(seeded, other)
            theirs = comms.links[other].unread({"front": "only", "brief": True})
            assert {m["message_id"] for m in theirs["messages"]} == front_ids(seeded, other)
            assert theirs["front_total"] == len(front_ids(seeded, other))

            # The write failed: only the first name's front mail repeats.
            again, _ = await call(comms, tools, "check_messages", {"identifier": first})
            assert {str(m["id"]) for m in again.structured["front"]} == front_ids(seeded,
                                                                                 first)
            assert all(m["may_repeat"] for m in again.structured["front"])
            got, _ = await call(comms, tools, "check_messages", {"identifier": other})
            assert {str(m["id"]) for m in got.structured["front"]} == front_ids(seeded, other)
            assert not any(m["may_repeat"] for m in got.structured["front"])
            assert not shown_ids(got.structured) & all_ids(seeded, first)
        finally:
            await provider.stop()

    asyncio.run(go())


def test_mail_to_both_names_is_front_only_for_the_name_whose_ask_it_answers(rig):
    write_config(None, QUIET)
    comms, provider, tools = built()

    async def go():
        await provider.start(dict(os.environ))
        try:
            assert wait_until(lambda: all(link.bound for link in comms.links.values()))
            asked = ask_as(rig, ME)
            both = post_to(rig, [ME, CALL], "the answer, to both", reply_to=asked)

            def listed(name, **params):
                got = comms.links[name].unread({"brief": True, **params})
                return {m["message_id"]: m.get("kind") for m in got["messages"]}

            assert wait_until(lambda: both in listed(ME) and both in listed(CALL))
            assert listed(ME, front="only") == {both: "reply"}
            assert listed(CALL, front="only") == {}
            assert listed(CALL) == {both: None}

            got, _ = await call(comms, tools, "check_messages", {"identifier": ME})
            assert [str(m["id"]) for m in got.structured["front"]] == [both]
            assert listed(ME) == {}
            assert listed(CALL) == {both: None}
            got, _ = await call(comms, tools, "check_messages", {"identifier": CALL})
            assert got.structured["front"] == []
            assert [str(m["id"]) for m in got.structured["messages"]] == [both]
        finally:
            await provider.stop()

    asyncio.run(go())


def test_each_names_startup_line_counts_its_own_mail_and_front_mail(rig):
    write_config(None, QUIET)
    comms, provider, _tools = built()

    async def go():
        await provider.start(dict(os.environ))
        try:
            assert wait_until(lambda: all(link.bound for link in comms.links.values()))
            seeded = seed_front(rig)
            assert wait_until(lambda: settled(comms, seeded))
            return {i: comms.read_mail_for(i) for i in (ME, CALL, "grok")}
        finally:
            await provider.stop()

    got = asyncio.run(go())
    if got[ME].state == "off":
        pytest.skip("secrets can't redact here")
    assert got[ME].lines == (
        f"You are {ME} in comms. 3 messages wait, the oldest under a minute old, from "
        f"{PLANNER}.", "First on your next send or check_messages: 1 late reply and 1 "
        "urgent message.")
    assert got[ME].counts == {"waiting": 3, "front": 2}
    assert got[CALL].lines == (
        f"You are {CALL} in comms. 4 messages wait, the oldest under a minute old, from "
        f"{PLANNER}.", "First on your next send or check_messages: 1 late reply and 2 "
        "urgent messages.")
    assert got[CALL].counts == {"waiting": 4, "front": 3}
    assert got["grok"] == got[ME]


def test_both_names_are_standing_and_bound_as_connector_on_interface_6(rig):
    write_config(None, QUIET)
    comms, provider, _tools = built()

    async def go():
        await provider.start(dict(os.environ))
        try:
            assert wait_until(lambda: all(link.state == BOUND
                                          for link in comms.links.values()))
            assert {n: rig.daemon.bindings[n].adapter for n in (ME, CALL)} == {
                ME: "connector", CALL: "connector"}
            return {r.name: r.level for r in provider.status()}
        finally:
            await provider.stop()

    rows = asyncio.run(go())
    assert rows["identity"] == "ok" and rows[f"identity: {CALL}"] == "ok"
    assert "new chat addresses" not in rows
    db = directory.connect(comms_db(), read_only=True)
    try:
        assert directory.standing_row(db, CALL, "global") is not None
    finally:
        db.close()


def test_a_held_name_refuses_its_own_calls_and_leaves_the_other_working(rig):
    rig.shim(name="planner", scope="proj-a", project="proj-a")
    other = DaemonClient(daemon_socket()).connect()
    other.bind(name=CALL, global_=True, adapter="claude-shim")
    write_config(None, QUIET)
    comms, provider, tools = built()

    async def go():
        await provider.start(dict(os.environ))
        try:
            assert wait_until(lambda: comms.links[CALL].state == HELD and comms.link.bound)
            held, _ = await call(comms, tools, "send", {**ARGS["send"], "identifier": CALL})
            fine, _ = await call(comms, tools, "send", {**ARGS["send"], "identifier": ME})
            return held, fine
        finally:
            await provider.stop()

    try:
        held, fine = asyncio.run(go())
    finally:
        other.close()
    assert held.is_error and held.refusal == "name-held"
    assert not fine.is_error, fine.text


def test_a_start_after_a_stop_acts_only_for_the_names_listed_then(rig):
    write_config(None, LISTED)
    comms, provider, _tools = built()

    async def go():
        await provider.start(dict(os.environ))
        await provider.stop()
        assert list(comms.links) == list(comms.named) == [ME, CALL]
        write_config(None, ONE_NAME)
        await provider.start(dict(os.environ))
        try:
            assert list(comms.links) == list(comms.named) == [ME]
            assert wait_until(lambda: comms.link.bound)
            assert rig.daemon.bindings.get(CALL) is None
        finally:
            await provider.stop()

    asyncio.run(go())


def test_every_bound_name_gets_its_own_ringer_while_ringing_is_on(rig):
    write_config(None, LISTED)
    comms, provider, _tools = built()

    async def go():
        await provider.start(dict(os.environ))
        try:
            return {name: tools.ringer.identity for name, tools in comms.named.items()}
        finally:
            await provider.stop()

    assert asyncio.run(go()) == {ME: ME, CALL: CALL}
    assert all(tools.ringer is None for tools in comms.named.values())


# --------------------------------------------------------------------------- startup's parts

def test_on_interface_6_the_mail_section_is_keyed_and_reads_the_picked_names_line(rig):
    write_config(None, QUIET)
    comms, provider, _tools = built()
    assert provider.section.keyed is True
    assert api.section_problem(provider.section) is None

    async def go():
        await provider.start(dict(os.environ))
        try:
            assert wait_until(lambda: all(link.bound for link in comms.links.values()))
            post(rig, CALL, "for the call")
            assert wait_until(lambda: comms.links[CALL].pending())
            return {i: comms.read_mail_for(i) for i in (CALL, ME, "grok", "BAD!")}
        finally:
            await provider.stop()

    got = asyncio.run(go())
    if got[ME].state == "off":
        pytest.skip("secrets can't redact here")
    assert got[CALL].lines[0].startswith(f"You are {CALL} in comms. 1 message waits")
    assert got[CALL].counts == {"waiting": 1, "front": 0}
    assert got[ME].lines == (f"You are {ME} in comms. No mail waits.",)
    assert got["grok"].lines == got[ME].lines
    assert got["BAD!"].lines == (mail.NO_NAME,) and got["BAD!"].counts == {}


def test_with_one_name_every_identifier_reads_identitys_line(rig):
    write_config(None, ONE_NAME)
    comms, provider, _tools = built()
    assert provider.section.keyed is True

    async def go():
        await provider.start(dict(os.environ))
        try:
            assert wait_until(lambda: comms.link.bound)
            return [provider.section.read(i) for i in (ME, CALL, "grok")]
        finally:
            await provider.stop()

    got = asyncio.run(go())
    assert all(r == got[0] for r in got)
    assert got[0].state == "off" or got[0].lines[0].startswith(f"You are {ME} in comms.")


def test_the_identified_hand_off_records_the_picked_names_address(rig):
    write_config(None, LISTED)
    comms, provider, _tools = built()
    assert provider.on_identified_session == comms.take_identified
    other = "session_" + "b2" * 12

    async def go():
        await provider.start(dict(os.environ))
        try:
            assert wait_until(lambda: all(link.bound for link in comms.links.values()))
            refused = await asyncio.to_thread(comms.take_identified, "BAD!", SESSION)
            nothing = [address.read(name=n, names=(ME, CALL)) for n in (ME, CALL)]
            words = [await asyncio.to_thread(comms.take_identified, CALL, SESSION),
                     await asyncio.to_thread(comms.take_identified, "grok", other)]
            return refused, nothing, words
        finally:
            await provider.stop()

    refused, nothing, words = asyncio.run(go())
    assert refused is False and nothing == [None, None]
    assert words == ["not-tested", "not-tested"]
    assert address.read(name=CALL, names=(ME, CALL))["session"] == SESSION
    assert address.read(name=ME, names=(ME, CALL))["session"] == other


def test_the_identified_hand_off_answers_true_while_ringing_is_off(rig):
    write_config(None, QUIET)
    comms, provider, _tools = built()

    async def go():
        await provider.start(dict(os.environ))
        try:
            return await asyncio.to_thread(comms.take_identified, CALL, SESSION)
        finally:
            await provider.stop()

    assert asyncio.run(go()) is True
    assert address.read(name=CALL, names=(ME, CALL))["session"] == SESSION


def test_the_identified_hand_off_raises_before_start():
    comms, _provider, _tools = built()
    with pytest.raises(RuntimeError):
        comms.take_identified(ME, SESSION)


def test_on_an_older_host_names_listed_get_the_nameless_line_and_no_session_is_taken(rig):
    write_config(None, QUIET)
    comms, provider, _tools = built(interface_3(api))
    assert provider.on_chat_session is None
    assert provider.note is None
    assert provider.section.keyed is False

    async def go():
        await provider.start(dict(os.environ))
        try:
            assert wait_until(lambda: comms.link.bound)
            return provider.section.read(), comms.take_session(SESSION)
        finally:
            await provider.stop()

    reading, word = asyncio.run(go())
    assert reading.state == "off" or reading.lines == (mail.NAMELESS,)
    assert reading.counts == {}
    assert ME not in mail.NAMELESS and CALL not in mail.NAMELESS
    assert word is None
    assert address.read(name=ME, names=(ME, CALL)) is None


def test_the_fixed_lines_are_redacted_and_off_when_secrets_cant_redact():
    def plain():
        return (lambda text: text.replace("names", "[x]")), None

    got = mail.read_fixed(mail.NAMELESS, api.Reading, redact=plain)
    assert got.lines == (mail.NAMELESS.replace("names", "[x]"),) and got.counts == {}
    got = mail.read_fixed(mail.NO_NAME, api.Reading, redact=lambda: (None, "no secrets"))
    assert (got.state, got.why) == ("off", mail.OFF_WHY)
    got = mail.read_fixed(mail.NAMELESS, api.Reading,
                          redact=lambda: ((lambda text: mail.UNSCANNED), None))
    assert got.lines == () and got.unscanned == 1


def test_a_config_changed_after_the_build_records_nothing(rig):
    write_config(None, ONE_NAME)
    comms, provider, _tools = built()
    assert provider.on_chat_session == comms.take_session
    write_config(None, QUIET)

    async def go():
        await provider.start(dict(os.environ))
        try:
            return comms.take_session(SESSION)
        finally:
            await provider.stop()

    assert asyncio.run(go()) is None
    assert address.read(name=ME, names=(ME, CALL)) is None


def test_no_reply_line_from_the_host_while_names_are_listed(rig):
    write_config(None, QUIET)
    comms, provider, _tools = built()

    async def go():
        await provider.start(dict(os.environ))
        try:
            return comms.reply_line(None), [t.tells_wake for t in comms.named.values()]
        finally:
            await provider.stop()

    line, tells = asyncio.run(go())
    assert line is None and tells == [True, True]


# --------------------------------------------------------------------------- an older host

def test_on_an_older_host_only_identity_is_bound_and_the_others_wait(rig):
    write_config(None, LISTED)
    older = interface_3(api)
    assert connector.takes_sessions(older) and not connector.identifies(older)
    comms, provider, tools = built(older)

    async def go():
        await provider.start(dict(os.environ))
        try:
            assert wait_until(lambda: comms.link.bound)
            assert comms.links[CALL].state == WAITING
            assert list(comms.named) == [ME]
            assert comms.tools.ringer is not None and comms.tools.ringer.identity == ME
            answers = {}
            for name in tools_mod.NAMES:
                for identifier in (CALL, None, "grok", ME, "BAD!"):
                    args = dict(ARGS[name])
                    if identifier is not None:
                        args["identifier"] = identifier
                    got, ctx = await call(comms, tools, name, args)
                    answers[name, identifier] = (got.refusal if got.is_error else "ok",
                                                 ctx.fields.get("identity"))
            return answers, {r.name: (r.level, r.text) for r in provider.status()}
        finally:
            await provider.stop()

    answers, rows = asyncio.run(go())
    assert CALL not in rig.daemon.bindings
    for name in tools_mod.NAMES:
        assert answers[name, CALL] == ("needs-interface-6", None)
        for identifier in (None, "grok", ME, "BAD!"):
            assert answers[name, identifier][1] == ME, (name, identifier)
    level, text = rows[f"identity: {CALL}"]
    assert level == "warn" and "interface 6" in text and "waits" in text
    level, text = rows["new chat addresses"]
    assert level == "warn" and "interface 6" in text
    db = directory.connect(comms_db(), read_only=True)
    try:
        assert directory.standing_row(db, CALL, "global") is not None
    finally:
        db.close()


def test_on_an_older_host_the_listed_name_that_waits_unbound_is_held_too(rig):
    write_config(None, LISTED)
    comms, provider, _tools = built(interface_3(api))

    async def go():
        await provider.start(dict(os.environ))
        try:
            assert wait_until(lambda: comms.link.bound)
            assert comms.links[CALL].state == WAITING
            other = DaemonClient(daemon_socket()).connect()
            try:
                with pytest.raises(DaemonError) as caught:
                    other.bind(name=CALL, global_=True, adapter="claude-shim")
            finally:
                other.close()
            return caught.value, comms_api.identity_state(CALL)
        finally:
            await provider.stop()

    refused, state = asyncio.run(go())
    assert refused.code == wire.NAME_RESERVED
    assert str(refused) == name_holders.bind_refusal(CALL)
    assert CALL not in rig.daemon.bindings
    assert (state.state, state.module) == ("reserved", "connector")


def test_a_provisioned_connector_name_cant_be_registered_send_only(rig, capsys):
    from moxi import exit as moxi_exit

    write_config(None, LISTED)
    _comms, provider, _tools = built(interface_3(api))

    async def go():
        await provider.start(dict(os.environ))
        await provider.stop()

    asyncio.run(go())
    assert cli.main(["send-only", "add", CALL]) == moxi_exit.REFUSED
    assert "it is a standing identity" in capsys.readouterr().out


def test_the_older_hosts_refusal_says_why_and_that_nothing_was_done(rig):
    write_config(None, QUIET)
    comms, provider, tools = built(interface_3(api))

    async def go():
        await provider.start(dict(os.environ))
        try:
            return (await call(comms, tools, "check_messages", {"identifier": CALL}))[0]
        finally:
            await provider.stop()

    got = asyncio.run(go())
    assert got.text == connector.NEEDS_INTERFACE_6
    assert "Nothing was sent or read." in got.text


def test_on_an_older_host_names_listed_declare_no_session_hand_off(rig):
    write_config(None, QUIET)
    _comms, provider, _tools = built(interface_3(api))
    assert provider.on_chat_session is None


def test_a_tool_called_before_start_is_offline_whatever_its_identifier():
    _comms, _provider, tools = built()

    async def go():
        return [(await tools["agents"].call({"identifier": i}, Ctx())).refusal
                for i in (CALL, "BAD!")]

    assert asyncio.run(go()) == ["offline", "offline"]


# --------------------------------------------------------------------------- the sender's word

@pytest.mark.parametrize("listed", [True, False])
def test_a_send_names_each_listed_chat_mail_cant_wake(listed):
    from types import SimpleNamespace

    from moxi_comms import sending

    write_config(None, LISTED if listed else "[connector]\n")
    targets = [SimpleNamespace(label=CALL, adapter="connector"),
               SimpleNamespace(label="planner@proj-a", adapter="claude-shim")]
    got = sending._asleep(SimpleNamespace(env=dict(os.environ)), targets)
    assert got == ({CALL: sending.CHAT_ASLEEP} if listed else {})


# --------------------------------------------------------------------------- app names

GEMINI, GROK = "gemini-app", "grok-app"
SESSION_B = "session_" + "b2" * 12
_at_11 = modules.load("connector", interface=connector.IDENTITY_INTERFACE)
needs_11 = pytest.mark.skipif(not _at_11.ok, reason="the connector offers no interface 11")


class GrantCtx(Ctx):
    """`Ctx` for a call whose grant names `identity` (None: names none)."""

    def __init__(self, identity):
        super().__init__()
        self.grant_identity = identity


class Host:
    """comms' provider as the connector runs it: started on a loop that stays up in a
    thread of its own, each call made on that loop, each with its grant's identity."""

    def __init__(self, rig, link=make_link):
        self.comms, self.provider = connector.build(api, make_link=link, record=rig.record)
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self.loop.run_forever, daemon=True)
        self.thread.start()
        self.on(self.provider.start(dict(os.environ)))

    def on(self, coro):
        return asyncio.run_coroutine_threadsafe(coro, self.loop).result(30)

    def call(self, name, args=None, *, identity=None):
        tool = next(t for t in self.provider.tools if t.name == name)
        ctx = GrantCtx(identity)

        async def go():
            got = await tool.call(dict(args or {}), ctx)
            await ctx.answered()
            return got
        return self.on(go()), ctx

    def push(self, *ids):
        self.provider.on_identities(frozenset(ids))

    def bound(self):
        return [one.identity for one in self.comms.apps.all()]

    def rows(self):
        return {r.name: r for r in self.provider.status()}

    def close(self):
        self.on(self.provider.stop())
        self.loop.call_soon_threadsafe(self.loop.stop)
        self.thread.join(10)
        self.loop.close()


@pytest.fixture
def host(rig):
    write_config(None, ONE_NAME)
    got = Host(rig)
    assert wait_until(lambda: got.comms.link.bound)
    yield got
    got.close()


def test_the_name_set_is_the_configured_names_then_each_app_name(rig):
    assert APP_NAMES == ("chatgpt-app", GEMINI, GROK, "other-app")
    assert config.load().connector.name_set == (ME, *APP_NAMES)
    write_config(None, f'[connector]\nidentities = ["{GEMINI}", "{CALL}"]\n')
    assert config.load().connector.name_set == (ME, GEMINI, CALL, "chatgpt-app", GROK,
                                                "other-app")
    write_config(None, f'[connector]\nidentity = "{GROK}"\n')
    assert config.load().connector.name_set == (GROK, "chatgpt-app", GEMINI, "other-app")


def test_an_app_name_that_is_the_operators_is_left_out_and_refused(rig):
    write_config(None, f'[provision]\noperator = "{GEMINI}"\n[connector]\nring_chat = false\n')
    conf = config.load().connector
    assert GEMINI not in conf.name_set
    assert conf.left_out == ((GEMINI, "it is the operator's own name"),)
    host = Host(rig)
    try:
        assert host.comms.check_identity(GEMINI) == connector.NOT_ONE_OF_OURS.format(
            name=GEMINI)
        got, _ctx = host.call("agents", identity=GEMINI)
        assert got.is_error and got.refusal == "identity-refused"
        row = host.rows()[f"app name: {GEMINI}"]
        assert row.level == "warn" and "operator's own name" in row.text
    finally:
        host.close()


@needs_11
def test_on_interface_11_comms_acts_as_the_caller_and_checks_each_minted_name(rig):
    comms, provider, _tools = built()
    assert provider.identity == "caller"
    assert provider.on_identities == comms.on_identities
    assert provider.on_chat_session_as == comms.take_as
    assert provider.section.read_as == comms.read_as
    for name in (ME, *APP_NAMES):
        assert provider.check_identity(name) is None
    assert provider.check_identity("grok-bot") == (
        "grok-bot isn't one of comms' names here: list it in comms' [connector] "
        "identities, or use an app's own name (chatgpt-app, gemini-app, grok-app, "
        "other-app).")
    write_config(None, '[connector]\nidentities = ["grok-bot"]\n')
    assert connector.build(api, make_link=make_link)[1].check_identity("grok-bot") is None


@needs_11
@pytest.mark.parametrize("tool", sorted(ARGS))
def test_a_grant_that_names_an_app_name_acts_as_it_whatever_its_identifier(rig, host, tool):
    rig.shim(name="planner", scope="proj-a", project="proj-a")
    for identifier in (None, ME, "grok"):
        args = {**ARGS[tool], **({} if identifier is None else {"identifier": identifier})}
        got, ctx = host.call(tool, args, identity=GEMINI)
        assert not got.is_error, got.text
        assert ctx.fields.get("identity") == GEMINI
    got, ctx = host.call(tool, {**ARGS[tool], "identifier": "Not An Id"}, identity=GEMINI)
    assert got.is_error and got.refusal == "bad-input"
    assert host.bound() == [GEMINI]
    assert rig.daemon.bindings[GEMINI].adapter == "connector"


@needs_11
@pytest.mark.parametrize("tool", sorted(ARGS))
def test_a_grant_that_names_a_name_outside_the_set_is_refused_on_every_tool(rig, host,
                                                                             tool):
    got, ctx = host.call(tool, ARGS[tool], identity="grok-bot")
    assert got.is_error and got.refusal == "identity-refused"
    assert got.text == connector.NOT_IN_SET.format(name="grok-bot")
    assert "identity" not in ctx.fields
    assert host.bound() == [] and "grok-bot" not in rig.daemon.bindings
    host.push(None, "grok-bot")
    assert host.rows()["sign-in identity: grok-bot"].text == connector.NOT_IN_SET.format(
        name="grok-bot")


@needs_11
def test_a_grant_that_names_a_listed_name_uses_its_bound_tools(rig):
    rig.shim(name="planner", scope="proj-a", project="proj-a")
    write_config(None, QUIET)
    host = Host(rig)
    try:
        assert wait_until(lambda: all(link.bound for link in host.comms.links.values()))
        got, ctx = host.call("agents", {"identifier": ME}, identity=CALL)
        assert not got.is_error and ctx.fields["identity"] == CALL
        host.push(None, CALL)
        assert host.bound() == []
        got, ctx = host.call("agents", {"identifier": CALL})
        assert ctx.fields["identity"] == CALL
        got, ctx = host.call("agents", {"identifier": GEMINI})
        assert ctx.fields["identity"] == ME, "an app name isn't in the identifier's choice"
    finally:
        host.close()


@needs_11
def test_an_app_name_joins_at_the_push_and_leaves_when_no_grant_names_it(rig, host):
    host.push(None, GEMINI, GROK, "grok-bot")
    assert host.bound() == [GEMINI, GROK]
    assert wait_until(lambda: {GEMINI, GROK} <= set(rig.daemon.bindings))
    db = directory.connect(comms_db(), read_only=True)
    try:
        assert all(directory.standing_row(db, name, "global") is not None
                   for name in (GEMINI, GROK))
    finally:
        db.close()
    mid = post(rig, GEMINI, "for gemini")
    host.push(None, GROK)
    assert host.bound() == [GROK]
    assert wait_until(lambda: GEMINI not in rig.daemon.bindings)
    host.push(None, GEMINI)
    got, _ctx = host.call("check_messages", identity=GEMINI)
    assert [m["id"] for m in got.structured["messages"]] == [mid]


@needs_11
def test_a_call_before_the_push_binds_its_name_and_a_push_of_the_same_starts_no_other(rig):
    made = []

    def counting(name, operator):
        made.append(name)
        return make_link(name, operator)

    write_config(None, ONE_NAME)
    host = Host(rig, counting)
    try:
        got, _ctx = host.call("agents", identity=GEMINI)
        assert not got.is_error, got.text
        for _ in range(3):
            host.push(None, GEMINI)
        assert made == [ME, GEMINI] and host.bound() == [GEMINI]
    finally:
        host.close()


@needs_11
def test_calls_and_a_push_at_once_start_one_link(rig):
    made = []

    def slow(name, operator):
        made.append(name)
        time.sleep(0.05)
        return make_link(name, operator)

    write_config(None, ONE_NAME)
    host = Host(rig, slow)
    try:
        gate, got = threading.Barrier(5), []

        def take():
            gate.wait(10)
            got.append(host.comms.apps.take(GEMINI))

        def push():
            gate.wait(10)
            host.push(GEMINI)

        threads = [threading.Thread(target=take) for _ in range(4)]
        threads.append(threading.Thread(target=push))
        for t in threads:
            t.start()
        for t in threads:
            t.join(30)
        assert made == [ME, GEMINI] and len(got) == 4 and len({id(one) for one in got}) == 1
        assert wait_until(lambda: got[0].link.bound)
    finally:
        host.close()


@needs_11
def test_after_stop_no_app_name_is_bound_again(rig):
    write_config(None, ONE_NAME)
    host = Host(rig)
    host.push(GEMINI)
    host.close()
    assert wait_until(lambda: not {ME, GEMINI} & set(rig.daemon.bindings))
    host.push(GEMINI, GROK)
    assert host.comms.apps.take(GROK) is None
    assert GROK not in rig.daemon.bindings


@needs_11
def test_each_bound_app_name_has_its_own_ringer_while_ringing_is_on(rig):
    host = Host(rig)
    try:
        host.push(None, GEMINI)
        one = host.comms.apps.get(GEMINI)
        assert one.tools.ringer is not None and one.tools.ringer.identity == GEMINI
        assert one.tools.ringer.names == config.load().connector.name_set
        assert one.tools.tells_wake
    finally:
        host.close()
    write_config(None, ONE_NAME)
    host = Host(rig)
    try:
        host.push(None, GEMINI)
        assert host.comms.apps.get(GEMINI).tools.ringer is None
    finally:
        host.close()


@needs_11
def test_a_departing_names_ringer_stop_is_owned_until_it_ends_across_stop(rig, monkeypatch):
    monkeypatch.setattr(identities_mod, "RINGER_STOP_WAIT", 0.1)
    host = Host(rig)
    stopped = threading.Event()
    try:
        host.push(GEMINI)
        one = host.comms.apps.get(GEMINI)

        async def stuck():
            try:
                await asyncio.sleep(0.5)
            finally:
                stopped.set()

        one.tools.ringer.stop = stuck
        host.push()
        assert host.bound() == [] and not one.link.bound
    finally:
        host.close()
    assert stopped.is_set(), "the provider's stop waits for the departing ringer's stop"


@needs_11
def test_the_hand_off_by_grant_records_each_names_own_file(rig):
    names = config.load().connector.name_set
    before = address.dumps(address.with_session(None, ME, SESSION, 1_800_000_000.0))
    path = address.address_path(name=ME, names=names)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(before)
    write_config(None, ONE_NAME)
    host = Host(rig)
    try:
        assert host.provider.on_chat_session_as(SESSION_B, GEMINI) is True
        assert host.provider.on_chat_session_as(SESSION_B, "grok-bot") is False
        assert host.provider.on_identified_session("grok", SESSION) is True
    finally:
        host.close()
    gemini = address.address_path(name=GEMINI, names=names)
    assert gemini.name == f"{GEMINI}.json" and gemini.parent.name == "chat-addresses"
    assert address.read(name=GEMINI, names=names)["session"] == SESSION_B
    assert path.name == "chat-address.json"
    assert address.read(name=ME, names=names)["session"] == SESSION
    assert not address.address_path(name="grok-bot", names=("x", "grok-bot")).exists()


@needs_11
def test_an_untouched_install_keeps_its_address_file_byte_for_byte(rig):
    names = config.load().connector.name_set
    before = address.dumps(address.with_session(None, ME, SESSION, 1_800_000_000.0))
    path = address.address_path(name=ME, names=names)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(before)
    write_config(None, ONE_NAME)
    host = Host(rig)
    try:
        host.push(None)
        assert host.bound() == []
        host.call("agents")
    finally:
        host.close()
    assert path.read_bytes() == before
    assert not (path.parent / "chat-addresses").exists()


@needs_11
def test_the_mail_line_is_the_grants_names(rig, host):
    host.push(None, GEMINI)
    assert wait_until(lambda: host.comms.apps.get(GEMINI).link.bound)
    post(rig, GEMINI, "for gemini")
    assert wait_until(lambda: host.comms.apps.get(GEMINI).link.pending())
    read_as = host.provider.section.read_as
    gemini = read_as("grok", GEMINI)
    assert gemini.lines[0].startswith(f"You are {GEMINI} in comms.")
    assert gemini.counts["waiting"] == 1
    assert read_as("grok", "grok-bot").lines == (mail.NOT_OURS,)
    assert read_as("grok", None).lines == (f"You are {ME} in comms. No mail waits.",)
    assert read_as("BAD!", None).lines == (mail.NO_NAME,)


@needs_11
def test_status_rows_name_each_bound_app_name(rig, host):
    host.push(None, GEMINI)
    assert wait_until(lambda: host.comms.apps.get(GEMINI).link.bound)
    rows = host.rows()
    assert rows[f"identity: {GEMINI}"].level == "ok"
    assert f"chat address: {GEMINI}" in rows
    info = {"bindings": [{"qualified": GEMINI, "adapter": "connector", "handed": 0},
                         {"qualified": ME, "adapter": "connector", "handed": 0}],
            "waiting": {GEMINI: {"count": 2}}}
    got = mail_status.app_identities(info, frozenset(APP_NAMES))
    assert mail_status.app_lines(got) == [
        f"app identity {GEMINI}: bound through the connector, 2 unread"]


def test_a_sign_in_can_act_as_a_name_it_names_or_a_configured_one_when_it_names_none(rig):
    comms, _provider, _tools = built()
    comms.on_identities({None})
    assert not comms.is_live(ME)                       # no config read yet: none can
    write_config(None, QUIET)
    host = Host(rig)
    try:
        live, push = host.comms.is_live, host.comms.on_identities
        assert not any(live(name) for name in (ME, CALL, GEMINI))
        push({None})
        assert live(ME) and live(CALL) and not live(GEMINI)
        push({GEMINI})
        assert live(GEMINI) and not live(ME) and not live(CALL)
        push({CALL, GEMINI})
        assert live(CALL) and live(GEMINI) and not live(ME)
        push(set())
        assert not any(live(name) for name in (ME, CALL, GEMINI))
    finally:
        host.close()


@needs_11
def test_a_sign_in_going_live_rings_a_webhook_names_waiting_mail_at_once(rig, monkeypatch):
    from moxi_comms import wakes
    from moxi_comms.connector.ringer import Ringer

    from test_wakes import KEY, URL, FakeChain, Sender

    chain = FakeChain()
    wakes.set_route(ME, URL, KEY, chain=chain)
    monkeypatch.setattr(Ringer, "_route",
                        lambda self: wakes.route(self.identity, keys=True, chain=chain))
    write_config(None, "[connector]\n")
    host = Host(rig)
    try:
        assert wait_until(lambda: host.comms.link.bound)
        ringer = host.comms.named[ME].ringer
        sent, looks, real = Sender(), [], ringer.live
        ringer.sender, ringer.redaction = sent, lambda: (lambda text: text, None)

        def live():
            got = real()
            looks.append((bool(host.comms.link.pending()), got))
            return got

        ringer.live = live
        post(rig, ME, "for the bot")
        assert wait_until(lambda: (True, False) in looks)       # looked, and none was live
        assert sent.calls == []
        host.push(None)
        assert wait_until(lambda: sent.calls, timeout=10)
        [(url, key, _text)] = sent.calls
        assert (url, key) == (URL, KEY)
        woken = []
        ringer.wake = lambda: woken.append(True)
        host.push(None)
        assert woken == []                               # the same set wakes no ringer
        host.push()
        assert woken == [True]
    finally:
        host.close()


@pytest.mark.parametrize("top", [8, 9, 10])
def test_a_host_below_11_gets_no_identity_and_says_why(rig, monkeypatch, top):
    host_at(monkeypatch, top)
    loaded, interface = connector._load()
    assert interface == (9 if top >= 9 else 8)
    comms, provider = connector.build(make_link=make_link)
    assert not comms.declares
    assert provider.identity is None and provider.on_identities is None
    assert provider.check_identity is None and provider.on_chat_session_as is None
    assert provider.section.read_as is None
    assert connector.build(api, interface=top, make_link=make_link)[1].identity is None
    write_config(None, ONE_NAME)

    async def go():
        await provider.start(dict(os.environ))
        try:
            return {r.name: r for r in provider.status()}
        finally:
            await provider.stop()

    rows = asyncio.run(go())
    assert rows["sign-in identities"].text == connector.NO_INTERFACE_11


@needs_11
def test_a_host_at_11_is_loaded_at_11_and_older_fakes_stay_older():
    assert connector._load() == (api, connector.IDENTITY_INTERFACE)
    assert connector.build(api, make_link=make_link)[0].declares
    assert not connector.build(interface_3(api), make_link=make_link)[0].declares
