"""The recoverable owner send for each expired recipient."""

from __future__ import annotations

import json
import subprocess
import sys
import textwrap
from types import SimpleNamespace

import pytest

from conftest import write_config
from moxi_dev.testing import assert_no_raw_times, time_settings
from moxi_comms import expiry_notices, teller
from moxi_comms.store.books import Books, ExpiryNotice
from moxi_comms.store.schema import EXPIRY_NOTICE_STATES

RECIPIENT = "reviewer@proj-a"
NOTICE_DELIVERED = EXPIRY_NOTICE_STATES[2]


@pytest.fixture
def books(tmp_path):
    found = Books(tmp_path / "comms.db")
    found.open()
    found._conn.execute("INSERT INTO dropped(message_id, name, reason, at) "
                        "VALUES (101, ?, 'expired', '2027-01-15T08:00:00Z')",
                        (RECIPIENT,))
    found.reconcile_expiry_notices()
    yield found
    found.close()


def result(state: str, *, delivery=None, why=""):
    deliveries = {} if delivery is None else {"queue-lead": delivery}
    send = teller.Send(("queue-lead",), state, deliveries=deliveries, why=why)
    return SimpleNamespace(sends=(send,), state="sent" if state == "sent" else state,
                           already_told=False, why="")


def test_an_empty_owner_leaves_the_obligation_pending(books, monkeypatch):
    write_config(None, "[policy]\nqueue_owner = \"\"\n")
    monkeypatch.setattr(teller, "tell", lambda *args, **kwargs: pytest.fail("sent"))
    assert expiry_notices.dispatch(books) == 0
    assert books.expiry_notices()[0].state == "pending"


def test_the_owner_notice_uses_the_shown_zone_and_clock():
    time_settings("Asia/Kolkata", "12-hour")
    notice = ExpiryNotice(
        "101", RECIPIENT, "planner@proj-a", "2027-01-14T08:00:00Z",
        "2027-01-15T08:00:00Z", "pending", None, None, None, None, None, None)
    text = expiry_notices.text(notice)
    assert "sent 2027-01-14 1:30 PM" in text
    assert f"{RECIPIENT} at 2027-01-15 1:30 PM" in text
    assert_no_raw_times(text, "12-hour")


@pytest.mark.parametrize("delivery, state", [
    ("live", "delivered"), ("unchecked", "delivered"),
    ("unbound", "queued"), ("held-cold", "queued"),
])
def test_delivery_state_is_kept_for_the_owner(books, monkeypatch, delivery, state):
    write_config(None, '[policy]\nqueue_owner = "queue-lead"\n')
    calls = []

    def tell(*args, **kwargs):
        calls.append((args, kwargs))
        return result("sent", delivery=delivery)

    monkeypatch.setattr(teller, "tell", tell)
    assert expiry_notices.dispatch(books) == 1
    notice = books.expiry_notices()[0]
    assert (notice.state, notice.owner, notice.delivery) == (state, "queue-lead", delivery)
    args, kwargs = calls[0]
    assert args[:4] == ("comms", "comms-notices", ("expiry", "101", RECIPIENT), None)
    assert kwargs["to_queue_owner"] is True and kwargs["expires"] == "never"
    assert "moxi comms notices" in args[4]
    assert expiry_notices.dispatch(books) == 0 and len(calls) == 1


def test_a_refusal_stays_listed_and_is_not_sent_again(books, monkeypatch):
    write_config(None, '[policy]\nqueue_owner = "queue-lead"\n')
    calls = []
    monkeypatch.setattr(teller, "tell", lambda *args, **kwargs: (
        calls.append(args) or result("refused", why="credential missing")))
    assert expiry_notices.dispatch(books) == 1
    notice = books.expiry_notices()[0]
    assert notice.state == "refused" and notice.reason == "credential missing"
    assert expiry_notices.dispatch(books) == 0 and len(calls) == 1


def test_a_sender_error_remains_pending_for_a_later_retry(books, monkeypatch):
    write_config(None, '[policy]\nqueue_owner = "queue-lead"\n')
    monkeypatch.setattr(teller, "tell",
                        lambda *args, **kwargs: result("error", why="socket broke"))
    assert expiry_notices.dispatch(books) == 1
    notice = books.expiry_notices()[0]
    assert notice.state == "pending" and notice.reason == "socket broke"


