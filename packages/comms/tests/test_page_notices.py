"""The comms page's unresolved expiry-notice list."""

from __future__ import annotations

import sys

import pytest

from moxi.store import transaction
from moxi_comms import page, store

from test_page import run
from test_page_messages import get_with_query  # noqa: F401 -- its strict app fixtures

pytestmark = pytest.mark.skipif(not sys.platform.startswith("linux"),
                                reason="comms runs on Linux only")


def read() -> dict:
    status, body = run(get_with_query("/api/notices"))
    assert status == 200, body
    return body


def test_the_route_is_a_read_with_the_shared_notice_shape():
    route = next(r for r in page.PAGE.routes if r.path == "/api/notices")
    assert route.kind == "read" and route.gateway is False and not route.query
    assert list(route.returns) == ["state", "detail", "notices"]
    assert route.returns["notices"].items is page.NOTICE


def test_it_lists_unresolved_rows_newest_first_and_every_owner_state():
    conn = store.open_write()
    try:
        with transaction(conn):
            conn.executemany(
                "INSERT INTO expiry_notices(message_id, expired_recipient, source_author, "
                "source_sent_at, expired_at, state, owner, attempted_at, delivery, reason, "
                "resolved_at, resolved_by) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [("101", "alpha", "sender", "2027-01-14T08:00:00Z",
                  "2027-01-15T08:00:00Z", "pending", None, None, None, None, None, None),
                 ("102", "beta", "sender", "2027-01-15T08:00:00Z",
                  "2027-01-16T08:00:00Z", "queued", "queue-lead",
                  "2027-01-16T08:01:00Z", "unbound", None, None, None),
                 ("103", "gamma", None, None, "2027-01-17T08:00:00Z", "delivered",
                  "queue-lead", "2027-01-17T08:01:00Z", "live", None, None, None),
                 ("104", "delta", None, None, "2027-01-18T08:00:00Z", "refused",
                  "queue-lead", "2027-01-18T08:01:00Z", None, "denied", None, None),
                 ("105", "resolved", None, None, "2027-01-19T08:00:00Z", "delivered",
                  "queue-lead", "2027-01-19T08:01:00Z", "live", None,
                  "2027-01-19T09:00:00Z", "operator")])
    finally:
        conn.close()

    body = read()
    assert (body["state"], body["detail"]) == ("up", None)
    assert [(row["message_id"], row["state"]) for row in body["notices"]] == [
        ("104", "refused"), ("103", "delivered"), ("102", "queued"),
        ("101", "pending")]
    assert list(body["notices"][0]) == list(page.NOTICE.items)


def test_no_store_is_up_and_empty():
    assert read() == {"state": "up", "detail": None, "notices": []}
