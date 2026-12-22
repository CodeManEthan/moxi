"""Front mail, backlog clearing and restart-safe comms connector calls."""

from __future__ import annotations

import asyncio
import threading
import time

import pytest
from moxi import modules

from moxi_comms import machine_line
from moxi_comms import sending
from moxi_comms.client import DaemonOffline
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


def test_agents_counts_every_listed_kind_and_names_held_front_mail(
        rig, tools, link):
    asks = [ask(rig, f"ask {n}") for n in range(4)]
    replies = [post(rig, f"reply {n}", reply_to=mid) for n, mid in enumerate(asks)]
    urgent = [post(rig, f"urgent {n}", interrupt=True) for n in range(4)]
    # `total` counts a message before its payload is stored, and `agents` counts payloads.
    assert wait_until(lambda: len(link.unread({"front": "only"})["messages"]) == 8)

    got, _ = call(tools, "agents")
    assert got.structured["front"] == 8
    assert (got.structured["late_replies"], got.structured["urgent"]) == (4, 4)
    assert "4 late replies and 4 urgent messages wait for you" in got.text

    held = link.open_digest([replies[0]])["digest"]
    got, _ = call(tools, "agents")
    assert got.structured["front"] == 8
    assert "1 late reply or urgent message" in got.text
    getattr(link, "settle")(held, handled=False)


def test_agents_keeps_its_roster_while_the_binding_reconnects(
        rig, tools, link, monkeypatch):
    rig.shim(name="planner", scope="proj-a", project="proj-a")
    monkeypatch.setattr(type(link), "has_unread",
                        property(lambda _self: (_ for _ in ()).throw(
                            DaemonOffline("binding reconnecting"))))

    got, _ = call(tools, "agents")

    assert not got.is_error
    assert any(row["name"] == PLANNER for row in got.structured["agents"])
    assert got.structured["front"] == 0


@pytest.mark.parametrize("name,args", [
    ("send", {"to": PLANNER, "text": "hello"}),
    ("send_and_wait", {"to": "main@proj-b", "text": "hello", "wait_s": 1}),
])
def test_a_front_read_failure_after_send_keeps_the_message_id(
        rig, tools, link, monkeypatch, name, args):
    if name == "send":
        rig.shim(name="planner", scope="proj-a", project="proj-a")

    def down(_params=None):
        raise DaemonOffline("binding dropped after the send")

    monkeypatch.setattr(link, "unread", down)
    got, ctx = call(tools, name, args)

    assert not got.is_error
    assert got.structured["message_id"]
    assert f"msg {got.structured['message_id']}" in got.text
    assert got.structured["front"] == []
    assert "Nothing was sent" not in got.text
    assert f"msg {got.structured['message_id']} was sent" in ctx.effects["send"]


def test_clear_requires_the_written_bound_splits_large_digests_and_keeps_history(
        rig, tools, link):
    ids = [post(rig, f"old {n}") for n in range(700)]
    assert wait_until(
        lambda: int(link.unread({"limit": 0}).get("total") or 0) == 700,
        interval=0.1,
    )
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


def test_clear_is_forgotten_on_restart_and_keeps_held_and_above_bound(
        rig, tools, link):
    held_id = post(rig, "held ordinary")
    below = post(rig, "clear me")
    page = post(rig, "page")
    assert wait_until(lambda: int(link.unread({"limit": 0})["total"]) == 3)
    held_digest = link.open_digest([held_id])["digest"]

    first, _ = call(tools, "check_messages", {"limit": 1})
    assert [m["id"] for m in first.structured["messages"]] == [page]
    bound = first.structured["clear_upto"]
    above = post(rig, "above the bound")
    assert int(above) > int(bound)
    assert wait_until(lambda: int(link.unread({"limit": 0})["total"]) == 3)

    restarted = tools_mod.Tools(
        link, result=Result, on_refused=refusal_result,
        wait_default_s=2, wait_max=5, record=rig.record)
    refused, _ = call(restarted, "check_messages", {"clear_upto": bound})
    assert refused.is_error and refused.refusal == "clear-bound"

    cleared, _ = call(tools, "check_messages", {"clear_upto": bound})
    assert cleared.structured["cleared"] == 1
    assert cleared.structured["cleared_by"] == {PLANNER: 1}
    getattr(link, "settle")(held_digest, handled=False)
    remaining, _ = call(tools, "check_messages", {"limit": 10})
    assert {m["id"] for m in remaining.structured["messages"]} == {held_id, above}
    assert below not in {m["id"] for m in remaining.structured["messages"]}


