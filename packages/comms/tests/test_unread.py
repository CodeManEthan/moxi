"""The binding-owned `unread` read, through the daemon socket on both records."""

from __future__ import annotations

import threading
import time

import pytest
from conftest import projects_root, store_rows, wait_until, warm_session

from moxi_comms import machine_line
from moxi_comms.store import books as books_mod

PLANNER = "planner@proj-a"
WORKER = "worker@proj-a"


def planner(bind):
    """A planner binding whose warm cache takes live mail."""
    return bind(name="planner", scope="proj-a", session_id=warm_session(),
                projects_root=str(projects_root()))


def post(rig, author: str, text: str, *, reply_to=None, posture="none",
         next_turn: bool = False, interrupt: bool = False, expires_at=None):
    body = machine_line.compose([PLANNER], text, reply_to=reply_to, posture=posture,
                                next_turn=next_turn, interrupt=interrupt,
                                expires_at=expires_at)
    return rig.record.post_as_identity(author, rig.names_channel, body)


def ask(rig, text: str = "which branch?", *, posture="once"):
    body = machine_line.compose([WORKER], text, posture=posture)
    return rig.record.post_as_identity(PLANNER, rig.names_channel, body)


def handed(rig, ids) -> bool:
    """Whether every id is booked as handed to the planner binding."""
    booked = {mid for mid, _, state in store_rows(PLANNER) if state == books_mod.HANDED}
    return set(ids) <= booked


def unread(client, **params):
    return client.call("unread", params)


def test_unread_returns_the_window_and_overflow_in_either_order_without_changing_state(
        rig, bind):
    client = planner(bind)
    ids = [post(rig, WORKER, f"message {n}").id for n in range(70)]
    assert wait_until(lambda: handed(rig, ids))
    binding = rig.daemon.bindings[PLANNER]
    assert len(binding.window) == 64 and len(binding.overflow) == 6
    before = (rig.daemon.books.rows(PLANNER), rig.daemon.books.cursor(PLANNER),
              set(binding.window), dict(binding.window_payloads), dict(binding.overflow))

    newest = unread(client, order="newest")
    oldest = unread(client, order="oldest")
    bounded = unread(client, order="oldest", upto=ids[4])
    brief = unread(client, order="oldest", limit=3, brief=True)

    assert [m["message_id"] for m in newest["messages"]] == list(reversed(ids))
    assert [m["message_id"] for m in oldest["messages"]] == ids
    assert all(m["may_repeat"] is False for m in oldest["messages"])
    assert [m["message_id"] for m in bounded["messages"]] == ids[:5]
    assert newest["total"] == 70 and newest["front_total"] == 0
    assert newest["backlog_upto"] == ids[-1]
    assert [m["message_id"] for m in brief["messages"]] == ids[:3]
    assert all(set(m) == {"message_id", "author", "timestamp", "kind"}
               for m in brief["messages"])
    after = (rig.daemon.books.rows(PLANNER), rig.daemon.books.cursor(PLANNER),
             set(binding.window), dict(binding.window_payloads), dict(binding.overflow))
    assert after == before


def test_unread_classifies_front_mail_and_keeps_kind_after_a_day(rig, bind):
    client = planner(bind)
    once = ask(rig, "answer this")
    optional = ask(rig, "only if useful", posture="optional")
    other = rig.record.post_as_identity(
        "other@proj-a", rig.names_channel,
        machine_line.compose([WORKER], "another name's ask", posture="once"))
    messages = [
        post(rig, WORKER, "fresh reply", reply_to=once.id),
        post(rig, WORKER, "old reply", reply_to=once.id, next_turn=True),
        post(rig, WORKER, "optional reply", reply_to=optional.id),
        post(rig, WORKER, "other reply", reply_to=other.id),
        post(rig, WORKER, "fresh urgent", interrupt=True),
        post(rig, WORKER, "old urgent", next_turn=True, interrupt=True),
        post(rig, WORKER, "plain"),
    ]
    old_at = time.strftime("%Y-%m-%dT%H:%M:%SZ",
                           time.gmtime(rig.clock() - 25 * 3600))
    rig.age_message(messages[1].id, old_at)
    rig.age_message(messages[5].id, old_at)
    assert wait_until(lambda: {
        mid for mid, _, state in store_rows(PLANNER) if state == books_mod.WAITING
    } >= {messages[1].id, messages[5].id})
    client.notify("ready", {"source": "clear"})
    client.call("max_id")
    assert wait_until(lambda: handed(rig, [m.id for m in messages]))

    got = unread(client, order="oldest")
    by_id = {message["message_id"]: message for message in got["messages"]}
    assert (by_id[messages[0].id]["kind"], by_id[messages[0].id]["front"]) == (
        "reply", "reply")
    assert (by_id[messages[1].id]["kind"], by_id[messages[1].id]["front"]) == (
        "reply", None)
    assert by_id[messages[2].id]["kind"] is None
    assert by_id[messages[3].id]["kind"] is None
    assert (by_id[messages[4].id]["kind"], by_id[messages[4].id]["front"]) == (
        "urgent", "urgent")
    assert (by_id[messages[5].id]["kind"], by_id[messages[5].id]["front"]) == (
        "urgent", None)
    assert by_id[messages[6].id]["kind"] is None
    assert got["front_total"] == 2
    assert {m["message_id"] for m in unread(client, front="only")["messages"]} == {
        messages[0].id, messages[4].id}


