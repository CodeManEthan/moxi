"""The record of the connector's calls and of the mail they handed a chat
(`chat_activity`): its calls, in flight and completed, refused ones too; a receipt only
for a message whose text a tool's answer or an accepted ring carried; a call whose
process died. No test sends a real message or rings a real app."""

from __future__ import annotations

import asyncio
import contextlib
import json
import subprocess
import sys
from pathlib import Path

import pytest
from moxi import files, modules

from moxi_comms import chat_activity as activity

ME = "claude-app"
OTHER = "claude-call"
T0 = 1_800_000_000.0


class Clock:
    def __init__(self, t=T0):
        self.t = t

    def __call__(self):
        return self.t


def _host():
    got = modules.load("connector", interface=1)
    if not got.ok:
        pytest.skip(f"the connector module is not installed: {got.reason}")
    return got.api


# --------------------------------------------------------------------------- the record

def test_calls_and_receipts_take_increasing_numbers_and_times():
    clock = Clock()
    first = activity.call_started(ME, "agents", clock=clock)
    clock.t -= 5                                  # a clock that stepped back
    activity.received(ME, "d1", ["7", "3"], by=activity.BY_ANSWER, clock=clock)
    assert activity.call_ended(first, clock=clock)
    snap = activity.read(["3"], clock=clock)
    assert snap.live == ()
    done = snap.completed[ME]
    assert (done.tool, done.request, done.start, done.start_seq) == ("agents", first, T0, 1)
    assert (done.end, done.seq, done.dead) == (T0, 3, False)
    [receipt] = snap.receipts
    assert (receipt.identity, receipt.by, receipt.digest, receipt.ids) == (
        ME, "answer", "d1", ("3", "7"))
    assert (receipt.at, receipt.seq) == (T0, 2)
    assert snap.latest[ME] == receipt
    assert snap.seq == 3


def test_a_call_in_flight_is_live_and_identities_keep_their_own_clocks():
    clock = Clock()
    mine = activity.call_started(ME, "send", clock=clock)
    clock.t += 10
    theirs = activity.call_started(OTHER, "check_messages", clock=clock)
    activity.call_ended(theirs, clock=clock)
    snap = activity.read()
    assert [(c.identity, c.request, c.end) for c in snap.live] == [(ME, mine, None)]
    assert set(snap.completed) == {OTHER}
    clock.t += 10
    again = activity.call_started(ME, "agents", clock=clock)
    activity.call_ended(again, clock=clock)
    activity.call_ended(mine, clock=clock)
    snap = activity.read()
    # The later end is the identity's latest completed call, whichever started first.
    assert snap.completed[ME].request == mine
    assert snap.completed[OTHER].end == T0 + 10


def test_a_call_that_started_after_a_receipt_stays_seen_when_an_older_one_ends_later():
    from moxi_comms import api

    clock = Clock()
    older = activity.call_started(ME, "send_and_wait", clock=clock)          # 1
    activity.received(ME, "d1", ["1"], by=activity.BY_ANSWER, clock=clock)  # 2
    newer = activity.call_started(ME, "agents", clock=clock)                 # 3
    activity.call_ended(newer, clock=clock)                                  # 4
    clock.t += 30
    activity.call_ended(older, clock=clock)                                  # 5
    snap = activity.read()
    receipt = snap.latest[ME]
    assert snap.completed[ME].request == older
    assert snap.completed[ME].start_seq < receipt.seq
    # The proof that a call started after the receipt and completed is still there.
    proof = snap.last_started[ME]
    assert (proof.request, proof.start_seq, proof.seq) == (newer, 3, 4)
    assert proof.start_seq > receipt.seq
    assert api.chat_activity().last_started[ME] == proof
    # A call that starts and ends later still takes both.
    again = activity.call_started(ME, "check_messages", clock=clock)
    activity.call_ended(again, clock=clock)
    snap = activity.read()
    assert snap.completed[ME].request == again == snap.last_started[ME].request