@pytest.mark.parametrize("rebind", [False, True])
def test_clear_keeps_mail_the_bound_counted_before_its_payload_was_available(
        rig, tools, link, monkeypatch, rebind):
    real_attribute = rig.daemon.attribute
    readable = [False]

    def delayed_attribute(msg, *, live=False):
        if "payload later" in msg.content and not readable[0]:
            raise RuntimeError("author unavailable")
        return real_attribute(msg, live=live)

    monkeypatch.setattr(rig.daemon, "attribute", delayed_attribute)
    message_id = post(rig, "payload later")
    assert wait_until(lambda: link.unread({"limit": 0})["unlisted"] == [message_id])
    clear_me = post(rig, "clear me")
    page = post(rig, "page")
    assert wait_until(lambda: len(link.pending()) == 2)

    first, _ = call(tools, "check_messages", {"limit": 1})
    bound = first.structured["clear_upto"]
    assert [message["id"] for message in first.structured["messages"]] == [page]
    readable[0] = True

    if rebind:
        old_client = link._require()
        old_client.close()

        def rebound():
            try:
                return link.bound and link._require() is not old_client
            except DaemonOffline:
                return False

        assert wait_until(rebound)

    cleared, _ = call(tools, "check_messages", {"clear_upto": bound})
    assert cleared.structured["cleared"] == 1
    assert cleared.structured["kept"] == 1
    assert clear_me not in {payload["message_id"] for payload in link.pending()}
    assert "mail the earlier check couldn't list" in cleared.text
    again, _ = call(tools, "check_messages", {"limit": 1})
    assert [message["id"] for message in again.structured["messages"]] == [message_id]


def test_clear_keeps_an_unlisted_message_after_another_calls_digest_returns(
        rig, tools, link):
    held = post(rig, "held by another call")
    clear_me = post(rig, "clear me")
    page = post(rig, "page")
    assert wait_until(lambda: len(link.pending()) == 3)
    digest = link.open_digest([held])["digest"]

    first, _ = call(tools, "check_messages", {"limit": 1})
    assert [message["id"] for message in first.structured["messages"]] == [page]
    bound = first.structured["clear_upto"]
    link.settle(digest, handled=False)
    assert wait_until(lambda: held in {payload["message_id"] for payload in link.pending()})

    cleared, _ = call(tools, "check_messages", {"clear_upto": bound})
    assert cleared.structured["cleared"] == 1
    assert cleared.structured["kept"] == 1
    assert clear_me not in {payload["message_id"] for payload in link.pending()}
    again, _ = call(tools, "check_messages", {"limit": 1})
    assert [message["id"] for message in again.structured["messages"]] == [held]


def test_an_older_daemons_answer_without_unlisted_keeps_the_old_clear_behavior(
        rig, tools, link, monkeypatch):
    ids = [post(rig, f"old daemon {n}") for n in range(3)]
    assert wait_until(lambda: len(link.pending()) == 3)
    real_unread = link.unread

    def without_unlisted(params=None):
        answer = dict(real_unread(params))
        answer.pop("unlisted", None)
        return answer

    monkeypatch.setattr(link, "unread", without_unlisted)
    first, _ = call(tools, "check_messages", {"limit": 1})
    cleared, _ = call(
        tools, "check_messages", {"clear_upto": first.structured["clear_upto"]})
    assert cleared.structured["cleared"] == 2
    assert cleared.structured["kept"] == 0
    assert {message["id"] for message in first.structured["messages"]} == {ids[-1]}


