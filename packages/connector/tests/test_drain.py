"""Stopping the connector drains calls and answers every cut call with what it did."""

from __future__ import annotations

import asyncio
import time
from types import SimpleNamespace

import pytest
from kit import Fake, bearer, call, echo_tool, provider, request

from moxi_connector.app import Call, _restarting
from moxi_connector.provider import Result, Tool


def run(coro):
    return asyncio.run(coro)


def result(answer):
    return answer.json()["result"]


def test_a_call_that_finishes_during_the_drain_answers_as_usual(front, fake):
    began = asyncio.Event()
    finish = asyncio.Event()

    async def nearly_done(args, ctx):
        ctx.after_answer(fake.written.append)
        began.set()
        await finish.wait()
        return Result("finished")

    async def main():
        f = await front(providers={"demo": provider(
            fake, Tool("nearly_done", "x", {}, nearly_done))})
        pending = asyncio.create_task(request(
            f, "POST", "/mcp", call("nearly_done"), headers=bearer()))
        await began.wait()
        draining = asyncio.create_task(f.drain(0.2, 0.05))
        finish.set()
        await draining
        got = result(await pending)
        assert not got["isError"] and got["content"][0]["text"] == "finished"
        assert fake.written == [True]
        await f.close()

    run(main())


def test_a_call_cut_after_the_drain_reports_what_it_did_and_settles_false(front, fake):
    began = asyncio.Event()

    async def sent(args, ctx):
        ctx.after_answer(fake.written.append)
        ctx.tracks()
        ctx.did("A send to planner had started.", key="send")
        ctx.did("msg 42 was sent to planner. Don't send it again.", key="send")
        began.set()
        await asyncio.Event().wait()

    async def main():
        f = await front(providers={"demo": provider(fake, Tool("sent", "x", {}, sent))})
        pending = asyncio.create_task(request(
            f, "POST", "/mcp", call("sent"), headers=bearer()))
        await began.wait()
        await f.drain(0.01, 0.05)
        got = result(await asyncio.wait_for(pending, 0.5))
        text = got["content"][0]["text"]
        assert got["isError"] and got["structuredContent"]["refusal"] == "restarting"
        assert text.endswith("- msg 42 was sent to planner. Don't send it again.")
        assert "call again" not in text
        assert fake.written == [False]
        await f.close()

    run(main())


def test_a_call_arriving_during_the_drain_is_refused_before_its_tool_runs(front, fake):
    async def main():
        f = await front()
        await f.drain(0.0, 0.0)
        got = result(await request(f, "POST", "/mcp", call("echo"), headers=bearer()))
        assert got["isError"]
        assert got["content"][0]["text"] == (
            "Moxi's connector is restarting. Nothing was done; call again in a few "
            "seconds.")
        assert fake.calls == []
        await f.close()

    run(main())


def test_a_tool_that_ignores_its_cancel_still_gets_a_restart_answer(front, fake):
    began = asyncio.Event()
    release = asyncio.Event()
    ended = asyncio.Event()

    async def stubborn(args, ctx):
        ctx.after_answer(fake.written.append)
        began.set()
        while not release.is_set():
            try:
                await release.wait()
            except asyncio.CancelledError:
                continue
        ended.set()
        return Result("too late")

    async def main():
        f = await front(providers={"demo": provider(
            fake, Tool("stubborn", "x", {}, stubborn))})
        pending = asyncio.create_task(request(
            f, "POST", "/mcp", call("stubborn"), headers=bearer()))
        await began.wait()
        started = time.monotonic()
        await f.drain(0.01, 0.05)
        got = result(await asyncio.wait_for(pending, 0.5))
        assert time.monotonic() - started < 0.5
        assert got["isError"] and "may have done part" in got["content"][0]["text"]
        assert fake.written == [False]
        release.set()
        await asyncio.wait_for(ended.wait(), 0.5)
        await f.close()

    run(main())


@pytest.mark.parametrize(
    ("tracked", "read_only", "lines", "present", "absent"),
    [
        (True, False, ["msg 9 was sent"], "It had already", "call again"),
        (True, False, [], "Nothing was done; call again.", "may have done part"),
        (False, True, [], "Nothing was done; call again.", "may have done part"),
        (False, False, [], "may have done part", "Nothing was done"),
    ],
)
def test_a_cut_calls_text_follows_its_activity_and_read_only_hint(
        tracked, read_only, lines, present, absent):
    call_obj = Call("0123456789ab", "POST", "mcp", 0.0, read_only=read_only)
    if tracked:
        call_obj.ctx().tracks()
    for line in lines:
        call_obj.ctx().did(line)

    text = _restarting(call_obj).text
    assert present in text and absent not in text


def test_the_daemon_drains_before_it_stops_the_listener():
    from moxi_connector.daemon import CUT_WAIT_S, DRAIN_S, Daemon
    from moxi_connector.server import STOP_WAIT

    order = []

    class Front:
        async def drain(self, wait_s, cut_wait_s):
            order.append(("drain", wait_s, cut_wait_s))

        async def close(self):
            order.append("front")

    class Part:
        def __init__(self, name):
            self.name = name

        async def stop(self):
            order.append(self.name)

    class SignIn:
        async def stopping(self, *, switch_on):
            order.append(("signin", switch_on))

    host = SimpleNamespace(
        registry=Part("registry"),
        signin=SignIn(),
        calllog=SimpleNamespace(close=lambda: order.append("calllog")),
    )
    daemon = Daemon(None, host, read_origin=lambda: None, switch=lambda: True)
    daemon.front = Front()
    daemon.endpoint = Part("endpoint")
    daemon.control = Part("control")

    run(daemon.stop())

    assert order[:2] == [("drain", DRAIN_S, CUT_WAIT_S), "endpoint"]
    assert DRAIN_S + CUT_WAIT_S + STOP_WAIT == 15