def test_a_record_written_before_last_started_reads_it_from_completed():
    row = {"request": "r1", "tool": "agents", "start": T0, "start_seq": 1, "end": T0,
           "seq": 2}
    path = activity.record_path()
    files.private_dir(path.parent)
    path.write_text(json.dumps({"v": activity.VERSION, "seq": 2, "at": T0, "calls": {},
                                "completed": {ME: row}, "latest": {}, "receipts": []}))
    snap = activity.read()
    assert snap.last_started[ME] == snap.completed[ME]
    assert snap.last_started[ME].request == "r1"
    activity.received(ME, "d1", ["1"], by=activity.BY_ANSWER, clock=Clock(T0 + 1))
    doc = json.loads(path.read_bytes())
    assert doc["last_started"][ME] == row


def test_a_dead_call_that_started_last_is_the_last_started_one():
    clock = Clock()
    older = activity.call_started(ME, "agents", clock=clock)
    done = subprocess.run([sys.executable, "-c", _DIE_IN_A_CALL.format(t0=T0)],
                          capture_output=True, text=True, timeout=120, check=True)
    newer = done.stdout.split()[0]
    snap = activity.read()
    assert snap.last_started[ME].request == newer and snap.last_started[ME].dead
    activity.call_ended(older, clock=clock)
    snap = activity.read()
    assert snap.completed[ME].request == older
    assert snap.last_started[ME].request == newer and snap.last_started[ME].dead


def test_a_read_refused_once_by_another_process_replace_is_tried_again(monkeypatch):
    from moxi_comms import api

    activity.received(ME, "d1", ["1"], by=activity.BY_ANSWER)
    real = Path.read_bytes
    refused = []

    def read_bytes(self):
        if self.name == activity.FILE and not refused:
            refused.append(self)
            raise PermissionError(13, "the file is being replaced", str(self))
        return real(self)

    monkeypatch.setattr(files, "_WINDOWS", True)
    monkeypatch.setattr(Path, "read_bytes", read_bytes)
    assert api.chat_activity(["1"]).receipts[0].ids == ("1",)
    assert len(refused) == 1


def test_a_read_refused_for_good_still_raises(monkeypatch):
    activity.received(ME, "d1", ["1"], by=activity.BY_ANSWER)
    real = Path.read_bytes
    tries = []

    def read_bytes(self):
        if self.name == activity.FILE:
            tries.append(self)
            raise PermissionError(13, "access is denied", str(self))
        return real(self)

    monkeypatch.setattr(files, "_WINDOWS", True)
    monkeypatch.setattr(files, "REPLACE_RETRY", 0.2)
    monkeypatch.setattr(Path, "read_bytes", read_bytes)
    with pytest.raises(PermissionError):
        activity.read()
    assert len(tries) > 1


def test_the_record_holds_ids_names_and_times_never_text():
    activity.received(ME, "d1", ["1"], by=activity.BY_RING)
    doc = json.loads(activity.record_path().read_bytes())
    assert set(doc) == {"v", "seq", "at", "calls", "completed", "last_started", "latest",
                        "receipts"}
    assert set(doc["receipts"][0]) == {"identity", "by", "digest", "ids", "at", "seq"}


def test_receipts_are_kept_to_their_bound_and_their_age(monkeypatch):
    monkeypatch.setattr(activity, "RECEIPTS_MAX", 3)
    clock = Clock()
    for n in range(5):
        activity.received(ME, f"d{n}", [str(n)], by=activity.BY_ANSWER, clock=clock)
    snap = activity.read([str(n) for n in range(5)])
    assert [r.ids for r in snap.receipts] == [("2",), ("3",), ("4",)]
    clock.t += activity.RECEIPT_KEEP_DAYS * 86400 + 1
    activity.received(OTHER, "d9", ["9"], by=activity.BY_ANSWER, clock=clock)
    snap = activity.read([str(n) for n in range(10)])
    assert [r.ids for r in snap.receipts] == [("9",)]
    # The latest receipt of each identity stays, whatever the bound.
    assert snap.latest[ME].ids == ("4",)


