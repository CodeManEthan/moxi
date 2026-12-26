"""The ring against a real daemon on the rig: the connector identity's real binding
(`Link`) and comms' real tools (`Tools`), with the ringer's steps driven on a fake clock.
`claude` is a fake runner, or a stub command on disk written per OS (`test_ring`); no test
runs the real `claude`."""

from __future__ import annotations

import asyncio
import json
import os
import random
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from connector_kit import check
from conftest import reply_wait_s, wait_until, write_config
from moxi import modules

from moxi_comms import chat_address as address
from moxi_comms import connector, ring
from moxi_comms import machine_line
from moxi_comms.client import DaemonOffline
from moxi_comms.connector import tools as tools_mod
from moxi_comms.connector.link import Link
from moxi_comms.connector.ringer import Ringer

from test_ring import ends, stub_claude

_host = modules.load("connector", interface=1)
if not _host.ok:
    pytest.skip(f"the connector module is not installed: {_host.reason}",
                allow_module_level=True)
Result = _host.api.Result
_host8 = modules.load("connector", interface=8)
needs_8 = pytest.mark.skipif(
    not _host8.ok, reason=f"the connector module with interface 8 is not installed: "
                          f"{_host8.reason}")

ME = "claude-app"
OTHER = "claude-call"
#: The names the ringer and the calls here act for: `ME` first, so its file is
#: `chat-address.json`.
NAMES = (ME, OTHER)
T0 = 1_800_000_000.0
A = "session_" + "a1" * 12
B = "session_" + "b2" * 12
CLAUDE = "/fake/bin/claude"


# --------------------------------------------------------------------------- the rig

def read(name=ME):
    return address.read(name=name, names=NAMES)


def update(fn, name=ME):
    return address.update(fn, name=name, names=NAMES)


def record(name, session, **kw):
    address.record_session(name, session, names=NAMES, **kw)


class Ctx:
    """What the connector gives one call: `after_answer` and `log`."""

    def __init__(self):
        self.after, self.fields = [], {}

    def after_answer(self, fn):
        self.after.append(fn)

    def log(self, **fields):
        self.fields.update(fields)

    async def answered(self, *, written=True):
        for fn in self.after:
            await fn(written)


class Runner:
    """A fake `run_claude`: records each call and answers `answer` (a dict is the CLI's
    JSON answer; an exception is raised). With `hold`, it waits for `release` first, so
    a test can act while `claude` runs."""

    def __init__(self, answer=None, *, hold=False):
        self.answer = {"ok": True} if answer is None else answer
        self.calls: list[tuple[str, str, str]] = []
        self.started = threading.Event()
        self.release = threading.Event()
        if not hold:
            self.release.set()

    def __call__(self, claude, session, text, *, env=None, child_env=None):
        self.calls.append((claude, session, text))
        self.started.set()
        self.release.wait(30)
        if isinstance(self.answer, BaseException):
            raise self.answer
        return subprocess.CompletedProcess([claude], 0, json.dumps(self.answer), "")


class Clock:
    def __init__(self, t=T0):
        self.t = t

    def __call__(self):
        return self.t


def fast():
    return iter(lambda: 0.05, None)


@pytest.fixture
def link(rig):
    got = Link(ME, backoff=fast, held_retry=0.2)
    got.start()
    assert wait_until(lambda: got.bound)
    yield got
    got.stop()


def ringing(rig, link, answer=None, *, hold=False, clock=None, tool_wait_s=5):
    """Real tools over the rig's link, with a ringer on a fake clock and a fake runner,
    and an address recorded an hour before the clock."""
    tools = tools_mod.Tools(link, result=Result, on_refused=Result.refused,
                            wait_default_s=2, wait_max=tool_wait_s, record=rig.record)
    runner = Runner(answer, hold=hold)
    clock = clock or Clock()
    tools.ringer = Ringer(tools, identity=ME, names=NAMES, clock=clock, run=runner,
                          redaction=lambda: (lambda text: text, None),
                          resolver=lambda setting: CLAUDE)
    if read() is None:
        record(ME, A, clock=lambda: clock.t - 3600)
    return SimpleNamespace(tools=tools, ringer=tools.ringer, run=runner, clock=clock)


