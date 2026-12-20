"""The binding-owned `unread` read, through the daemon socket on both records."""

from __future__ import annotations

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
    """Whether every id is booked as handed and its payload is in the planner binding's
    window or overflow.

    The daemon books a message as handed first and stores its payload a moment later, so
    a read can land between the two and find the row without its payload. These tests wait
    for both. That only keeps them from reading inside the gap; it does not show the gap
    is closed. A real `unread` caller can still land in it and miss the message."""
    booked = {mid for mid, _, state in store_rows(PLANNER) if state == books_mod.HANDED}
    binding = rig.daemon.bindings[PLANNER]
    with rig.daemon._lock:
        stored = {*binding.window_payloads, *binding.overflow}
    return set(ids) <= booked & stored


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