def test_check_offers_no_clear_when_every_unshown_message_is_unlisted(
        rig, tools, link):
    held = post(rig, "held elsewhere")
    assert wait_until(lambda: len(link.pending()) == 1)
    link.open_digest([held])

    got, _ = call(tools, "check_messages", {"limit": 1})

    assert got.structured["messages"] == []
    assert got.structured["clear_upto"] is None


def test_check_offers_no_clear_when_only_old_urgent_or_reply_mail_waits(
        rig, tools, link):
    first_urgent = post(rig, "old urgent one", interrupt=True)
    second_urgent = post(rig, "old urgent two", interrupt=True)
    assert wait_until(lambda: len(link.pending()) == 2)
    rig.clock.advance(25 * 3600)

    got, _ = call(tools, "check_messages", {"limit": 1})

    assert got.structured["front"] == []
    assert [message["id"] for message in got.structured["messages"]] == [second_urgent]
    assert got.structured["more_waiting"] == 1
    assert got.structured["clear_upto"] is None
    assert "clear up to" not in got.text

    # Drain the remaining urgent message, then verify the same for old replies.
    rest, _ = call(tools, "check_messages", {"limit": 1})
    assert [message["id"] for message in rest.structured["messages"]] == [first_urgent]

    ask_one = ask(rig, "first question?")
    ask_two = ask(rig, "second question?")
    reply_one = post(rig, "old reply one", reply_to=ask_one)
    reply_two = post(rig, "old reply two", reply_to=ask_two)
    assert wait_until(lambda: len(link.pending()) == 2)
    rig.clock.advance(25 * 3600)

    got_reply, _ = call(tools, "check_messages", {"limit": 1})

    assert got_reply.structured["front"] == []
    assert [message["id"] for message in got_reply.structured["messages"]] == [reply_two]
    assert got_reply.structured["more_waiting"] == 1
    assert got_reply.structured["clear_upto"] is None
    assert "clear up to" not in got_reply.text
    assert reply_one in {payload["message_id"] for payload in link.pending()}


def test_clear_after_check_during_a_claim_keeps_or_lists_the_message(
        rig, tools, link, monkeypatch):
    old_a = post(rig, "clearable old a")
    old_b = post(rig, "page old b")
    assert wait_until(lambda: len(link.pending()) == 2)

    real_hand = rig.daemon.books.hand
    real_channel_name = rig.record.channel_name
    at_hand = threading.Event()
    release_hand = threading.Event()
    release_after_hand = threading.Event()
    known = {old_a, old_b}

    def hold_hand(name, message_id, binding_id):
        result = real_hand(name, message_id, binding_id)
        if name == ME and str(message_id) not in known:
            at_hand.set()
            release_hand.wait(5)
        return result

    def hold_after_hand(channel_id):
        if at_hand.is_set():
            release_after_hand.wait(5)
        return real_channel_name(channel_id)

    monkeypatch.setattr(rig.daemon.books, "hand", hold_hand)
    monkeypatch.setattr(rig.record, "channel_name", hold_after_hand)

    posted_box: list[str] = []
    first_box: list = []
    reader_started = threading.Event()

    def run_check():
        reader_started.set()
        first_box.append(call(tools, "check_messages", {"limit": 1})[0])

    poster = threading.Thread(
        target=lambda: posted_box.append(post(rig, "arriving in the gap")),
        daemon=True,
    )
    poster.start()
    try:
        assert at_hand.wait(5), "claim never reached books.hand"
        reader = threading.Thread(target=run_check, daemon=True)
        reader.start()
        assert reader_started.wait(5)
        time.sleep(0.05)
        release_hand.set()
        reader.join(5)
        assert not reader.is_alive()
    finally:
        release_hand.set()
        release_after_hand.set()
        poster.join(5)

    assert len(posted_box) == 1 and len(first_box) == 1
    gap_id = posted_box[0]
    first = first_box[0]

    shown_ids = [message["id"] for message in first.structured["messages"]]
    if gap_id not in shown_ids:
        assert wait_until(lambda: gap_id in {p["message_id"] for p in link.pending()})
    bound = first.structured["clear_upto"]
    assert bound is not None
    cleared, _ = call(tools, "check_messages", {"clear_upto": bound})
    assert cleared.structured["cleared"] >= 1

    if gap_id not in shown_ids:
        remaining, _ = call(tools, "check_messages", {"limit": 10})
        assert gap_id in [message["id"] for message in remaining.structured["messages"]]