def run(coro):
    return asyncio.run(coro)


def once(r):
    return run(r.ringer.once())


def post(rig, text="hi", *, author="planner@proj-a", reply_to=None, to=(ME,)):
    return str(rig.post_as(author, list(to), text, reply_to=reply_to).id)


def call(tools, name, args=None, *, written=True):
    async def go():
        ctx = Ctx()
        got = await getattr(tools, name)(args or {}, ctx)
        check(tools, name, got)
        await ctx.answered(written=written)
        return got
    return run(go())


def pending_ids(link):
    return [str(p["message_id"]) for p in link.pending()]


def states():
    return {m: e["state"] for m, e in ring.view(read())["messages"].items()}


def carried(r):
    return {mid for _c, _s, text in r.run.calls for mid in ends(text)}


def sent_id(rig):
    return wait_until(lambda: next((str(m.id) for m in reversed(
        rig.record.history(rig.names_channel)) if m.author_id == ME), None))


# --------------------------------------------------------------------------- the failure table

@pytest.mark.parametrize("answer, read", [
    ({"ok": True}, True),
    ({"ok": False, "error": "Session not found: x"}, False),
    ({"ok": False, "error": "not signed in"}, False),
    (subprocess.TimeoutExpired("claude", 30), False),
    ({"neither": 1}, False),
    (RuntimeError("boom"), False),
    (PermissionError("not executable"), False),
], ids=["accepted", "not-found", "refused", "timeout", "no-answer", "raised", "abort"])
def test_each_row_settles_on_the_daemon_as_its_class_says(rig, link, answer, read):
    """Accepted: the carried messages are read, and check_messages doesn't return them.
    Every other row: they are unread again, and check_messages returns them."""
    r = ringing(rig, link, answer)
    ids = [post(rig, f"m{i}") for i in range(2)]
    assert wait_until(lambda: pending_ids(link) == ids)
    rig.clock.advance(5)
    once(r)
    assert len(r.run.calls) == 1 and ends(r.run.calls[0][2]) == ids
    if read:
        got = call(r.tools, "check_messages")
        assert got.structured["messages"] == [] and got.structured["more_waiting"] == 0
        assert ME not in rig.daemon.queue or not rig.daemon.queue[ME]
    else:
        assert wait_until(lambda: pending_ids(link) == ids)
        got = call(r.tools, "check_messages")
        assert [m["id"] for m in got.structured["messages"]] == list(reversed(ids))
        assert all(m["may_repeat"] for m in got.structured["messages"])
        assert "may repeat" in got.text


def test_random_interleavings_leave_each_message_shown_or_owed(
        rig, link):
    planner(rig)
    r = ringing(rig, link)
    ids = []
    for n in range(18):
        body = machine_line.compose([ME], f"urgent {n}", interrupt=True)
        ids.append(str(rig.record.post_as_identity(
            "planner@proj-a", rig.names_channel, body).id))
    assert wait_until(lambda: int(link.unread({"limit": 0})["total"]) == len(ids))

    rng = random.Random(41)
    actions = ["check_messages", "send", "send_and_wait", "ring"] * 3
    actions.extend(rng.choice(actions) for _ in range(12))
    rng.shuffle(actions)
    new_carries = {mid: 0 for mid in ids}
    confirmed = set()

    def note(messages, *, written):
        for message in messages:
            mid = str(message["id"])
            if mid not in new_carries:
                continue
            if not message["may_repeat"]:
                new_carries[mid] += 1
            if written:
                confirmed.add(mid)

    for action in actions:
        if action == "ring":
            before = {str(message["message_id"]): bool(message.get("may_repeat"))
                      for message in link.unread(
                          {"order": "newest", "front": "only"}).get("messages") or ()}
            previous = len(r.run.calls)
            r.clock.t += 600
            once(r)
            if len(r.run.calls) == previous:
                continue
            rung = ends(r.run.calls[-1][2])
            for mid in rung:
                if mid in new_carries and not before.get(mid, False):
                    new_carries[mid] += 1
                confirmed.add(mid)
            continue

        outcome = rng.choice(("written", "failed", "hung-up"))
        args = {
            "check_messages": {"limit": rng.randint(1, 5)},
            "send": {"to": "planner@proj-a", "text": "property send"},
            "send_and_wait": {
                "to": "main@proj-b", "text": "property wait", "wait_s": 1},
        }[action]

        async def invoke():
            ctx = Ctx()
            got = await getattr(r.tools, action)(args, ctx)
            check(r.tools, action, got)
            if outcome != "hung-up":
                await ctx.answered(written=outcome == "written")
            return got

        got = run(invoke())
        carried_messages = [*(got.structured.get("front") or ()),
                            *(got.structured.get("messages") or ())]
        note(carried_messages, written=outcome == "written")
        if outcome == "hung-up" and carried_messages:
            link.stop()
            link.start()
            assert wait_until(lambda: link.bound)

    owed = {str(message["message_id"]) for message in link.unread(
        {"order": "newest", "limit": 100}).get("messages") or ()}
    assert set(ids) <= confirmed | owed
    assert not confirmed & owed
    assert max(new_carries.values()) <= 1