@pytest.mark.parametrize("ending", [books_mod.UNHANDLED, books_mod.RELEASED,
                                    books_mod.FENCED])
def test_unread_marks_a_message_a_possible_repeat_after_each_unshown_end(
        rig, bind, ending):
    client = planner(bind)
    mid = post(rig, WORKER, ending).id
    assert wait_until(lambda: handed(rig, [mid]))
    digest = client.call("open_digest", {"ids": [mid]})["digest"]
    if ending == "unhandled":
        client.call("turn_ended", {"handled": [], "unhandled": [digest]})
    elif ending == books_mod.FENCED:
        rig.daemon.books.fence()
    client.close()
    assert wait_until(lambda: PLANNER not in rig.daemon.bindings)

    again = planner(bind)
    assert wait_until(lambda: handed(rig, [mid]))
    message = unread(again)["messages"][0]
    assert message["message_id"] == mid and message["may_repeat"] is True


def test_unread_omits_gone_and_held_mail_but_counts_every_live_row_once(rig, bind):
    client = planner(bind)
    referent = ask(rig)
    reply = post(rig, WORKER, "reply", reply_to=referent.id)
    plain = post(rig, WORKER, "plain")
    held = post(rig, WORKER, "held by a call")
    waiting = post(rig, WORKER, "wait", next_turn=True)
    withdrawn = post(rig, WORKER, "withdrawn")
    expired = post(rig, WORKER, "expired")
    assert wait_until(lambda: handed(rig, [reply.id, plain.id, held.id, withdrawn.id,
                                           expired.id]))
    assert wait_until(lambda: any(mid == waiting.id and state == books_mod.WAITING
                                  for mid, _, state in store_rows(PLANNER)))
    client.notify("ready", {"source": "clear"})
    client.call("max_id")
    assert wait_until(lambda: handed(rig, [waiting.id]))
    client.call("open_digest", {"ids": [held.id]})
    rig.record.withdraw(withdrawn.id, books_mod.stamp(rig.clock()))
    with rig.daemon._expiry_cond:
        rig.daemon.expires[expired.id] = rig.clock() - 1
    rows_before = rig.daemon.books.rows(PLANNER)
    binding = rig.daemon.bindings[PLANNER]
    window_before = (set(binding.window), dict(binding.window_payloads),
                     dict(binding.overflow))

    got = unread(client, skip_replies_to=[referent.id])

    assert got["total"] == 4, "plain, reply, waiting and held each count once"
    assert [m["message_id"] for m in got["messages"]] == [waiting.id, plain.id]
    assert waiting.id in rig.daemon.queue[PLANNER]
    assert waiting.id in binding.window, "a released row is queued and handed"
    assert rig.daemon.books.rows(PLANNER) == rows_before
    assert (set(binding.window), dict(binding.window_payloads),
            dict(binding.overflow)) == window_before


