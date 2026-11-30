"""The recoverable owner send for each expired recipient."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from conftest import write_config
from moxi_comms import expiry_notices, teller
from moxi_comms.store.books import Books

RECIPIENT = "reviewer@proj-a"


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


def test_a_raise_cannot_erase_the_pending_obligation(books, monkeypatch):
    write_config(None, '[policy]\nqueue_owner = "queue-lead"\n')

    def fail(*args, **kwargs):
        raise RuntimeError("record unavailable")

    monkeypatch.setattr(teller, "tell", fail)
    with pytest.raises(RuntimeError, match="record unavailable"):
        expiry_notices.dispatch(books)
    assert books.expiry_notices()[0].state == "pending"