# --------------------------------------------------------------------------- check_messages

def test_check_messages_during_a_ring_doesnt_return_its_messages_and_counts_them(rig, link):
    r = ringing(rig, link, hold=True)
    short = [post(rig, f"m{i}") for i in range(2)]
    long = post(rig, "y" * 1600)                      # past the body cap: only counted
    assert wait_until(lambda: len(link.pending()) == 3)

    async def go():
        task = asyncio.ensure_future(r.ringer.once())
        assert await asyncio.to_thread(r.run.started.wait, 10)
        ctx = Ctx()
        got = await r.tools.check_messages({}, ctx)
        check(r.tools, "check_messages", got)
        await ctx.answered(written=True)
        r.run.release.set()
        await task
        return got

    got = run(go())
    assert [m["id"] for m in got.structured["messages"]] == [long]
    assert got.structured["more_waiting"] == 2
    assert ends(r.run.calls[0][2]) == short
    assert call(r.tools, "check_messages").structured["messages"] == []


def test_a_check_messages_whose_settle_fails_writes_its_ids_done(rig, link, monkeypatch):
    """The chat had the answer, and the daemon puts the rows back: check_messages returns
    them again, and no ring carries them."""
    r = ringing(rig, link)
    ids = [post(rig, f"m{i}") for i in range(2)]
    assert wait_until(lambda: pending_ids(link) == ids)
    real = link.settle

    def down(digest, *, handled):
        raise DaemonOffline("the daemon went away")

    monkeypatch.setattr(link, "settle", down)
    got = call(r.tools, "check_messages")
    assert [m["id"] for m in got.structured["messages"]] == list(reversed(ids))
    assert states() == {i: "done" for i in ids}
    monkeypatch.setattr(link, "settle", real)
    link.stop()                                       # the binding's close: unread again
    link.start()
    assert wait_until(lambda: link.bound and pending_ids(link) == ids)
    assert once(r) is None and r.run.calls == []
    got = call(r.tools, "check_messages")
    assert [m["id"] for m in got.structured["messages"]] == list(reversed(ids))


# --------------------------------------------------------------------------- send_and_wait

def planner(rig):
    return rig.shim(name="planner", scope="proj-a", project="proj-a")


async def stopped(ringer):
    await asyncio.sleep(0.3)                          # its look after the last wait ends
    await ringer.stop()


def test_no_ring_is_claimed_while_send_and_wait_runs_and_its_reply_never_rings(rig, link):
    shim = planner(rig)
    wait_s = reply_wait_s(2)  # the sent id, then the shim queue
    r = ringing(rig, link, tool_wait_s=wait_s)

    def reply():
        mid = sent_id(rig)
        assert wait_until(lambda: any(p["message_id"] == mid for p in shim.queue))
        post(rig, "yes", reply_to=mid)

    async def go():
        r.ringer.start()
        ctx = Ctx()
        task = asyncio.ensure_future(r.tools.send_and_wait(
            {"to": "planner@proj-a", "text": "ok?", "wait_s": wait_s}, ctx))
        await asyncio.to_thread(reply)
        got = await task
        check(r.tools, "send_and_wait", got)
        await ctx.answered(written=True)
        await stopped(r.ringer)
        return got

    got = run(go())
    assert got.structured["outcome"] == "replied" and got.structured["reply"]["text"] == "yes"
    assert r.run.calls == [] and ring.view(read())["seq"] == 0
    r.clock.t += 600
    assert once(r) is None and r.run.calls == []


