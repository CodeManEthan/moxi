"""The page's reads of a window's readings, spend and periods, and the sessions' times,
find and context sort, through loopback's strict app as `test_page` drives it.

Times are fixed instants with their offsets, never the machine's zone.
"""

from __future__ import annotations

import asyncio

import pytest

from moxi_usage import models, store

from test_page import (T0, ask, fresh_handlers, get, many, names, ref, refs_of,  # noqa: F401
                       refused, served, turns, windows)
from test_reports import at, request, source, table

# --- times on since and until ----------------------------------------------------------------


@pytest.fixture
def hours(monkeypatch):
    """One Claude session with a request at each of 09:00, 10:00, 11:00 and 12:00 UTC on
    one day."""
    monkeypatch.setattr(models, "table", lambda *a, **k: table())
    conn = store.open_index()
    try:
        source(conn, "/p/h.jsonl", [request(f"h{n}", at(f"2026-10-01T{9 + n:02d}:00"))
                                    for n in range(4)], session_id="h", cwd="/w/app")
    finally:
        conn.close()


def test_a_time_on_since_and_until_cuts_at_that_instant(hours):
    def requests(**query):
        return get("/api/sessions", **query)["total"]["requests"]

    # since included, until excluded
    assert requests(since="2026-10-01T10:00:00+00:00", until="2026-10-01T12:00:00+00:00") == 2
    # the same instants written in another offset
    assert requests(since="2026-10-01T12:00:00+02:00", until="2026-10-01T14:00:00+02:00") == 2
    assert requests(since="2026-10-01T10:00:01Z") == 2
    body = get("/api/daily", since="2026-10-01T10:30:00+00:00", until="2026-10-01T11:30:00Z")
    assert (body["since"], body["until"]) == (at("2026-10-01T10:30"), at("2026-10-01T11:30"))
    assert body["total"]["requests"] == 1


def test_a_date_keeps_its_whole_day_beside_a_time(hours):
    assert get("/api/sessions", since="2026-10-01", until="2026-10-01",
               utc="true")["total"]["requests"] == 4
    assert get("/api/sessions", since="2026-10-01T11:00:00+00:00", until="2026-10-01",
               utc="true")["total"]["requests"] == 2


def test_a_time_with_no_offset_or_no_sense_is_refused(hours):
    assert "no offset" in refused("/api/sessions", since="2026-10-01T10:00:00")
    assert "is not a date" in refused("/api/daily", until="2026-10-01Tlate+00:00")
    assert "before --since" in refused("/api/sessions", since="2026-10-01T12:00:00+00:00",
                                       until="2026-10-01T10:00:00+00:00")
    # a time is at most 40 characters
    status, _ = ask_status("/api/daily", since="2026-10-01T10:00:00.000000+00:00" + "0" * 10)
    assert status == 400


def ask_status(path, **query):
    status, body = asyncio.run(ask(served(), path, query))
    return status, body


# --- find -------------------------------------------------------------------------------------


@pytest.fixture
def found(monkeypatch, names):
    """Four sessions: one with a typed name, two in folders and one under a project key,
    and a file with no session id."""
    monkeypatch.setattr(models, "table", lambda *a, **k: table())
    conn = store.open_index()
    try:
        source(conn, "/p/a.jsonl", [request("a1", T0, input_tokens=9000)], session_id="a",
               cwd="/w/one")
        source(conn, "/p/b.jsonl", [request("b1", T0 + 60, input_tokens=8000)],
               session_id="b", cwd="/w/Ledger-Page")
        source(conn, "/p/c.jsonl", [request("c1", T0 + 120, model="mystery-9")],
               session_id="c", cwd="/w/two", project="ledger")
        source(conn, "/p/loose.jsonl", [request("l1", T0 + 180)], session_id=None,
               cwd="/w/ledger-loose")
    finally:
        conn.close()
    names.held = {("claude", "a"): {"name": "Fix the LEDGER", "folder": "/w/one",
                                    "started": T0}}
    return names


def test_find_keeps_a_typed_name_a_folder_or_a_project_whatever_the_case(found):
    body = get("/api/sessions", q="ledger", utc="true")
    assert sorted((row["session_id"] or "", row["cwd"]) for row in body["rows"]) == [
        ("", "/w/ledger-loose"), ("a", "/w/one"), ("b", "/w/Ledger-Page"), ("c", "/w/two")]
    assert body["count"] == 4
    named = next(row for row in body["rows"] if row["session_id"] == "a")
    assert refs_of([named]) == [ref("claude", "a", name="Fix the LEDGER", work_dir="/w/one",
                                    started=T0, known=True)]
    assert [row["session_id"] for row in get("/api/sessions", q="  fix the ", utc="true")
            ["rows"]] == ["a"]
    assert get("/api/sessions", q="nowhere", utc="true")["count"] == 0