def test_a_held_urgent_message_is_released_as_front_on_the_next_call(
        rig, tools, link):
    urgent = post(rig, "look now", interrupt=True, next_turn=True)
    assert wait_until(lambda: int(link.unread({"limit": 0})["total"]) == 1)

    got, _ = call(tools, "check_messages")

    assert [m["id"] for m in got.structured["front"]] == [urgent]
    assert got.structured["front"][0]["why"] == "urgent"


def test_check_messages_reads_newest_first_past_the_binding_window(
        rig, tools, link):
    ids = [post(rig, f"plain {n}") for n in range(70)]
    assert wait_until(lambda: int(link.unread({"limit": 0})["total"]) == 70)

    got, _ = call(tools, "check_messages", {"limit": 2})

    assert [m["id"] for m in got.structured["messages"]] == list(reversed(ids[-2:]))
    assert got.structured["more_waiting"] == 68


def test_check_messages_first_line_has_page_and_oldest_waiting_ages(
        rig, tools, link):
    now = time.time()
    ids = [post(rig, f"aged {n}", next_turn=True) for n in range(3)]
    for mid, age_s in zip(ids, (16 * 3600, 2 * 3600, 3 * 60), strict=True):
        stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now - age_s))
        rig.age_message(mid, stamp)
    assert wait_until(lambda: int(link.unread({"limit": 0})["total"]) == 3)

    got, _ = call(tools, "check_messages", {"limit": 2})

    assert got.text.splitlines()[0].startswith(
        "2 unread messages for you, newest first, 3 minutes to 2 hours old; "
        "1 more wait, the oldest 16 hours old.")


def _page(*, newest_age_s, oldest_age_s, count=1, more_waiting=0,
          oldest_waiting_age_s=None, order="newest"):
    messages = [{
        "id": str(n),
        "from": {"name": PLANNER, "tier": "chosen", "attribution": "verified"},
        "at": None, "age_s": newest_age_s, "posture": "open", "reply_to": None,
        "text": "hi", "may_repeat": False,
    } for n in range(count)]
    return {"messages": messages, "front": [], "front_more": 0,
            "more_waiting": more_waiting, "count_is_lower_bound": False,
            "order": order, "newest_age_s": newest_age_s,
            "oldest_age_s": oldest_age_s,
            "oldest_waiting_age_s": oldest_waiting_age_s, "clear_upto": None,
            "cleared": 0, "cleared_by": {}, "kept": 0}


def test_a_just_arrived_page_is_under_a_minute_old(rig, tools, link):
    post(rig, "fresh")
    assert wait_until(lambda: int(link.unread({"limit": 0})["total"]) == 1)

    got, _ = call(tools, "check_messages")

    first = got.text.splitlines()[0]
    assert first == "1 unread message for you, newest first, under a minute old."
    assert "just now old" not in first


