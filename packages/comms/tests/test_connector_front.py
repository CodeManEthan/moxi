"""Front mail, backlog clearing and restart-safe comms connector calls."""

from __future__ import annotations

import asyncio
import time

import pytest
from moxi import modules

from moxi_comms import machine_line
from moxi_comms.connector import tools as tools_mod
from moxi_comms.connector.link import Link

from connector_kit import check
from conftest import wait_until

_host = modules.load("connector", interface=1)
if not _host.ok:
    pytest.skip(f"the connector module is not installed: {_host.reason}",
                allow_module_level=True)
Result = _host.api.Result
ME = "claude-app"
PLANNER = "planner@proj-a"


class Ctx:
    def __init__(self):
        self.after = []
        self.fields = {}
        self.tracked = False
        self.effects = {}

    def after_answer(self, fn):
        self.after.append(fn)

    def tracks(self):
        self.tracked = True

    def did(self, text, key=None):
        self.effects[key if key is not None else object()] = text

    def log(self, **fields):
        self.fields.update(fields)

    async def answered(self, *, written=True):
        for fn in self.after:
            await fn(written)


def fast():
    return iter(lambda: 0.05, None)


def refusal_result(code, text, **fields):
    return Result(text, {"refusal": code, **fields, "message": text}, is_error=True,
                  refusal=code)


@pytest.fixture
def link(rig):
    got = Link(ME, backoff=fast, held_retry=0.2)
    got.start()
    assert wait_until(lambda: got.bound)
    yield got
    got.stop()


@pytest.fixture
def tools(rig, link):
    return tools_mod.Tools(link, result=Result, on_refused=refusal_result,
                           wait_default_s=2, wait_max=5, record=rig.record)


def post(rig, text, *, reply_to=None, interrupt=False, next_turn=False):
    body = machine_line.compose([ME], text, reply_to=reply_to,
                                interrupt=interrupt, next_turn=next_turn)
    return str(rig.record.post_as_identity(PLANNER, rig.names_channel, body).id)


def ask(rig, text="status?"):
    body = machine_line.compose([PLANNER], text, posture=machine_line.POSTURE_ONCE)
    return str(rig.record.post_as_identity(ME, rig.names_channel, body).id)


def call(tools, name, args=None, *, written=True):
    async def go():
        ctx = Ctx()
        got = await getattr(tools, name)(args or {}, ctx)
        check(tools, name, got)
        await ctx.answered(written=written)
        return got, ctx

    return asyncio.run(go())


def test_front_mail_precedes_the_newest_backlog_and_failed_write_repeats(
        rig, tools, link):
    plain = [post(rig, f"plain {n}") for n in range(3)]
    referent = ask(rig)
    reply = post(rig, "the answer", reply_to=referent)
    urgent = post(rig, "look now", interrupt=True)
    assert wait_until(lambda: len(link.pending()) == 5)

    got, _ = call(tools, "check_messages", {"limit": 1}, written=False)
    assert [m["id"] for m in got.structured["front"]] == [urgent, reply]
    assert got.structured["messages"][0]["id"] == plain[-1]
    assert got.text.startswith("Urgent from planner@proj-a")
    assert "Late reply from planner@proj-a" in got.text
    assert wait_until(lambda: len(link.pending()) == 5)

    rig.shim(name="planner", scope="proj-a", project="proj-a")
    got, _ = call(tools, "send", {"to": PLANNER, "text": "thanks"})
    assert {m["id"] for m in got.structured["front"]} == {reply, urgent}
    assert all(m["may_repeat"] for m in got.structured["front"])
    assert "may repeat" in got.text and got.text.rstrip().endswith("delivered now.")


def test_agents_counts_front_mail_without_taking_it(rig, tools, link):
    referent = ask(rig)
    reply = post(rig, "reply", reply_to=referent)
    urgent = post(rig, "urgent", interrupt=True)
    assert wait_until(lambda: len(link.pending()) == 2)

    got, ctx = call(tools, "agents")
    assert ctx.tracked
    assert got.structured["front"] == 2
    assert (got.structured["late_replies"], got.structured["urgent"]) == (1, 1)
    assert "1 late reply and 1 urgent message wait for you" in got.text
    assert {m["message_id"] for m in link.pending()} == {reply, urgent}


def test_clear_requires_the_written_bound_splits_large_digests_and_keeps_history(
        rig, tools, link):
    ids = [post(rig, f"old {n}") for n in range(700)]
    assert wait_until(lambda: int(link.unread({"limit": 0}).get("total") or 0) == 700)
    got, _ = call(tools, "check_messages", {"limit": 1})
    bound = got.structured["clear_upto"]
    assert bound == ids[-1]

    refused, _ = call(tools, "check_messages", {"clear_upto": str(int(bound) - 1)})
    assert refused.is_error and refused.refusal == "clear-bound"
    got, _ = call(tools, "check_messages", {"clear_upto": bound})
    assert got.structured["cleared"] == 699
    assert sum(got.structured["cleared_by"].values()) == 699
    assert got.structured["kept"] == 0
    assert "still in comms history" in got.text
    assert len(rig.record.history(rig.names_channel)) >= 700

    again, _ = call(tools, "check_messages", {"clear_upto": bound})
    assert again.is_error and again.refusal == "clear-bound"


def test_clear_keeps_old_urgent_mail_and_a_failed_answer_clears_nothing(
        rig, tools, link):
    urgent = post(rig, "old urgent", interrupt=True)
    ids = [post(rig, f"plain {n}") for n in range(3)]
    old_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 25 * 3600))
    rig.age_message(urgent, old_at)
    assert wait_until(lambda: len(link.pending()) == 4)
    first, _ = call(tools, "check_messages", {"limit": 1})
    bound = first.structured["clear_upto"]

    cleared, _ = call(tools, "check_messages", {"clear_upto": bound}, written=False)
    assert cleared.structured["cleared"] == 2
    assert cleared.structured["kept"] == 1
    assert wait_until(lambda: len(link.pending()) == 3)
    fresh, _ = call(tools, "check_messages", {"order": "oldest"})
    returned = {m["id"] for m in fresh.structured["messages"]}
    assert returned == {ids[0], ids[1], urgent}


def test_send_records_the_effect_for_a_restart(rig, tools):
    rig.shim(name="planner", scope="proj-a", project="proj-a")
    got, ctx = call(tools, "send", {"to": PLANNER, "text": "hello",
                                     "posture": "once"})
    assert not got.is_error and ctx.tracked
    assert f"msg {got.structured['message_id']} was sent to {PLANNER}" in ctx.effects["send"]
    assert "Don't send it again" in ctx.effects["send"]


def test_old_daemon_fallback_keeps_the_buffer_read_and_a_lower_bound(
        rig, tools, link, monkeypatch):
    ids = [post(rig, f"plain {n}") for n in range(3)]
    assert wait_until(lambda: len(link.pending()) == 3)
    monkeypatch.setattr(type(link), "has_unread", property(lambda _self: False))
    got, _ = call(tools, "check_messages", {"limit": 2})
    assert [m["id"] for m in got.structured["messages"]] == ids[:2]
    assert got.structured["order"] == "oldest"
    assert got.structured["more_waiting"] == 1