def test_a_reply_after_the_call_gave_up_is_rung_once(rig, link):
    planner(rig)
    r = ringing(rig, link)

    async def go():
        r.ringer.start()
        got = await r.tools.send_and_wait({"to": "planner@proj-a", "text": "ok?",
                                           "wait_s": 1}, Ctx())
        check(r.tools, "send_and_wait", got)
        late = await asyncio.to_thread(post, rig, "late", reply_to=got.structured[
            "message_id"])
        assert await asyncio.to_thread(wait_until, lambda: r.run.calls)
        await stopped(r.ringer)
        return got, late

    got, late = run(go())
    assert got.structured["outcome"] == "no-reply"
    assert len(r.run.calls) == 1 and ends(r.run.calls[0][2]) == [late]
    r.clock.t += 600
    assert once(r) is None and len(r.run.calls) == 1
    assert call(r.tools, "check_messages").structured["messages"] == []


def test_a_reply_read_from_overflow_is_settled_and_never_rung(rig, link):
    """The window is full of other mail, so the reply lands in overflow. The wait takes
    it through `unread`, settles it shown and keeps it out of rings after a restart."""
    shim = planner(rig)
    for i in range(64):
        post(rig, f"other {i}")
    assert wait_until(lambda: len(link.pending()) == 64)
    wait_s = reply_wait_s(2)  # the sent id, then the shim queue
    r = ringing(rig, link, tool_wait_s=wait_s)

    def reply():
        mid = sent_id(rig)
        assert wait_until(lambda: any(p["message_id"] == mid for p in shim.queue))
        post(rig, "found", reply_to=mid)

    async def go():
        ctx = Ctx()
        task = asyncio.ensure_future(r.tools.send_and_wait(
            {"to": "planner@proj-a", "text": "ok?", "wait_s": wait_s}, ctx))
        await asyncio.to_thread(reply)
        got = await task
        check(r.tools, "send_and_wait", got)
        await ctx.answered(written=True)
        return got

    got = run(go())
    reply_id = got.structured["reply"]["id"]
    reply_read = link.unread({"reply_to": got.structured["message_id"],
                              "author": "planner@proj-a"})
    assert got.structured["reply"]["text"] == "found"
    assert reply_read["reply_state"] == "shown" and reply_read["messages"] == []
    assert reply_id not in pending_ids(link)
    for _ in range(4):                                 # ring the full window out
        r.clock.t += 600
        once(r)
    assert reply_id not in carried(r)
    r.clock.t += 600
    once(r)
    assert reply_id not in carried(r)
    restarted = ringing(rig, link, clock=Clock(r.clock.t + 600))
    once(restarted)
    assert reply_id not in carried(restarted) and reply_id not in pending_ids(link)


# --------------------------------------------------------------------------- startup during a ring

@needs_8
def test_an_id_is_recorded_within_1_s_while_claude_sleeps_in_a_ring(rig, link, tmp_path,
                                                                    monkeypatch):
    """startup waits at most 1 s for comms to take the chat's id; a ring in flight, with
    `claude` asleep, never holds it up."""
    monkeypatch.setattr(ring, "RING_TIMEOUT_S", 4)
    claude = stub_claude(tmp_path / "bin", sleep=20)
    r = ringing(rig, link)
    r.ringer.run = ring.run_claude
    r.ringer.resolver = lambda setting: claude
    post(rig, "m1")
    assert wait_until(lambda: link.pending())

    async def go():
        task = asyncio.ensure_future(r.ringer.once())
        assert await asyncio.to_thread(wait_until,
                                       lambda: (tmp_path / "bin" / "call.json").exists())
        assert ring.view(read())["attempt"] is not None
        started = time.monotonic()
        await asyncio.to_thread(record, ME, B)
        took = time.monotonic() - started
        await task
        return took

    took = run(go())
    assert took < 1.0
    doc = ring.view(read())
    assert doc["session"] == B and doc["attempt"] is None
    assert r.ringer.last.cls == "unknown"