def test_an_unknown_or_fresh_age_is_not_said_as_just_now_old():
    fresh = tools_mod.render_check_messages(_page(newest_age_s=30, oldest_age_s=30))
    assert fresh.splitlines()[0] == (
        "1 unread message for you, newest first, under a minute old.")
    unknown = tools_mod.render_check_messages(
        _page(newest_age_s=None, oldest_age_s=None))
    assert unknown.splitlines()[0] == (
        "1 unread message for you, newest first, of unknown age.")
    assert "at an unknown time" not in unknown.splitlines()[0]
    span = tools_mod.render_check_messages(
        _page(newest_age_s=30, oldest_age_s=2 * 3600, count=2))
    assert span.splitlines()[0] == (
        "2 unread messages for you, newest first, under a minute to 2 hours old.")
    waiting = tools_mod.render_check_messages(_page(
        newest_age_s=3 * 60, oldest_age_s=2 * 3600, count=2, more_waiting=1,
        oldest_waiting_age_s=30))
    assert waiting.splitlines()[0].endswith(
        "1 more wait, the oldest under a minute old.")
    assert "just now old" not in waiting


def test_oldest_order_does_not_name_the_page_as_what_still_waits(
        rig, tools, link):
    now = time.time()
    ids = [post(rig, f"aged {n}", next_turn=True) for n in range(3)]
    for mid, age_s in zip(ids, (16 * 3600, 2 * 3600, 3 * 60), strict=True):
        stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now - age_s))
        rig.age_message(mid, stamp)
    assert wait_until(lambda: int(link.unread({"limit": 0})["total"]) == 3)

    got, _ = call(tools, "check_messages", {"limit": 2, "order": "oldest"})

    first = got.text.splitlines()[0]
    assert first == ("2 unread messages for you, oldest first, "
                     "2 hours to 16 hours old; 1 more wait.")
    assert "the oldest" not in first
    assert got.structured["oldest_waiting_age_s"] is None


@pytest.mark.parametrize("cut", ["drain", "hang-up"])
def test_l14_cut_after_reply_read_returns_it_may_repeat(
        rig, tools, link, monkeypatch, cut):
    rig.shim(name="planner", scope="proj-a", project="proj-a")
    sent_reply = []
    real_send = tools._send
    real_front = tools._front
    after_reply = asyncio.Event()

    async def send_then_reply(*args, **kwargs):
        result = await real_send(*args, **kwargs)
        sent_reply.append(post(rig, f"reply before {cut}", reply_to=result.message_id))
        assert await asyncio.to_thread(
            wait_until, lambda: any(p["message_id"] == sent_reply[0]
                                   for p in link.pending()))
        return result

    async def hold_after_reply(*_args, **_kwargs):
        after_reply.set()
        await asyncio.Future()

    monkeypatch.setattr(tools, "_send", send_then_reply)
    monkeypatch.setattr(tools, "_front", hold_after_reply)

    async def cut_call():
        ctx = Ctx()
        task = asyncio.create_task(tools.send_and_wait(
            {"to": PLANNER, "text": "status?", "wait_s": 2}, ctx))
        await after_reply.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        await ctx.answered(written=False)
        return ctx

    ctx = asyncio.run(cut_call())
    assert ctx.tracked and f"msg " in ctx.effects["send"]
    monkeypatch.setattr(tools, "_front", real_front)

    got, _ = call(tools, "check_messages")
    assert [m["id"] for m in got.structured["front"]] == sent_reply
    assert got.structured["front"][0]["may_repeat"] is True
    assert "may repeat" in got.text


@pytest.mark.parametrize("ending", ["binding-close", "daemon-fence"])
def test_front_mail_repeats_after_a_binding_close_or_daemon_fence(
        rig, tools, link, ending):
    urgent = post(rig, ending, interrupt=True)
    assert wait_until(lambda: int(link.unread({"limit": 0})["total"]) == 1)

    async def take_without_answer():
        ctx = Ctx()
        got = await tools.check_messages({}, ctx)
        return got, ctx

    first, ctx = asyncio.run(take_without_answer())
    assert [m["id"] for m in first.structured["front"]] == [urgent]
    assert ctx.after
    if ending == "daemon-fence":
        rig.daemon.books.fence()
    link.stop()
    link.start()
    assert wait_until(lambda: link.bound)

    got, _ = call(tools, "check_messages")
    assert [m["id"] for m in got.structured["front"]] == [urgent]
    assert got.structured["front"][0]["may_repeat"] is True