def test_find_sums_only_what_it_keeps_and_says_it_was_asked(found):
    whole = get("/api/sessions", utc="true")
    body = get("/api/sessions", q="page", utc="true")
    assert [row["session_id"] for row in body["rows"]] == ["b"]
    assert body["total"]["requests"] == 1
    assert body["total"]["cost"] == pytest.approx(body["rows"][0]["cost"])
    assert body["total"]["complete"] and body["unpriced_models"] == []
    assert {"name": "q", "value": "page"} in body["filters"]
    assert whole["unpriced_models"] == ["mystery-9"]
    # an unpriced session alone: no cost, and the model named
    only = get("/api/sessions", q="two", utc="true")
    assert only["total"]["cost"] is None and only["total"]["unknown"] == ["cost"]
    assert only["unpriced_models"] == ["mystery-9"] and not only["total"]["complete"]
    # nothing found: a total of nothing
    none = get("/api/sessions", q="nowhere", utc="true")
    assert none["total"]["requests"] == 0 and none["total"]["cost"] == 0


def test_find_asks_names_once_for_the_range_and_names_the_rows_from_that(found):
    get("/api/sessions", q="ledger", top="2", utc="true")
    assert found.asked == [[("claude", "a"), ("claude", "b"), ("claude", "c")]]


def test_find_needs_two_characters_and_takes_at_most_two_hundred(found):
    assert "2 characters" in refused("/api/sessions", q=" a ")
    status, _ = ask_status("/api/sessions", q="x" * 201)
    assert status == 400
    assert get("/api/sessions", q="x" * 200)["count"] == 0


def test_find_over_more_than_two_hundred_sessions_asks_in_chunks(monkeypatch, names):
    monkeypatch.setattr(models, "table", lambda *a, **k: table())
    conn = store.open_index()
    try:
        for n in range(205):
            source(conn, f"/p/s{n:03d}.jsonl", [request(f"r{n}", T0 + n)],
                   session_id=f"s{n:03d}", cwd="/w/app")
    finally:
        conn.close()
    names.held = {("claude", "s204"): {"name": "the last one"}}
    body = get("/api/sessions", q="last", utc="true")
    assert [row["session_id"] for row in body["rows"]] == ["s204"]
    assert [len(keys) for keys in names.asked] == [200, 5]
    assert body["rows"][0]["name"] == "the last one"


def test_an_answer_of_more_than_two_hundred_rows_is_named_in_chunks(monkeypatch, names):
    monkeypatch.setattr(models, "table", lambda *a, **k: table())
    conn = store.open_index()
    try:
        for n in range(205):
            source(conn, f"/p/s{n:03d}.jsonl", [request(f"r{n}", T0 + n)],
                   session_id=f"s{n:03d}", cwd="/w/app")
    finally:
        conn.close()
    names.held = {("claude", f"s{n:03d}"): {"name": f"n{n}"} for n in range(205)}
    body = get("/api/sessions", top="205", utc="true")
    assert [len(keys) for keys in names.asked] == [200, 5]
    assert all(row["known"] and row["name"] for row in body["rows"])


# --- the context sort -------------------------------------------------------------------------


def test_the_context_sort_orders_every_session_of_the_range(windows, monkeypatch):
    from moxi_usage import reports

    asked = []
    real = reports.session_context

    def counted(conn, harness, session_id, **kwargs):
        asked.append((harness, session_id))
        return real(conn, harness, session_id, **kwargs)

    monkeypatch.setattr(reports, "session_context", counted)
    body = get("/api/sessions", sort="context", top="1", utc="true")
    assert [row["session_id"] for row in body["rows"]] == ["th1"]
    # every session's context was read, once, to put the largest first
    assert sorted(asked) == [("claude", "s1"), ("claude", "s2"), ("claude", "s3"),
                             ("codex", "th1")]
    asked.clear()
    order = [row["session_id"] for row in
             get("/api/sessions", sort="context", order="asc", utc="true")["rows"]]
    # least first, and a session with no context last either way
    assert order == ["s2", "s1", "th1", "s3"]
    assert len(asked) == 4
    paged = [row["session_id"] for skip in (0, 2) for row in
             get("/api/sessions", sort="context", top="2", skip=str(skip), utc="true")["rows"]]
    assert paged == ["th1", "s1", "s2", "s3"]