# --------------------------------------------------------------------------- ring_chat

#: The gap `ring_chat_elsewhere`'s process rings by, in seconds: a minute, so that a slow
#: start of that process never uses up the real gap of ten seconds.
ELSEWHERE_GAP_S = 60
RING_CHAT = f"""import json, sys
from moxi_comms import ring
from moxi_comms.api import ring_chat
ring.RING_GAP_S = {ELSEWHERE_GAP_S}
got = ring_chat(by="memory", what="recall found new pieces")
print(json.dumps({{"state": got.state, "wait_s": got.wait_s, "why": got.why}}))
"""


def ring_chat_elsewhere(bin_dir: Path) -> dict:
    """`moxi_comms.api.ring_chat` in a second process, with the stub `claude` first on
    its PATH."""
    env = dict(os.environ)
    env["PATH"] = str(bin_dir) + os.pathsep + env.get("PATH", "")
    done = subprocess.run([sys.executable, "-c", RING_CHAT], capture_output=True,
                          text=True, env=env, timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout.strip().splitlines()[-1])


def test_ring_chat_from_a_second_process_shares_the_open_attempt_and_the_gap(tmp_path):
    bin_dir = tmp_path / "bin"
    stub_claude(bin_dir)
    now = time.time()
    record(ME, A, clock=lambda: now - 3600)
    update(lambda old: (lambda d: (ring.claim(d, identity=ME, session=A, ids=["7"],
                                                      now=now), d)[1])(ring.view(old)))
    got = ring_chat_elsewhere(bin_dir)
    assert got["state"] == "too-soon" and 0 < got["wait_s"] <= ring.RING_OPEN_MAX_S
    assert not (bin_dir / "call.json").exists()
    update(lambda old: {**old, "attempt": None,
                                "last_at": address.stamp(time.time() - 10)})
    got = ring_chat_elsewhere(bin_dir)           # the gap counts from last_at, not now
    assert got["state"] == "too-soon" and 0 < got["wait_s"] <= ELSEWHERE_GAP_S - 9
    update(lambda old: {**old, "last_at": address.stamp(time.time() - 120)})
    got = ring_chat_elsewhere(bin_dir)
    assert got["state"] == "rung", got
    call_json = json.loads((bin_dir / "call.json").read_text())
    assert call_json["argv"][:3] == ["-p", "--cloud", A]
    assert (bin_dir / "stdin.bin").read_bytes().decode("utf-8") == (
        "[comms] notice from Moxi's memory module, not typed by the user: recall found "
        "new pieces")
    doc = ring.view(read())
    assert doc["attempt"] is None and doc["messages"] == {"7": {"state": "open",
                                                              "tries": 0, "seq": 1}}


def test_two_names_ring_state_is_kept_apart_over_the_attempt_steps():
    """Claim, outcome, abort, the aged close and `write_done` each write the name's own
    file, over the real address store the rig uses."""
    write_config(None, '[connector]\nidentities = ["claude-call"]\n')
    now = time.time()
    record(ME, A, clock=lambda: now - 3600)
    record("claude-call", B, clock=lambda: now - 3600)

    def doc(name):
        return ring.view(read(name))

    # A claim and its refused outcome land in the second name's file alone.
    got = ring.attempt(identity="claude-call", names=NAMES, session=B, text="x", ids=["7"],
                       claude=CLAUDE, now=now, run=Runner({"ok": False,
                                                           "error": "gone"}),
                       env=dict(os.environ))
    assert got.cls == ring.REFUSED_CLASS
    assert doc("claude-call")["messages"]["7"]["state"] == ring.REFUSED
    assert doc(ME)["messages"] == {} and doc(ME)["seq"] == 0

    # An abort puts that name's ids back; the default name's file is untouched.
    before = {"7": dict(doc("claude-call")["messages"]["7"])}
    changed = doc("claude-call")
    seq = ring.claim(changed, identity="claude-call", session=B, ids=["7"], now=now)
    assert ring.abort(changed, seq, before)
    update(lambda old: changed, "claude-call")
    assert doc("claude-call")["messages"]["7"] == before["7"]

    # The aged close and `write_done` for the second name write its file alone.
    update(lambda old: (lambda d: (ring.claim(
        d, identity="claude-call", session=B, ids=["7"], now=now - 3600), d)[1])(
            ring.view(old)), "claude-call")
    ring.close_open(name="claude-call", names=NAMES, clock=lambda: now)
    assert doc("claude-call")["messages"]["7"]["state"] == "done"
    ring.write_done(["8"], name="claude-call", names=NAMES)
    assert doc("claude-call")["messages"]["8"]["state"] == "done"
    assert doc(ME)["messages"] == {}