def test_l20_early_reply_taken_by_overlapping_tools_reaches_the_wait_may_repeat(
        rig, tools, link, monkeypatch):
    rig.shim(name="planner", scope="proj-a", project="proj-a")
    real_send = tools._send
    seen = {}

    async def interleaved_send(tags, text, **kwargs):
        result = await real_send(tags, text, **kwargs)
        if text != "wait call":
            return result
        reply = post(rig, "early reply", reply_to=result.message_id)
        assert await asyncio.to_thread(
            wait_until, lambda: any(p["message_id"] == reply for p in link.pending()))

        check_ctx = Ctx()
        checked = await tools.check_messages({}, check_ctx)
        await check_ctx.answered(written=True)
        seen["checked"] = checked

        send_ctx = Ctx()
        sent = await getattr(tools, "send")(
            {"to": PLANNER, "text": "overlapping send"}, send_ctx)
        await send_ctx.answered(written=True)
        seen["sent"] = sent
        return result

    monkeypatch.setattr(tools, "_send", interleaved_send)
    waited, _ = call(tools, "send_and_wait",
                     {"to": PLANNER, "text": "wait call", "wait_s": 1})

    [checked] = seen["checked"].structured["front"]
    assert waited.structured["reply"]["id"] == checked["id"]
    assert waited.structured["reply"]["may_repeat"] is True
    assert seen["sent"].structured["front"] == []


def test_counts_use_unread_total_not_waiting_plus_handed(
        rig, tools, link, monkeypatch):
    real_read = link.read

    def counted_read(method, params=None):
        info = real_read(method, params)
        if method != "agents":
            return info
        info = dict(info)
        info["waiting"] = {ME: {"count": 338}}
        info["bindings"] = [
            {**row, "handed": 329} if row.get("qualified") == ME else row
            for row in info.get("bindings") or ()
        ]
        return info

    def counted_unread(params=None):
        params = params or {}
        return {"messages": [], "total": 338, "front_total": 0,
                "oldest_at": None, "newest_at": None,
                "backlog_upto": "338" if params.get("front") != "only" else None}

    monkeypatch.setattr(link, "read", counted_read)
    monkeypatch.setattr(link, "unread", counted_unread)

    checked, _ = call(tools, "check_messages")
    waited, _ = call(tools, "send_and_wait",
                     {"to": "main@proj-b", "text": "status?", "wait_s": 1})
    listed, _ = call(tools, "agents")

    assert checked.structured["more_waiting"] == 338
    assert waited.structured["other_unread"] == 338
    assert listed.structured["front"] == 0


def test_cut_before_send_records_no_effect(tools, monkeypatch):
    entered = asyncio.Event()

    async def before_send(*_args, **_kwargs):
        entered.set()
        await asyncio.Future()

    monkeypatch.setattr(tools, "_send_tracked", before_send)

    async def go():
        ctx = Ctx()
        task = asyncio.create_task(
            getattr(tools, "send")({"to": PLANNER, "text": "x"}, ctx))
        await entered.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        return ctx

    ctx = asyncio.run(go())
    assert ctx.tracked and ctx.effects == {}


def test_cut_during_send_thread_records_the_sent_message(tools, monkeypatch):
    started = asyncio.Event()
    release = asyncio.Event()

    async def during_send(*_args, **_kwargs):
        started.set()
        await release.wait()
        return sending.SendResult(
            sending.OUTCOME_SENT, message_id="42",
            recipients=(sending.Recipient(PLANNER, sending.DELIVERY_LIVE),))

    monkeypatch.setattr(tools, "_send", during_send)

    async def go():
        ctx = Ctx()
        task = asyncio.create_task(
            getattr(tools, "send")({"to": PLANNER, "text": "x"}, ctx))
        await started.wait()
        task.cancel()
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await task
        return ctx

    ctx = asyncio.run(go())
    assert ctx.tracked
    assert ctx.effects["send"].startswith(f"msg 42 was sent to {PLANNER}")


