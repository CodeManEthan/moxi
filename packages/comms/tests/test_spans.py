"""Session spans: which session id each binding served and when, and `/api/name-of`.

A span opens at the bind when the adapter names its session there, and whenever the
binding's session id changes; it ends at the next change, at the release, or at the boot
fence of a daemon that didn't stop cleanly. The spans live apart from the binding history,
within fixed bounds of their own.
"""

from __future__ import annotations

import sys
import uuid

import pytest
from conftest import wait_until
from moxi.store import transaction

from moxi_comms import bindings, page, spans, store
from moxi_comms.store import schema

from test_page import run
from test_page_messages import get_with_query
from test_reply_enforcement import PLANNER, P

pytestmark = pytest.mark.skipif(not sys.platform.startswith("linux"),
                                reason="comms runs on Linux only")

#: A fixed moment, epoch seconds: 2026-03-01T12:00:00Z.
T0 = 1772366400.0
DAY_S = 86400.0


def rows(session_id: str | None = None) -> list[tuple]:
    """Every span the store keeps, oldest first, or those of `session_id`:
    (session id, qualified, from, until)."""
    conn = store.open_read()
    try:
        found = conn.execute("SELECT session_id, qualified, from_at, until_at FROM spans "
                             "ORDER BY id").fetchall()
    finally:
        conn.close()
    return [tuple(r) for r in found if session_id is None or r[0] == session_id]


def name_of(session_id: str) -> dict:
    status, body = run(get_with_query(f"/api/name-of?session={session_id}"))
    assert status == 200, body
    return body


def written(step):
    conn = store.open_write()
    try:
        with transaction(conn):
            return step(conn)
    finally:
        conn.close()


# --- the daemon writes them ----------------------------------------------------------------

def test_a_bind_that_names_its_session_opens_its_span(rig):
    shim = rig.shim(**PLANNER)
    assert wait_until(lambda: rows(shim.session_id))
    ((sid, qualified, from_at, until_at),) = rows(shim.session_id)
    assert (sid, qualified, until_at) == (shim.session_id, P, None)
    assert from_at == spans.stamp(rig.daemon.bindings[P].bound_at)
    assert rig.daemon.bindings[P].span_id is not None


def test_a_new_session_id_ends_the_span_and_opens_the_next(rig):
    shim = rig.shim(**PLANNER)
    assert wait_until(lambda: rows(shim.session_id))
    rig.clock.t = rig.clock() + 120
    after = str(uuid.uuid4())
    shim._client.notify("activity", {"identity": P, "session_id": after})
    assert wait_until(lambda: rows(after))
    (first,) = rows(shim.session_id)
    (second,) = rows(after)
    assert first[3] is not None and first[3] == second[2]
    assert second[1] == P and second[3] is None


def test_the_same_session_id_again_opens_no_span(rig):
    shim = rig.shim(**PLANNER)
    assert wait_until(lambda: rows(shim.session_id))
    shim._client.notify("activity", {"identity": P, "session_id": shim.session_id})
    shim._client.notify("activity", {"identity": P})
    assert wait_until(lambda: rig.daemon.bindings[P].session_seen_at is not None)
    assert len(rows()) == 1


def test_a_session_named_after_the_bind_opens_its_span_then(rig):
    shim = rig.shim(**PLANNER, session_id=None)
    assert wait_until(lambda: P in rig.daemon.bindings)
    assert rows() == []
    later = str(uuid.uuid4())
    shim._client.notify("activity", {"identity": P, "session_id": later})
    assert wait_until(lambda: rows(later))
    assert rows(later)[0][3] is None


def test_the_release_ends_the_span(rig):
    shim = rig.shim(**PLANNER)
    assert wait_until(lambda: rows(shim.session_id))
    shim.stop()
    assert wait_until(lambda: P not in rig.daemon.bindings)
    assert wait_until(lambda: rows(shim.session_id)[0][3] is not None)


def test_the_fence_warning_names_windows_lack_of_a_clean_stop():
    """On Windows the supervisor ends the daemon by ending its job, so the fence's warning
    says no stop there is clean; elsewhere it keeps its old words."""
    from moxi_comms import daemon
    assert daemon.unclean_end("nt") == (
        "the last daemon, which was ended by its supervisor or crashed; Windows gives no "
        "clean stop")
    assert daemon.unclean_end("posix") == "a daemon that did not shut down cleanly"


