"""comms' connector acting for several names: `[connector] identities`, the tools' optional
`identifier`, and what an older host does with names listed. Against a real daemon on the
rig, through the provider the host loads; nothing here starts the connector's listener."""

from __future__ import annotations

import asyncio
import os

import pytest
from moxi import modules

from moxi_comms import api as comms_api
from moxi_comms import chat_address as address
from moxi_comms import cli, connector, directory, machine_line, name_holders, wire
from moxi_comms.client import DaemonClient, DaemonError
from moxi_comms.connector import mail
from moxi_comms.connector import tools as tools_mod
from moxi_comms.connector.link import BOUND, HELD, WAITING, Link
from moxi_comms.paths import comms_db, daemon_socket

from connector_kit import check, interface_3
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