def test_unread_reports_a_reply_handed_waiting_held_shown_or_absent(
        rig, bind, monkeypatch):
    client = planner(bind)
    handed_ask = ask(rig, "handed")
    filler = [post(rig, WORKER, f"fill {n}") for n in range(70)]
    handed_reply = post(rig, WORKER, "answer", reply_to=handed_ask.id)
    assert wait_until(lambda: handed(rig, [m.id for m in filler] + [handed_reply.id]))
    binding = rig.daemon.bindings[PLANNER]
    assert handed_reply.id in binding.overflow
    got = unread(client, reply_to=handed_ask.id, author=WORKER)
    assert got["reply_state"] == "handed"
    assert [m["message_id"] for m in got["messages"]] == [handed_reply.id]

    waiting_ask = ask(rig, "waiting")
    waiting_reply = post(rig, WORKER, "later", reply_to=waiting_ask.id, next_turn=True)
    assert wait_until(lambda: any(mid == waiting_reply.id and state == books_mod.WAITING
                                  for mid, _, state in store_rows(PLANNER)))
    got = unread(client, reply_to=waiting_ask.id, author=WORKER)
    assert got["reply_state"] == "waiting" and got["messages"] == []

    digest = client.call("open_digest", {"ids": [handed_reply.id]})["digest"]
    assert handed_reply.id not in binding.overflow
    got = unread(client, reply_to=handed_ask.id, author=WORKER)
    assert got["reply_state"] == "held" and got["messages"] == []
    client.call("turn_ended", {"handled": [digest], "unhandled": []})
    got = unread(client, reply_to=handed_ask.id, author=WORKER)
    assert got["reply_state"] == "shown" and got["messages"] == []

    absent_ask = ask(rig, "absent")

    def no_scan(*args, **kwargs):
        raise AssertionError("an absent reply must not scan digest history")

    monkeypatch.setattr(rig.daemon.books, "answered_digest_holds", no_scan)
    got = unread(client, reply_to=absent_ask.id, author=WORKER)
    assert got["reply_state"] == "absent" and got["messages"] == []


def test_unread_never_counts_a_handed_message_it_cannot_list_during_a_claim(
        rig, bind, monkeypatch):
    client = planner(bind)
    filler = [post(rig, WORKER, f"fill {n}").id for n in range(69)]
    assert wait_until(lambda: handed(rig, filler))

    real_hand = rig.daemon.books.hand
    real_channel_name = rig.record.channel_name
    at_hand = threading.Event()
    release_hand = threading.Event()
    release_after_hand = threading.Event()
    known = set(filler)

    def hold_hand(name, message_id, binding_id):
        result = real_hand(name, message_id, binding_id)
        if name == PLANNER and str(message_id) not in known:
            at_hand.set()
            release_hand.wait(5)
        return result

    def hold_after_hand(channel_id):
        if at_hand.is_set():
            release_after_hand.wait(5)
        return real_channel_name(channel_id)

    monkeypatch.setattr(rig.daemon.books, "hand", hold_hand)
    monkeypatch.setattr(rig.record, "channel_name", hold_after_hand)

    poster = threading.Thread(
        target=lambda: post(rig, WORKER, "seventieth"),
        daemon=True,
    )

    got_box: list[dict] = []
    reader_started = threading.Event()

    def read_unread():
        reader_started.set()
        got_box.append(unread(client, order="newest"))

    poster.start()
    try:
        assert at_hand.wait(5), "claim never reached books.hand"
        reader = threading.Thread(target=read_unread, daemon=True)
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

    assert len(got_box) == 1
    got = got_box[0]
    assert len(got["messages"]) == got["total"]
    assert got["total"] in (69, 70)


def test_unread_reply_state_and_front_total_agree_during_a_claim(
        rig, bind, monkeypatch):
    client = planner(bind)
    referent = ask(rig, "answer during claim")
    assert wait_until(lambda: referent.id in rig.daemon.sent_by_id)

    real_hand = rig.daemon.books.hand
    real_channel_name = rig.record.channel_name
    at_hand = threading.Event()
    release_hand = threading.Event()
    release_after_hand = threading.Event()

    def hold_hand(name, message_id, binding_id):
        result = real_hand(name, message_id, binding_id)
        if name == PLANNER:
            at_hand.set()
            release_hand.wait(5)
        return result

    def hold_after_hand(channel_id):
        if at_hand.is_set():
            release_after_hand.wait(5)
        return real_channel_name(channel_id)

    monkeypatch.setattr(rig.daemon.books, "hand", hold_hand)
    monkeypatch.setattr(rig.record, "channel_name", hold_after_hand)

    poster = threading.Thread(
        target=lambda: post(rig, WORKER, "reply now", reply_to=referent.id),
        daemon=True,
    )
    got_box: list[dict] = []
    reader_started = threading.Event()

    def read_unread():
        reader_started.set()
        got_box.append(unread(client, reply_to=referent.id, author=WORKER))

    poster.start()
    try:
        assert at_hand.wait(5), "reply claim never reached books.hand"
        reader = threading.Thread(target=read_unread, daemon=True)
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

    assert len(got_box) == 1
    got = got_box[0]
    if got["front_total"] == 1:
        assert got["reply_state"] == "handed"
        assert len(got["messages"]) == 1
    else:
        assert got["front_total"] == 0 and got["reply_state"] == "absent"