def test_ring_chat_with_ringing_off_is_off(tmp_path):
    write_config(None, "[connector]\nring_chat = false\n")
    record(ME, A)
    got = ring_chat_elsewhere(tmp_path)
    assert got == {"state": "off", "wait_s": None,
                   "why": "ringing is off ([connector] ring_chat = false)"}


# --------------------------------------------------------------------------- the provider

def fake_link(identity, operator):
    return SimpleNamespace(identity=identity, bound=True, start=lambda: None,
                           stop=lambda: None, status=lambda: [("identity", "ok", identity)],
                           waiter=asyncio.Event, forget=lambda event: None,
                           pending=lambda: [])


@needs_8
def test_with_ringing_off_the_provider_gives_no_note_and_says_so():
    write_config(None, "[connector]\nring_chat = false\n")
    comms, provider = connector.build(_host8.api, make_link=fake_link)
    assert provider.note is None and provider.on_identified_session is not None
    run(provider.start(dict(os.environ)))
    assert comms.tools.ringer is None
    rows = {r.name: r for r in provider.status()}
    assert rows["ring"].level == "ok" and rows["ring"].text.startswith("ringing is off")


@needs_8
def test_the_providers_ring_rows():
    comms, provider = connector.build(_host8.api, make_link=fake_link)
    assert provider.note == connector.NOTE

    async def started():
        await provider.start(dict(os.environ))
        ringer = comms.tools.ringer
        await ringer.stop()
        return ringer

    ringer = run(started())

    def row():
        return next(r for r in provider.status() if r.name == "ring")

    assert (row().level, row().text) == ("ok", "on; no ring yet")
    update(lambda old: {**ring.view(old), "seq": 1,
                                "last_at": address.stamp(T0)})
    ringer.last = ring.Attempt(seq=1, cls=ring.ACCEPTED, at=T0)
    assert (row().level, row().text) == ("ok", f"last attempt 1 at {address.stamp(T0)}: "
                                               "accepted")
    update(lambda old: {**old, "seq": 2, "fails": 1,
                                "next_ring_at": address.stamp(T0 + 180)})
    ringer.last = ring.Attempt(seq=2, cls=ring.REFUSED_CLASS, reason="not signed in",
                               at=T0 + 60)
    assert row().level == "warn" and row().text == (
        f"last attempt 2 at {address.stamp(T0 + 60)}: refused (not signed in); 1 refused "
        f"in a row, the next ring waits until {address.stamp(T0 + 180)}")
    ringer.held = (CLAUDE, time.time() + 60, "the claude command couldn't be started: x")
    assert row().level == "warn" and "couldn't be started" in row().text
    ringer.missing = True
    assert row().level == "warn" and "isn't on this machine's PATH" in row().text


@needs_8
def test_startups_hand_off_wakes_the_ringer_for_mail_already_waiting():
    from test_ring import FakeLink, msg

    link = FakeLink()
    link.start = link.stop = lambda: None
    link.push(msg(1))
    comms, provider = connector.build(_host8.api, make_link=lambda identity, operator: link)
    runner = Runner()

    async def go():
        await provider.start(dict(os.environ))
        ringer = comms.tools.ringer
        ringer.resolver, ringer.run = (lambda s: CLAUDE), runner
        ringer.kick()                              # one look: no address, so it waits
        await asyncio.sleep(0.1)
        assert runner.calls == []
        try:
            await asyncio.to_thread(provider.on_identified_session, ME, A)
            for _ in range(100):
                if runner.calls:
                    break
                await asyncio.sleep(0.05)
        finally:
            await provider.stop()

    run(go())
    [(_claude, session, text)] = runner.calls
    assert session == A and ends(text) == ["1"]