def test_cut_during_wait_records_the_sent_message(tools, monkeypatch):
    waiting = asyncio.Event()

    async def sent(*_args, **_kwargs):
        return sending.SendResult(
            sending.OUTCOME_SENT, message_id="43",
            recipients=(sending.Recipient(PLANNER, sending.DELIVERY_LIVE),))

    async def wait_forever(*_args, **_kwargs):
        waiting.set()
        await asyncio.Future()

    monkeypatch.setattr(tools, "_send", sent)
    monkeypatch.setattr(tools, "_wait_for_unread_reply", wait_forever)

    async def go():
        ctx = Ctx()
        task = asyncio.create_task(tools.send_and_wait(
            {"to": PLANNER, "text": "x", "wait_s": 1}, ctx))
        await waiting.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        return ctx

    ctx = asyncio.run(go())
    assert ctx.tracked
    assert ctx.effects["send"].startswith(f"msg 43 was sent to {PLANNER}")
    assert tools.awaited == set()


def test_cut_during_a_digest_open_returns_the_message_may_repeat(
        rig, tools, link, monkeypatch):
    urgent = post(rig, "cut during digest open", interrupt=True)
    assert wait_until(lambda: int(link.unread({"limit": 0})["total"]) == 1)
    real_open = link.open_digest
    entered = threading.Event()
    release = threading.Event()

    def slow_open(ids):
        entered.set()
        assert release.wait(10)
        return real_open(ids)

    monkeypatch.setattr(link, "open_digest", slow_open)

    async def go():
        ctx = Ctx()
        task = asyncio.create_task(tools.check_messages({}, ctx))
        assert await asyncio.to_thread(entered.wait, 10)
        task.cancel()
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert ctx.tracked and ctx.effects == {}
        assert await asyncio.to_thread(
            wait_until, lambda: any(
                str(message["message_id"]) == urgent and message.get("may_repeat")
                for message in link.unread(
                    {"order": "newest", "front": "only"}).get("messages") or ()))
        monkeypatch.setattr(link, "open_digest", real_open)
        next_ctx = Ctx()
        got = await tools.check_messages({}, next_ctx)
        await next_ctx.answered(written=True)
        return got

    got = asyncio.run(go())
    assert [m["id"] for m in got.structured["front"]] == [urgent]
    assert got.structured["front"][0]["may_repeat"] is True
    assert "may repeat" in got.text


def test_cut_during_a_clear_clears_nothing_and_consumes_the_bound(
        rig, tools, link, monkeypatch):
    ids = [post(rig, f"clear cut {n}") for n in range(3)]
    assert wait_until(lambda: int(link.unread({"limit": 0})["total"]) == 3)
    page, _ = call(tools, "check_messages", {"limit": 1})
    bound = page.structured["clear_upto"]
    real_open = link.open_digest
    entered = threading.Event()
    release = threading.Event()

    def slow_open(open_ids):
        entered.set()
        assert release.wait(10)
        return real_open(open_ids)

    monkeypatch.setattr(link, "open_digest", slow_open)

    async def go():
        ctx = Ctx()
        task = asyncio.create_task(
            tools.check_messages({"clear_upto": bound}, ctx))
        assert await asyncio.to_thread(entered.wait, 10)
        task.cancel()
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert ctx.tracked and ctx.effects == {}
        assert await asyncio.to_thread(
            wait_until, lambda: {
                str(message["message_id"])
                for message in link.unread(
                    {"order": "newest", "limit": 10}).get("messages") or ()
                if message.get("may_repeat")
            } == set(ids[:-1]))

    asyncio.run(go())
    monkeypatch.setattr(link, "open_digest", real_open)
    refused, _ = call(tools, "check_messages", {"clear_upto": bound})
    assert refused.is_error and refused.refusal == "clear-bound"
    got, _ = call(tools, "check_messages", {"limit": 10})
    assert {m["id"] for m in got.structured["messages"]} == set(ids[:-1])
    assert all(m["may_repeat"] for m in got.structured["messages"])


