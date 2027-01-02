"""The control socket's `status` reads the providers off the loop that serves the chats:
a slow `status()` holds no tool call, the read is bounded and names what it didn't read,
asks meanwhile share one read, and a provider's `status()` never runs twice at once."""

from __future__ import annotations

import asyncio
import json
import threading
import time

from kit import CLAUDE, TOKEN, Fake, Running, call, echo_tool, http, provider, wait_for

from moxi_connector import checks, doctor, instructions
from moxi_connector.origin import Origin
from moxi_connector.provider import Provider, StatusRow

ORIGIN = Origin("door.example.net")
#: How long the slow provider's `status()` holds unless the test lets it go first.
HOLD_S = 3.0
#: What a tool call may take while a status read runs: well under a second.
ANSWER_S = 0.5
#: Every field the status answer gives.
FIELDS = {"pid", "version", "url", "port_warning", "public_port", "port", "providers",
          "clashes", "withheld", "tools", "sections", "rows", "gates", "instructions",
          "unread"}


class Slow:
    """A provider's `status()` that holds until it is let go, at most `HOLD_S`, and
    counts its calls."""

    def __init__(self):
        self.entered = threading.Event()
        self.go = threading.Event()
        self.calls = 0

    def status(self):
        self.calls += 1
        self.entered.set()
        self.go.wait(HOLD_S)
        return [StatusRow("disk", "ok", "read at last")]


def slow_host(make_host, fake, slow):
    quick = provider(fake, echo_tool(fake))
    held = Provider(tools=(), start=_nothing, stop=_nothing, status=slow.status)
    return asyncio.run(make_host(providers={"demo": quick, "slow": held}))


async def _nothing(*_args):
    return None


def tool_call(port: int) -> dict:
    status, _, body = http(port, "POST", "/mcp",
                           body=json.dumps(call("echo", {"say": "hi"})).encode(),
                           headers={"User-Agent": CLAUDE, "Authorization": f"Bearer {TOKEN}",
                                    "Content-Type": "application/json",
                                    "Accept": "application/json, text/event-stream"})
    assert status == 200, body
    text = body.decode()
    if text.startswith("event:") or "\ndata:" in text or text.startswith("data:"):
        text = next(line[5:] for line in text.splitlines() if line.startswith("data:"))
    return json.loads(text)


def asked_in_thread(results: list, *, wait: float = 10.0) -> threading.Thread:
    def ask():
        results.append(checks.ask("status", wait=wait))

    thread = threading.Thread(target=ask, daemon=True)
    thread.start()
    return thread


def test_a_tool_call_is_answered_while_a_provider_status_takes_3_s(make_host, fake):
    slow = Slow()
    with Running(slow_host(make_host, fake, slow), ORIGIN) as d:
        d.daemon.control.status_wait_s = HOLD_S + 2
        answers: list = []
        asking = asked_in_thread(answers)
        assert slow.entered.wait(10), "the slow status never began"
        began = time.monotonic()
        got = tool_call(d.port)
        took = time.monotonic() - began
        slow.go.set()
        asking.join(10)
    assert got["result"]["structuredContent"] == {"said": "hi"}
    assert took < ANSWER_S, f"the tool call took {took:.2f} s while status read"
    [answer] = answers
    assert ["slow disk", "ok", "read at last"] in answer["rows"]
    assert answer["unread"] == []


def test_status_gives_every_field_it_gave_with_the_rows_in_their_order(make_host, fake):
    host = asyncio.run(make_host(providers={
        "alpha": provider(fake, rows=(("one", "ok", "first"), ("two", "nope", "second"))),
        "beta": Provider(tools=(), start=_nothing, stop=_nothing,
                         status=lambda: 1 / 0)}))
    with Running(host, ORIGIN):
        got = checks.ask("status")
        rows = [list(row) for row in host.registry.status_rows()]
    assert set(got) == FIELDS
    assert got["rows"][:3] == [["alpha one", "ok", "first"], ["alpha two", "fail", "second"],
                               ["beta", "fail", "its status failed: ZeroDivisionError"]]
    assert got["rows"] == rows
    assert got["instructions"] == instructions.status()
    assert got["unread"] == []


def test_a_provider_past_the_wait_is_named_unread_and_the_doctor_warns(
        make_host, fake, config_file):
    config_file("enabled = true\n")
    slow = Slow()
    with Running(slow_host(make_host, fake, slow), ORIGIN) as d:
        d.daemon.control.status_wait_s = 0.2
        began = time.monotonic()
        got = checks.ask("status")
        took = time.monotonic() - began
        rows = {row.name: row for row in doctor.rows()}
        slow.go.set()
    assert took < 0.2 + ANSWER_S
    assert got["unread"] == ["slow"]
    assert ["demo bound", "ok", "the fake is up"] in got["rows"]
    assert ["slow status", "warn", "not read: its status took longer than 0.2 s, so its own "
            "rows are left out of this answer"] in got["rows"]
    assert not any(name == "slow disk" for name, _, _ in got["rows"])
    assert rows["process"].state == "ok"
    assert rows["slow status"].state == "warn"
    assert rows["slow status"].detail.startswith("not read:")
    assert rows["demo bound"].state == "ok"


def test_asks_while_a_read_runs_share_its_answer(make_host, fake):
    slow = Slow()
    with Running(slow_host(make_host, fake, slow), ORIGIN) as d:
        d.daemon.control.status_wait_s = HOLD_S + 2
        control = d.daemon.control
        served = control.methods["status"]
        asks: list = []
        arrived = threading.Event()

        async def counted(peer, params):
            asks.append(peer)
            if len(asks) == 2:
                arrived.set()
            return await served(peer, params)

        control.methods["status"] = counted
        answers: list = []
        first = asked_in_thread(answers)
        assert slow.entered.wait(10), "the slow status never began"
        second = asked_in_thread(answers)
        assert arrived.wait(10), "the second ask never reached the server"
        slow.go.set()
        first.join(10)
        second.join(10)
    assert len(answers) == 2 and answers[0] == answers[1]
    assert slow.calls == 1


def test_a_status_still_running_is_not_started_again(make_host, fake):
    slow = Slow()
    with Running(slow_host(make_host, fake, slow), ORIGIN) as d:
        d.daemon.control.status_wait_s = 0.1
        first = checks.ask("status")
        second = checks.ask("status")
        assert slow.calls == 1
        slow.go.set()
        # Once the held call has ended, the next read calls it again.
        runs = d.daemon.host.registry._status_runs
        wait_for(lambda: not runs.running())
        d.daemon.control.status_wait_s = 5
        third = checks.ask("status")
    assert first["unread"] == second["unread"] == ["slow"]
    assert third["unread"] == [] and slow.calls == 2
    assert ["slow disk", "ok", "read at last"] in third["rows"]


def test_instruction_targets_past_the_wait_are_named_unread(make_host, monkeypatch):
    go = threading.Event()

    def held():
        go.wait(HOLD_S)
        return []

    monkeypatch.setattr(instructions, "status", held)
    with Running(asyncio.run(make_host(providers={"demo": provider(Fake())})), ORIGIN) as d:
        d.daemon.control.status_wait_s = 0.1
        got = checks.ask("status")
        go.set()
    assert got["instructions"] is None and got["unread"] == ["instructions"]
    assert ["demo bound", "ok", "the fake is up"] in got["rows"]
