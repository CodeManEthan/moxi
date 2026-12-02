"""comms' page's `/api/senders` over a rig's record: who mailed one address over a span
of time, with a count each, and how many messages it wrote then.

The kit (the local-backend rig, the pinned date, `post`, the strict app) is
`test_page_messages.py`'s.
"""

from __future__ import annotations

import sys
import urllib.parse

import pytest
from conftest import wait_until

from moxi_comms import local_record, page

from test_page import run
from test_page_messages import (  # noqa: F401 -- fixtures, found by pytest by name
    MAIN, PLANNER, at, backend, fresh_log, get_with_query, post, prose, queued, today)

pytestmark = pytest.mark.skipif(not sys.platform.startswith("linux"),
                                reason="comms runs on Linux only")

REVIEWER = "reviewer@proj-a"
OTHER = "main@proj-b"


def read(**query) -> dict:
    status, body = run(get_with_query("/api/senders?" + urllib.parse.urlencode(query)))
    assert status == 200, body
    return body


def whole(when: float) -> int:
    return int(when)


def test_the_route_takes_a_name_and_a_span_and_answers_counts_with_no_mark():
    route = next(r for r in page.PAGE.routes if r.path == "/api/senders")
    assert route.kind == "read" and route.gateway is False
    assert list(route.query) == ["name", "since", "until"]
    assert route.query["name"].required and route.query["since"].required
    assert not route.query["until"].required
    assert list(route.returns) == ["state", "detail", "senders", "sent"]
    assert list(route.returns["senders"].items.items) == ["qualified", "count", "at"]
    assert all(out.mark is None for out in route.returns["senders"].items.items.values())


def test_each_author_with_its_count_and_newest_time_most_first(rig, today):
    post(rig, at(today, 1, 1), to=(MAIN,), by=PLANNER)
    post(rig, at(today, 1, 2), to=(MAIN,), by=REVIEWER)
    post(rig, at(today, 1, 3), to=(MAIN,), by=PLANNER)
    post(rig, at(today, 1, 4), to=(MAIN, OTHER), by=REVIEWER)
    newest = post(rig, at(today, 1, 5), to=(MAIN,), by=PLANNER)
    post(rig, at(today, 1, 6), to=(OTHER,), by=PLANNER)
    post(rig, at(today, 1, 7), to=(PLANNER,), by=MAIN)
    post(rig, at(today, 1, 8), to=(MAIN,), by=MAIN)
    assert newest
    assert read(name=MAIN, since=whole(at(today, 0, 0))) == {
        "state": "up", "detail": None, "sent": 2, "senders": [
            {"qualified": PLANNER, "count": 3, "at": at(today, 1, 5)},
            {"qualified": REVIEWER, "count": 2, "at": at(today, 1, 4)}]}


def test_only_the_span_is_counted_both_ends_kept(rig, today):
    post(rig, at(today, 1, 1), to=(MAIN,), by=PLANNER)
    post(rig, at(today, 1, 2), to=(MAIN,), by=REVIEWER)
    post(rig, at(today, 1, 3), to=(PLANNER,), by=MAIN)
    post(rig, at(today, 1, 4), to=(MAIN,), by=REVIEWER)
    post(rig, at(today, 1, 5), to=(MAIN,), by=PLANNER)
    body = read(name=MAIN, since=whole(at(today, 1, 2)), until=whole(at(today, 1, 4)))
    assert body["senders"] == [{"qualified": REVIEWER, "count": 2, "at": at(today, 1, 4)}]
    assert body["sent"] == 1


def test_the_read_stops_at_until_and_never_reads_the_mail_after_it(rig, today, monkeypatch):
    before = [post(rig, at(today, 1, m), to=(MAIN,), by=PLANNER) for m in (1, 2)]
    after = [post(rig, at(today, 1, m), to=(MAIN,), by=REVIEWER) for m in (3, 4, 5)]
    seen: list[str] = []
    message_of = local_record.LocalRecord._message

    def spied(row):
        seen.append(str(row[0]))
        return message_of(row)

    monkeypatch.setattr(local_record.LocalRecord, "_message", staticmethod(spied))
    body = read(name=MAIN, since=whole(at(today, 0, 0)), until=whole(at(today, 1, 2)))
    assert body["senders"] == [{"qualified": PLANNER, "count": 2, "at": at(today, 1, 2)}]
    assert {m.id for m in before} <= set(seen)
    assert not set(seen) & {m.id for m in after}


def test_ties_go_to_the_newest_then_by_name(rig, today):
    post(rig, at(today, 1, 1), to=(MAIN,), by=REVIEWER)
    post(rig, at(today, 1, 2), to=(MAIN,), by=PLANNER)
    post(rig, at(today, 1, 3), to=(MAIN,), by=OTHER)
    post(rig, at(today, 1, 3), to=(MAIN,), by="builder-1@proj-a")
    body = read(name=MAIN, since=whole(at(today, 0, 0)))
    assert [s["qualified"] for s in body["senders"]] == [
        "builder-1@proj-a", OTHER, PLANNER, REVIEWER]


def test_withdrawn_mail_and_prose_are_not_counted(rig, today):
    kept = post(rig, at(today, 1, 1), to=(MAIN,), by=PLANNER)
    taken = post(rig, at(today, 1, 2), to=(MAIN,), by=PLANNER)
    mine = post(rig, at(today, 1, 3), to=(PLANNER,), by=MAIN)
    prose(rig, at(today, 1, 4), f"{MAIN} just words")
    assert wait_until(lambda: queued(taken.id) and queued(mine.id, PLANNER))
    rig.daemon.books.withdraw(taken.id)
    rig.daemon.books.withdraw(mine.id)
    assert kept
    body = read(name=MAIN, since=whole(at(today, 0, 0)))
    assert body["senders"] == [{"qualified": PLANNER, "count": 1, "at": at(today, 1, 1)}]
    assert body["sent"] == 0


def test_the_operators_mail_counts_under_the_operators_name(rig, today):
    rig.clock.t = at(today, 1, 1)
    rig.post_as_operator([MAIN], "from the desk")
    body = read(name=MAIN, since=whole(at(today, 0, 0)))
    assert [s["count"] for s in body["senders"]] == [1]
    assert body["senders"][0]["qualified"] != MAIN


def test_a_name_nobody_mailed_answers_up_and_empty(rig, today):
    post(rig, at(today, 1, 1), to=(OTHER,), by=PLANNER)
    assert read(name=MAIN, since=whole(at(today, 0, 0))) == {
        "state": "up", "detail": None, "senders": [], "sent": 0}


@pytest.mark.parametrize("query", [
    {"name": MAIN, "since": 100, "until": 99},
    {"name": "", "since": 100},
    {"name": MAIN, "since": -1},
])
def test_a_span_the_page_never_sends_is_refused(query):
    body = read(**query)
    assert body["state"] == "error" and body["senders"] == [] and body["sent"] == 0