RESTART_CHILD = textwrap.dedent("""
    import json
    import sys
    from moxi_comms import expiry_notices, teller
    from moxi_comms.sending import Recipient, SendResult
    from moxi_comms.store.books import Books

    target, mode = sys.argv[1:]
    books = Books(target)
    books.open()
    calls = []

    def send(module, name, to, text, *, expires, interrupt):
        calls.append(list(to))
        if mode == "error":
            raise RuntimeError("temporary sender failure")
        return SendResult("sent", message_id="900",
                          recipients=(Recipient("queue-lead", "live"),))

    teller._send_as = send
    expiry_notices.dispatch(books)
    notice = books.expiry_notices()[0]
    told = teller.told_records("comms", key=expiry_notices.key(notice))[0]
    print(json.dumps({"calls": calls, "notice": notice.state, "key": list(told.key),
                      "teller": told.state, "tries": len(told.sends[0].tries)}))
    books.close()
""")


def test_a_sender_error_retries_under_the_same_key_after_process_exit(tmp_path):
    write_config(None, '[policy]\nqueue_owner = "queue-lead"\n')
    target = tmp_path / "restart.db"
    found = Books(target)
    found.open()
    found.drop_gone(RECIPIENT, ["101"], "expired")
    found.close()

    def run(mode):
        done = subprocess.run(
            [sys.executable, "-c", RESTART_CHILD, str(target), mode],
            check=True, capture_output=True, text=True, timeout=60)
        return json.loads(done.stdout)

    first = run("error")
    recovered = run("recover")
    assert first == {
        "calls": [["queue-lead"]], "notice": "pending",
        "key": ["expiry", "101", RECIPIENT], "teller": "trying", "tries": 1}
    assert recovered == {
        "calls": [["queue-lead"]], "notice": NOTICE_DELIVERED,
        "key": ["expiry", "101", RECIPIENT], "teller": "sent", "tries": 2}


def test_a_raise_cannot_erase_the_pending_obligation(books, monkeypatch):
    write_config(None, '[policy]\nqueue_owner = "queue-lead"\n')

    def fail(*args, **kwargs):
        raise RuntimeError("record unavailable")

    monkeypatch.setattr(teller, "tell", fail)
    with pytest.raises(RuntimeError, match="record unavailable"):
        expiry_notices.dispatch(books)
    assert books.expiry_notices()[0].state == "pending"


def test_the_cli_lists_and_explicitly_resolves_without_deleting(rig):
    time_settings("Asia/Kolkata", "12-hour")
    rig.clock.t = 1_794_146_589.0  # 2026-11-08T14:03:09Z
    books = rig.daemon.books
    books.drop_gone("reviewer@proj-a", ["101"], "expired")
    books.drop_gone("planner@proj-a", ["102"], "expired")
    books.note_expiry_attempt("101", "reviewer@proj-a", state="refused",
                              owner="queue-lead", reason="credential missing")

    code, out = rig.cli(["notices", "--json"])
    rows = json.loads(out)["notices"]
    assert code == 0 and [(r["message_id"], r["state"]) for r in rows] == [
        ("102", "pending"), ("101", "refused")]

    code, out = rig.cli(["notices"])
    assert code == 0 and "2026-11-08 7:33 PM  pending" in out
    assert_no_raw_times(out, "12-hour")

    code, out = rig.cli(["notices", "--resolve", "101", "reviewer@proj-a",
                         "--as", "operator"])
    assert (code, out.strip()) == (
        0, "resolved expiry notice for message 101 to reviewer@proj-a as operator")
    assert [(n.message_id, n.resolved_by) for n in books.expiry_notices(
        include_resolved=True)] == [("102", None), ("101", "operator")]
    assert [n.message_id for n in books.expiry_notices()] == ["102"]


def test_resolution_requires_an_audit_identity_and_an_open_row(rig):
    code, out = rig.cli(["notices", "--resolve", "101", "reviewer@proj-a"])
    assert (code, out.strip()) == (2, "--resolve and --as go together")
    code, out = rig.cli(["notices", "--resolve", "101", "reviewer@proj-a",
                         "--as", "operator"])
    assert (code, out.strip()) == (
        3, "no unresolved expiry notice for message 101 to reviewer@proj-a")