def test_no_ids_no_receipt_and_a_failed_write_is_logged_and_never_made_up(caplog):
    assert not activity.received(ME, "d1", [], by=activity.BY_ANSWER)
    assert not activity.record_path().exists()
    activity.activity_dir().mkdir(parents=True, exist_ok=True)
    activity.record_path().mkdir()                # no file can be written there
    assert not activity.received(ME, "d1", ["1"], by=activity.BY_ANSWER)
    assert activity.call_started(ME, "agents") is None
    assert "couldn't be recorded" in caplog.text
    activity.record_path().rmdir()
    assert activity.read(["1"]).receipts == ()


_HOLD_THE_LOCK = """
import sys, time
from moxi import files
with files.lock(sys.argv[1]):
    print("held", flush=True)
    sys.stdin.read()
"""


def test_a_lock_another_process_holds_fails_the_write_in_its_bound(monkeypatch):
    monkeypatch.setattr(activity, "LOCK_WAIT_S", 0.1)
    path = activity.record_path()
    files.private_dir(path.parent)
    holder = subprocess.Popen([sys.executable, "-c", _HOLD_THE_LOCK,
                               str(path.with_name(path.name + ".lock"))],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        assert holder.stdout.readline().strip() == "held"
        assert not activity.received(ME, "d1", ["1"], by=activity.BY_ANSWER)
    finally:
        holder.communicate("", timeout=60)
    assert activity.received(ME, "d1", ["1"], by=activity.BY_ANSWER)


_DIE_IN_A_CALL = """
import os
from moxi_comms import chat_activity as activity
request = activity.call_started("claude-app", "send_and_wait", clock=lambda: {t0})
print(request, activity.generation(), flush=True)
os._exit(0)
"""


def test_a_call_whose_process_died_reads_as_ended_when_it_started_and_is_cleared():
    # The child dies in the call, and its generation's lock goes with it.
    done = subprocess.run([sys.executable, "-c", _DIE_IN_A_CALL.format(t0=T0)],
                          capture_output=True, text=True, timeout=120, check=True)
    request, gen = done.stdout.split()
    assert activity.generation_path(gen).exists()
    snap = activity.read()
    assert snap.live == ()
    dead = snap.completed[ME]
    assert (dead.request, dead.start, dead.end, dead.seq, dead.dead) == (
        request, T0, T0, dead.start_seq, True)
    # A later write clears the marker and its generation's file.
    activity.received(OTHER, "d1", ["1"], by=activity.BY_ANSWER, clock=lambda: T0 + 1)
    doc = json.loads(activity.record_path().read_bytes())
    assert doc["calls"] == {} and doc["completed"][ME]["dead"] is True
    assert not activity.generation_path(gen).exists()


def test_this_process_holds_its_generation_and_another_one_is_dead_once_let_go():
    request = activity.call_started(ME, "agents", clock=lambda: T0)
    gen = activity.generation()
    assert activity.is_alive(gen)
    assert [c.request for c in activity.read().live] == [request]
    activity._forget_generations()
    assert not activity.is_alive(gen)
    assert activity.read().completed[ME].dead
    assert activity.generation() != gen


_CALL_AND_END = """
from moxi_comms import chat_activity as activity
activity.call_ended(activity.call_started("claude-app", "agents"))
print(activity.generation(), flush=True)
"""


def _generation_files() -> set[str]:
    generations_dir = activity.activity_dir() / activity.GENERATIONS
    return ({p.stem for p in generations_dir.glob("*.lock")} if generations_dir.exists()
            else set())


def test_processes_that_end_normally_leave_no_file_behind_them():
    seen = []
    for _ in range(6):
        done = subprocess.run([sys.executable, "-c", _CALL_AND_END], capture_output=True,
                              text=True, timeout=120, check=True)
        seen.append(done.stdout.strip())
        # Each write removed the file of the process before it: only the last is left.
        assert _generation_files() == {seen[-1]}
    mine = activity.generation()
    activity.received(ME, "d1", ["1"], by=activity.BY_ANSWER)
    assert _generation_files() == {mine}


_STAY = """
import sys
from moxi_comms import chat_activity as activity
request = activity.call_started("claude-app", "agents")
if sys.argv[1] == "idle":
    activity.call_ended(request)
print(activity.generation(), request, flush=True)
sys.stdin.read()
"""


def test_a_running_process_keeps_its_file_and_its_calls_stay_live():
    stays = [subprocess.Popen([sys.executable, "-c", _STAY, how], stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, text=True)
             for how in ("idle", "in-a-call")]
    try:
        (idle_gen, _), (busy_gen, busy_call) = (p.stdout.readline().split() for p in stays)
        for n in range(3):
            activity.received(ME, f"d{n}", [str(n)], by=activity.BY_ANSWER)
        assert {idle_gen, busy_gen} <= _generation_files()
        assert activity.is_alive(idle_gen) and activity.is_alive(busy_gen)
        assert [c.request for c in activity.read().live] == [busy_call]
    finally:
        for p in stays:
            p.communicate("", timeout=60)
    mine = activity.generation()
    activity.received(ME, "d9", ["9"], by=activity.BY_ANSWER)
    assert _generation_files() == {mine}


@pytest.mark.parametrize("removed", [
    pytest.param("held", marks=pytest.mark.skipif(
        sys.platform == "win32",
        reason="Windows refuses to remove a file held open, so the removal under the "
               "hold can't come about there; the 'let go' case runs in its place")),
    "let go",
])
def test_a_generation_taken_by_another_or_removed_before_its_lock_takes_a_new_name(
        monkeypatch, removed):
    names = iter(["aaaa", "bbbb", "cccc"])
    monkeypatch.setattr(activity._random, "token_hex", lambda _n: next(names))
    taken = activity.generation_path("aaaa")
    files.private_dir(taken.parent)
    holder = subprocess.Popen([sys.executable, "-c", _HOLD_THE_LOCK, str(taken)],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    real_lock = files.lock

    @contextlib.contextmanager
    def lock(path, **kw):
        if Path(path).stem != "bbbb":
            with real_lock(path, **kw):
                yield
        elif removed == "held":
            with real_lock(path, **kw):
                # A write removed the file just made, as its maker took the lock.
                Path(path).unlink()
                yield
        else:
            # The same outcome where a held file can't be removed: the lock is taken
            # and let go, the file is removed, and its maker finds it gone.
            with real_lock(path, **kw):
                pass
            Path(path).unlink()
            yield

    try:
        assert holder.stdout.readline().strip() == "held"
        monkeypatch.setattr(files, "lock", lock)
        assert activity.generation() == "cccc"
    finally:
        holder.communicate("", timeout=60)
    assert activity.is_alive("cccc") and not activity.is_alive("bbbb")
    assert not activity.generation_path("bbbb").exists()


# --------------------------------------------------------------------------- the ring

def _ring_kit():
    _host()
    import test_ring

    return test_ring


def test_an_accepted_ring_that_carried_the_text_gives_a_receipt_with_its_own_time():
    kit = _ring_kit()
    kit.record()
    r = kit.make()
    r.clock.t = T0 + 3 * 3600                     # an app idle for hours
    r.link.push(kit.msg(1), kit.msg(2))
    kit.once(r)
    [receipt] = activity.read(["1", "2"]).receipts
    assert (receipt.identity, receipt.by, receipt.ids) == (ME, "ring", ("1", "2"))
    assert (receipt.digest, receipt.at) == ("d1", T0 + 3 * 3600)
    assert activity.read().latest[ME] == receipt


def test_a_ring_that_only_counted_or_wasnt_accepted_gives_none():
    kit = _ring_kit()
    kit.record()
    counted = kit.make(carries_text=False)
    counted.link.push(kit.msg(1))
    kit.once(counted)
    assert counted.run.calls                       # it rang, with a count alone
    failed = kit.make({"ok": False, "error": "nope"})
    failed.link.push(kit.msg(2))
    kit.once(failed)
    assert activity.read(["1", "2"]).receipts == ()
    assert ME not in activity.read().latest


# --------------------------------------------------------------------------- the tools

def _tools_kit():
    _host()
    import test_connector_front

    return test_connector_front


@pytest.fixture
def front(rig):
    kit = _tools_kit()
    from conftest import wait_until
    from moxi_comms.connector import tools as tools_mod
    from moxi_comms.connector.link import Link

    link = Link(ME, backoff=kit.fast, held_retry=0.2)
    link.start()
    assert wait_until(lambda: link.bound)
    tools = tools_mod.Tools(link, result=kit.Result, on_refused=kit.refusal_result,
                            wait_default_s=2, wait_max=5, record=rig.record)
    yield kit, tools, link
    link.stop()


def test_a_written_answer_that_carried_the_text_gives_a_receipt_and_an_unwritten_none(
        rig, front):
    from conftest import wait_until

    kit, tools, link = front
    first = kit.post(rig, "is it done?")
    assert wait_until(lambda: len(link.pending()) == 1)
    got, _ = kit.call(tools, "check_messages", {}, written=False)
    assert [m["id"] for m in got.structured["messages"]] == [first]
    assert activity.read([first]).receipts == ()
    assert wait_until(lambda: len(link.pending()) == 1)
    got, _ = kit.call(tools, "check_messages", {})
    [receipt] = activity.read([first]).receipts
    assert (receipt.identity, receipt.by, receipt.ids) == (ME, "answer", (first,))


def test_a_cleared_message_gives_no_receipt(rig, front):
    from conftest import wait_until

    kit, tools, link = front
    ids = [kit.post(rig, f"plain {n}") for n in range(3)]
    assert wait_until(lambda: len(link.pending()) == 3)
    shown, _ = kit.call(tools, "check_messages", {"limit": 1})
    [listed] = [m["id"] for m in shown.structured["messages"]]
    cleared, _ = kit.call(tools, "check_messages",
                          {"clear_upto": shown.structured["clear_upto"]})
    assert cleared.structured["cleared"] == 2
    receipts = activity.read(ids).receipts
    assert [r.ids for r in receipts] == [(listed,)]


def test_every_tool_call_is_recorded_refused_ones_too(rig, front):
    api = _host()
    from moxi_comms.connector import build
    from moxi_comms.paths import comms_db

    _kit, _tools, link = front
    comms, provider = build(api, make_link=lambda identity, operator: link,
                            record=rig.record)
    by_name = {t.name: t for t in provider.tools}

    async def go():
        await provider.start({"MOXI_COMMS_HOME": str(Path(comms_db()).parents[1])})
        ctx = api.Ctx(grant_id="g1", grant_label="phone", request_id="r1")
        listed = await by_name["agents"].call({}, ctx)
        bad = await by_name["check_messages"].call({"identifier": "not one!"}, ctx)
        refused = await by_name["send_and_wait"].call(
            {"to": "planner@proj-a", "text": "hi", "wait_s": 0}, ctx)
        await provider.stop()
        return listed, bad, refused

    listed, bad, refused = asyncio.run(go())
    assert not listed.is_error and bad.is_error and refused.is_error
    snap = activity.read(env=comms.env)
    assert snap.live == ()
    assert snap.completed[ME].tool == "send_and_wait"
    assert snap.seq == 6


# --------------------------------------------------------------------------- the API

def test_chat_activity_names_the_app_identities_and_the_receipts_asked_for(monkeypatch):
    from moxi_comms import api
    from moxi_comms import config as config_mod

    clock = Clock()
    request = activity.call_started(ME, "send", clock=clock)
    activity.received(ME, "d1", ["1", "2"], by=activity.BY_ANSWER, clock=clock)
    activity.received(OTHER, "d2", ["3"], by=activity.BY_RING, clock=clock)
    got = api.chat_activity(["2"])
    assert got.identities == tuple(config_mod.load().connector.name_set)
    assert ME in got.identities
    assert [(c.identity, c.request) for c in got.live] == [(ME, request)]
    assert [(r.identity, r.ids, r.seq) for r in got.receipts] == [(ME, ("1", "2"), 2)]
    assert {k: v.ids for k, v in got.latest.items()} == {ME: ("1", "2"), OTHER: ("3",)}
    assert got.completed == {} and got.seq == 3 and got.now > 0
    assert api.RECEIPT_BY == ("answer", "ring")
    activity.call_ended(request, clock=clock)
    done = api.chat_activity().completed[ME]
    assert (done.start, done.end, done.seq) == (T0, T0, 4)
    assert isinstance(done, api.ChatCall)


def test_session_place_is_where_the_daemon_would_place_a_send(monkeypatch):
    from moxi_comms import api, reserved

    for place in (reserved.INSIDE, reserved.UNPLACED, None):
        monkeypatch.setattr(reserved, "session_place", lambda proc=None, place=place: place)
        assert api.session_place() == place
    assert (api.SESSION_INSIDE, api.SESSION_UNPLACED) == ("inside", "unplaced")


def test_a_completed_call_goes_to_the_providers_callback_and_its_failure_changes_nothing(
        rig, front, monkeypatch, caplog):
    api = _host()
    from conftest import wait_until
    from moxi_comms import asks
    from moxi_comms.connector import build
    from moxi_comms.paths import comms_db

    _kit, _tools, link = front
    got = []
    hooks = {"completed": got.append}
    monkeypatch.setattr(asks, "active",
                        lambda env=None: type("P", (), {"completed": staticmethod(
                            lambda call: hooks["completed"](call))})())
    comms, provider = build(api, make_link=lambda identity, operator: link,
                            record=rig.record)
    by_name = {t.name: t for t in provider.tools}

    def fails(_call):
        raise RuntimeError("down")

    async def go():
        await provider.start({"MOXI_COMMS_HOME": str(Path(comms_db()).parents[1])})
        ctx = api.Ctx(grant_id="g1", grant_label="phone", request_id="r1")
        first = await by_name["agents"].call({}, ctx)
        assert wait_until(lambda: len(got) == 1)
        hooks["completed"] = fails
        second = await by_name["agents"].call({}, ctx)
        await provider.stop()
        return first, second

    first, second = asyncio.run(go())
    [call] = got
    done = activity.read(env=comms.env)
    assert set(call) == {"identity", "tool", "request", "start", "end", "seq"}
    assert (call["identity"], call["tool"]) == (ME, "agents")
    assert call["seq"] < done.completed[ME].seq
    assert wait_until(lambda: "the asks provider's completed failed" in caplog.text)
    assert first.structured == second.structured and not second.is_error


# --------------------------------------------------------------------------- held mail

@pytest.fixture
def console(rig):
    from moxi_comms import reserved, secrets

    reserved.reconcile(declared={"launcher": ["console"]}, chain=secrets.from_config(),
                       clock=rig.clock)
    return rig


def test_send_as_held_sends_held_mail_and_refuses_to_steer_it(console):
    from moxi_comms import api

    result = api.send_as("launcher", "console", ["main@proj-a"], "two are open",
                         held=True)
    assert result.outcome == "sent", result.lines()
    first = console.record.get_message(result.message_id).content.splitlines()[0]
    assert "[held]" in first and "[no reply]" in first
    plain = api.send_as("launcher", "console", ["main@proj-a"], "relaunch failed")
    assert "[held]" not in console.record.get_message(plain.message_id).content
    steered = api.send_as("launcher", "console", ["main@proj-a"], "x", held=True,
                          steer=True)
    assert steered.message_id is None
    assert steered.refusal.code == "interrupt-with-held"


def test_tell_held_goes_through_the_held_send_with_its_text_read_afresh(console,
                                                                       monkeypatch):
    from moxi_comms import api, teller

    monkeypatch.setattr(teller, "_session_place", lambda: None)
    told = api.tell("launcher", "console", ("held", "1"), ["main@proj-a"],
                    "two are open", held=True, retry_reserved=True,
                    recheck=lambda told, fields: api.Fresh("one is open"))
    assert told.state == "sent" and told.text == "one is open"
    message = console.record.get_message(told.sends[0].message_id).content
    assert "[held]" in message.splitlines()[0] and "one is open" in message