def test_send_records_the_effect_for_a_restart(rig, tools):
    rig.shim(name="planner", scope="proj-a", project="proj-a")
    got, ctx = call(tools, "send", {"to": PLANNER, "text": "hello",
                                     "posture": "once"})
    assert not got.is_error and ctx.tracked
    assert f"msg {got.structured['message_id']} was sent to {PLANNER}" in ctx.effects["send"]
    assert "Don't send it again" in ctx.effects["send"]


def test_a_cut_refused_send_replaces_the_may_have_gone_out_line(
        tools, monkeypatch):
    started = asyncio.Event()
    release = asyncio.Event()

    async def refused(*_args, **_kwargs):
        started.set()
        await release.wait()
        return sending.SendResult(
            sending.OUTCOME_REFUSED,
            refusal=sending.Refusal("never-bound", "No such name. Nothing was sent."))

    monkeypatch.setattr(tools, "_send", refused)

    async def go():
        ctx = Ctx()
        task = asyncio.create_task(
            getattr(tools, "send")({"to": PLANNER, "text": "hello"}, ctx))
        await started.wait()
        task.cancel()
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await task
        return ctx

    ctx = asyncio.run(go())
    assert ctx.effects["send"] == "The send was refused; nothing went out."


@pytest.mark.parametrize("outcome", [sending.OUTCOME_UNKNOWN, sending.OUTCOME_FAILED])
def test_a_cut_send_that_may_have_landed_keeps_the_caution(tools, monkeypatch, outcome):
    started = asyncio.Event()
    release = asyncio.Event()

    async def unsettled(*_args, **_kwargs):
        started.set()
        await release.wait()
        return sending.SendResult(
            outcome, refusal=sending.Refusal(outcome, "the send did not settle"))

    monkeypatch.setattr(tools, "_send", unsettled)

    async def go():
        ctx = Ctx()
        task = asyncio.create_task(
            getattr(tools, "send")({"to": PLANNER, "text": "hello"}, ctx))
        await started.wait()
        task.cancel()
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await task
        return ctx

    ctx = asyncio.run(go())
    assert "may have gone out" in ctx.effects["send"]
    assert "nothing went out" not in ctx.effects["send"]


def test_a_failed_wait_read_does_not_claim_the_wait_ran_out(
        rig, tools, link, monkeypatch):
    rig.shim(name="planner", scope="proj-a", project="proj-a")

    def down(_params=None):
        raise DaemonOffline("binding dropped during the wait")

    monkeypatch.setattr(link, "unread", down)
    got, ctx = call(tools, "send_and_wait",
                    {"to": PLANNER, "text": "hello", "wait_s": 1})

    assert not got.is_error
    assert got.structured["outcome"] == "no-reply"
    assert got.structured["wait_s"] is None
    assert got.structured["message_id"]
    assert "No reply within" not in got.text
    assert (f"The message was sent, msg {got.structured['message_id']}."
            in got.text)
    assert "comms couldn't check for the reply after the send" in got.text
    assert f"msg {got.structured['message_id']} was sent" in ctx.effects["send"]


def test_old_daemon_fallback_keeps_the_buffer_read_and_a_lower_bound(
        rig, tools, link, monkeypatch):
    ids = [post(rig, f"plain {n}") for n in range(3)]
    assert wait_until(lambda: len(link.pending()) == 3)
    monkeypatch.setattr(type(link), "has_unread", property(lambda _self: False))
    got, _ = call(tools, "check_messages", {"limit": 2})
    assert [m["id"] for m in got.structured["messages"]] == ids[:2]
    assert got.structured["order"] == "oldest"
    assert got.structured["more_waiting"] == 1
    assert got.structured["count_is_lower_bound"] is True
    assert "; at least 1 more wait." in got.text