def test_the_boot_fence_ends_every_open_span_and_keeps_the_bindings_rows(tmp_path):
    target = tmp_path / "comms.db"
    history = bindings.BindingHistory(target, clock=lambda: T0)
    assert history.open()
    row = history.bind(qualified=P, name=P, scope="global", tier="chosen", adapter="claude-shim")
    span = history.move_span(None, session_id="s-1", qualified=P, binding_id=row)
    assert span is not None
    history.close()
    later = bindings.BindingHistory(target, clock=lambda: T0 + 60)
    assert later.open()
    later.fence()
    conn = bindings.connect(target, read_only=True)
    try:
        assert [tuple(r) for r in conn.execute("SELECT until_at FROM spans")] == [
            (spans.stamp(T0 + 60),)]
        assert conn.execute("SELECT COUNT(*) FROM bindings").fetchone()[0] == 1
    finally:
        conn.close()
        later.close()


# --- the bounds ----------------------------------------------------------------------------

def test_a_span_ended_past_the_kept_days_is_dropped_and_an_open_one_kept():
    def step(conn):
        old = spans.start(conn, session_id="old", qualified=P, binding_id=None, at=T0)
        spans.end(conn, old, at=T0 + 60)
        spans.start(conn, session_id="open", qualified=P, binding_id=None, at=T0)
        recent = spans.start(conn, session_id="recent", qualified=P, binding_id=None,
                             at=T0 + 30 * DAY_S)
        spans.end(conn, recent, at=T0 + 31 * DAY_S)
        return spans.prune(conn, now=T0 + 60 + spans.KEEP_DAYS * DAY_S + 1)

    assert written(step) == 1
    assert [r[0] for r in rows()] == ["open", "recent"]


def test_past_the_most_spans_the_oldest_ended_go_first(monkeypatch):
    monkeypatch.setattr(spans, "SPANS_MAX", 3)

    def step(conn):
        spans.start(conn, session_id="open", qualified=P, binding_id=None, at=T0)
        for n in range(3):
            done = spans.start(conn, session_id=f"ended-{n}", qualified=P, binding_id=None,
                               at=T0 + n)
            spans.end(conn, done, at=T0 + 10 - n)
        spans.start(conn, session_id="newest", qualified=P, binding_id=None, at=T0 + 20)

    written(step)
    # Each start past the most drops the span that ended earliest then (ended-1, then
    # ended-2); the open spans stay whatever their age.
    assert [r[0] for r in rows()] == ["open", "ended-0", "newest"]


def test_the_bounds_are_fixed_and_not_the_records_retain_days():
    assert (spans.KEEP_DAYS, spans.SPANS_MAX) == (90, 10_000)


def test_spans_are_their_own_table_at_step_six():
    assert schema.STEPS[5] is schema.V6 and "spans" in schema.TABLES


# --- /api/name-of -------------------------------------------------------------------------

def test_the_route_takes_a_session_and_answers_spans_with_no_mark():
    route = next(r for r in page.PAGE.routes if r.path == "/api/name-of")
    assert route.kind == "read" and route.gateway is False
    assert list(route.query) == ["session"] and route.query["session"].required
    assert list(route.returns) == ["state", "detail", "spans"]
    assert list(route.returns["spans"].items.items) == ["qualified", "from", "until"]
    assert all(out.mark is None for out in route.returns["spans"].items.items.values())


def test_a_sessions_spans_newest_first_with_until_null_while_open():
    def step(conn):
        first = spans.start(conn, session_id="s-1", qualified="planner@proj-a",
                            binding_id=None, at=T0)
        spans.end(conn, first, at=T0 + 60)
        spans.start(conn, session_id="s-2", qualified="planner@proj-a", binding_id=None,
                    at=T0 + 60)
        spans.start(conn, session_id="s-1", qualified="reviewer", binding_id=None,
                    at=T0 + 600)

    written(step)
    assert name_of("s-1") == {"state": "up", "detail": None, "spans": [
        {"qualified": "reviewer", "from": T0 + 600, "until": None},
        {"qualified": "planner@proj-a", "from": T0, "until": T0 + 60}]}


def test_a_session_comms_never_bound_has_no_span():
    written(lambda conn: spans.start(conn, session_id="s-1", qualified=P, binding_id=None,
                                     at=T0))
    assert name_of("s-9") == {"state": "up", "detail": None, "spans": []}


def test_with_no_store_it_answers_up_and_empty_and_makes_no_file():
    assert name_of("s-1") == {"state": "up", "detail": None, "spans": []}
    assert not store.path().exists()