def test_unread_snapshot_sees_no_handed_row_without_a_payload_when_open_digest_races(
        rig, bind, monkeypatch):
    client = planner(bind)
    mid = post(rig, WORKER, "race open_digest").id
    assert wait_until(lambda: handed(rig, [mid]))
    binding = rig.daemon.bindings[PLANNER]

    real_rows = rig.daemon.books.rows
    raced = False
    opener: list[threading.Thread] = []

    def rows_then_open(*args, **kwargs):
        nonlocal raced
        got_rows = real_rows(*args, **kwargs)
        if not raced and args and args[0] == PLANNER:
            raced = True
            worker = threading.Thread(
                target=lambda: rig.daemon._open_digest(binding.conn, {"ids": [mid]}),
                daemon=True,
            )
            opener.append(worker)
            worker.start()
            worker.join(timeout=0.3)
        return got_rows

    monkeypatch.setattr(rig.daemon.books, "rows", rows_then_open)
    try:
        got = unread(client, order="newest")
    finally:
        for worker in opener:
            worker.join(timeout=5)

    assert got["total"] == 1
    assert [m["message_id"] for m in got["messages"]] == [mid]


def test_unread_reply_state_comes_from_the_snapshot_before_the_sent_index(
        rig, bind, monkeypatch):
    client = planner(bind)
    referent = ask(rig, "held sent index")
    assert wait_until(lambda: referent.id in rig.daemon.sent_by_id)

    monkeypatch.setattr(rig.daemon, "_index_sent", lambda *_a, **_kw: None)
    reply = post(rig, WORKER, "fast reply", reply_to=referent.id)
    assert wait_until(lambda: handed(rig, [reply.id]))
    assert reply.id not in rig.daemon.sent_by_id

    got = unread(client, reply_to=referent.id, author=WORKER)
    assert got["reply_state"] == "handed"
    assert [m["message_id"] for m in got["messages"]] == [reply.id]


def test_unread_lists_unlisted_ordinary_ids_at_or_below_backlog_upto(rig, bind):
    client = planner(bind)
    referent = ask(rig, "answer later")
    waiting_plain = post(rig, WORKER, "waiting plain", next_turn=True)
    digest_plain = post(rig, WORKER, "in digest plain")
    handed_plain = post(rig, WORKER, "handed plain")
    waiting_urgent = post(rig, WORKER, "waiting urgent", next_turn=True, interrupt=True)
    old_waiting_urgent = post(rig, WORKER, "old waiting urgent", next_turn=True,
                              interrupt=True)
    waiting_reply = post(rig, WORKER, "waiting reply", reply_to=referent.id,
                         next_turn=True)
    old_at = time.strftime("%Y-%m-%dT%H:%M:%SZ",
                           time.gmtime(rig.clock() - 25 * 3600))
    rig.age_message(old_waiting_urgent.id, old_at)

    assert wait_until(lambda: handed(rig, [digest_plain.id, handed_plain.id]))
    assert wait_until(lambda: {
        mid for mid, _, state in store_rows(PLANNER) if state == books_mod.WAITING
    } >= {waiting_plain.id, waiting_urgent.id, old_waiting_urgent.id, waiting_reply.id})
    client.call("open_digest", {"ids": [digest_plain.id]})

    got = unread(client, order="newest", limit=0)
    assert got["unlisted"] == [waiting_plain.id, digest_plain.id]
    assert got["total"] == 6
    assert got["backlog_upto"] == old_waiting_urgent.id
    filtered = unread(client, order="newest", limit=1, front="exclude")
    assert filtered["unlisted"] == [waiting_plain.id, digest_plain.id]
