"""The name read of rounds' page: the rounds one agent's name leads or builds in, their
events in a span and the operator's open questions asked in it that are the name's,
read through loopback's strict app on `page_kit`'s rounds."""

from __future__ import annotations

import threading
import time

import pytest

import page_kit
from page_kit import BUSY, FRESH, SMALL
from test_page import conforms, loopback, run

ph = pytest.importorskip("moxi_rounds.pagehandlers")
page = pytest.importorskip("moxi_rounds.page")
from moxi_rounds import (asking, by_name, leads, open_builds, opening,  # noqa: E402
                         step_workers)

LONG_AGO = "2000-01-01T00:00:00Z"
LEAD = "kestrel-lead@kestrel"


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    monkeypatch.setattr(ph, "BOARD", ph.Board())
    # A slow machine finishes a small kit's gather inside the wait.
    monkeypatch.setattr(ph, "ANSWER_WITHIN_S", 60.0)
    monkeypatch.setattr(ph, "FIRST_ROWS_AFTER_S", 60.0)
    monkeypatch.setattr(ph, "_logged", set())
    monkeypatch.setattr(ph, "_current", None)
    yield


@pytest.fixture
def kit(tmp_path, capsys):
    rounds_dir = page_kit.seed(tmp_path / "notes")
    capsys.readouterr()
    return rounds_dir


def named(**query) -> dict:
    [_, (status, value)] = run(("/api/rounds", None), ("/api/name", query))
    assert status == 200, value
    lb = loopback()
    assert conforms(value, lb.Out("table", items=page.NAMED))
    assert value["state"] == "up", value
    return value


def _round(value: dict, name: str) -> dict:
    return next(one for one in value["rounds"] if one["round"] == name)


def test_a_builder_reads_the_rounds_it_builds_in_with_their_stages_events_and_step(kit):
    value = named(name="builder-1", since=LONG_AGO)
    assert [one["round"] for one in value["rounds"]] == [BUSY]
    busy = _round(value, BUSY)
    assert (busy["leads"], busy["stages"], busy["ended"]) == (False, ["B1", "B2"], None)
    assert busy["step"] is not None
    assert {one["stage"] for one in value["events"]} == {"B1", "B2"}
    words = [one["words"] for one in value["events"]]
    assert "commissioned" in words and "dropped" in words and "CI red" in words
    assert all(one["round"] == BUSY for one in value["events"])
    assert value["questions"] == []
    small = named(name="builder-2", since=LONG_AGO)
    assert [(one["round"], one["stages"]) for one in small["rounds"]] == [(SMALL, ["B1"])]


def test_while_the_first_board_is_read_the_name_read_says_so_at_once(kit, monkeypatch):
    started, go = threading.Event(), threading.Event()
    real = open_builds.read

    def read(*args, **kwargs):
        started.set()
        go.wait(30)
        return real(*args, **kwargs)

    monkeypatch.setattr(open_builds, "read", read)
    gather = threading.Thread(target=ph.BOARD.current)
    gather.start()
    try:
        assert started.wait(30)
        began = time.monotonic()
        [(status, value)] = run(("/api/name", {"name": "builder-1", "since": LONG_AGO}))
        took = time.monotonic() - began
        assert not go.is_set() and ph.BOARD.value is None
    finally:
        go.set()
        gather.join(30)
    assert status == 200 and took < 1
    lb = loopback()
    assert conforms(value, lb.Out("table", items=page.NAMED))
    assert (value["state"], value["detail"]) == ("error", ph.STILL_READING)
    assert value["rounds"] == value["events"] == value["questions"] == []
    assert [one["round"] for one in named(name="builder-1", since=LONG_AGO)["rounds"]] == [BUSY]


def test_a_later_build_worker_mark_moves_the_stage_to_the_new_builder(kit):
    step_workers.mark(BUSY, "build", stage="B1", worker="builder-2", by="lead")

    current = _round(named(name="builder-2", since=LONG_AGO), BUSY)
    former = _round(named(name="builder-1", since=LONG_AGO), BUSY)

    assert current["stages"] == ["B1"]
    assert former["stages"] == ["B2"]


def test_a_lead_reads_every_event_of_its_rounds_and_their_open_questions(kit):
    leads.mark(BUSY, LEAD, by="planner")
    value = named(name=LEAD, since=LONG_AGO)
    busy = _round(value, BUSY)
    assert (busy["leads"], busy["stages"]) == (True, [])
    assert {one["words"] for one in value["events"]} >= {"round opened", "question asked",
                                                          "commissioned", "lead changed"}
    times = [by_name.when(one["at"]) for one in value["events"]]
    assert times == sorted(times)
    assert [(one["holder"], one["id"]) for one in value["questions"]] == [
        (BUSY, "Q1"), (BUSY, "Q2")]
    assert value["questions"][0]["options"] == [{"key": "old", "text": "the old name"},
                                                {"key": "new", "text": "the new name"}]


def test_a_name_matches_only_in_the_form_rounds_stores_it(kit):
    leads.mark(BUSY, LEAD, by="planner")
    assert named(name="kestrel-lead", since=LONG_AGO)["rounds"] == []
    assert named(name="Builder-1", since=LONG_AGO)["rounds"] == []


def test_the_questions_a_name_asked_are_its_own_where_rounds_records_the_asker(kit):
    value = named(name="scout", since=LONG_AGO)
    assert value["rounds"] == [] and value["events"] == []
    asked = [(one["holder"], one["id"]) for one in value["questions"]]
    assert sorted(asked) == sorted([(BUSY, "Q1"), (BUSY, "Q2"), ("kestrel", "P1")])
    # Oldest asked first; asked at one time, by holder, then id.
    order = [(by_name.when(one["at"]), one["holder"], one["id"]) for one in value["questions"]]
    assert order == sorted(order)


def test_only_what_falls_in_the_span_is_read(kit):
    leads.mark(FRESH, LEAD, by="planner")
    asking.ask(FRESH, "Which day does the ledger close?", by="scout",
               origin=page_kit.PTR, at="2001-06-01T12:00:00Z")
    opening.open_round("kestrel/older", description="an older round", by="planner",
                       lead=LEAD, at="2001-06-01T11:00:00Z")
    early = named(name=LEAD, since="2001-06-01T00:00:00Z", until="2001-06-01T12:00:00+00:00")
    assert {one["round"] for one in early["rounds"]} == {FRESH, "kestrel/older"}
    assert [(one["round"], one["words"]) for one in early["events"]] == [
        ("kestrel/older", "round opened"), (FRESH, "question asked")]
    assert [(one["holder"], one["id"]) for one in early["questions"]] == [(FRESH, "Q1")]
    before = named(name=LEAD, since=LONG_AGO, until="2001-06-01T11:59:59Z")
    assert before["questions"] == []
    later = named(name=LEAD, since="2001-06-02T00:00:00Z", until="2001-06-03T00:00:00Z")
    assert later["events"] == [] and later["questions"] == []
    # A build commissioned after the span's end is not the builder's in it.
    assert named(name="builder-1", since=LONG_AGO, until="2001-01-01T00:00:00Z")["rounds"] == []


def test_a_build_ended_before_the_span_is_not_held_in_it(kit):
    value = named(name="builder-1", since="2999-01-01T00:00:00Z")
    # B1 is still open, so its builder holds it; B2 was dropped before the span.
    assert _round(value, BUSY)["stages"] == ["B1"]
    assert value["events"] == []


def test_a_round_that_ended_in_the_span_is_read_with_how_it_ended(kit):
    opening.open_round("kestrel/shelf", description="a shelf", by="planner", lead=LEAD)
    page_kit.append(kit / "shelf", "round.closed")
    value = named(name=LEAD, since=LONG_AGO)
    shelf = _round(value, "kestrel/shelf")
    assert shelf["step"] is None
    assert shelf["ended"]["how"] == "closed" and shelf["ended"]["at"]
    assert named(name=LEAD, since="2999-01-01T00:00:00Z")["rounds"] == []


def test_events_past_the_most_are_counted_not_carried(kit, monkeypatch):
    monkeypatch.setattr(by_name, "EVENTS_MAX", 2)
    leads.mark(BUSY, LEAD, by="planner")
    value = named(name=LEAD, since=LONG_AGO)
    assert len(value["events"]) == 2 and value["older"] > 0
    assert value["events"][-1]["words"] == "lead changed"


def test_a_time_with_no_zone_is_read_as_utc(kit):
    opening.open_round("kestrel/older", description="an older round", by="planner",
                       lead=LEAD, at="2001-06-01T11:00:00Z")
    held = named(name=LEAD, since="2001-06-01T11:00:00", until="2001-06-01T11:00:00")
    # Only the round opened falls on that one instant, read as UTC.
    assert [one["words"] for one in held["events"]] == ["round opened"]
    assert named(name=LEAD, since="2001-06-01T11:00:01", until="2001-06-01T12:00:00")["events"] == []
    # The refusal asks for a time, not for its zone, since a time with none is read.
    [(status, value)] = run(("/api/name", {"name": LEAD, "since": "yesterday"}))
    assert status == 400 and "not an ISO time" in str(value), value


@pytest.mark.parametrize("query, key", [
    ({"since": LONG_AGO}, "name"), ({"name": "builder-1"}, "since"),
    ({"name": "builder-1", "since": "yesterday"}, "since"),
    ({"name": "builder-1", "since": LONG_AGO, "until": "2001-13-01"}, "until")])
def test_a_name_query_that_cant_be_read_is_refused(kit, query, key):
    [(status, value)] = run(("/api/name", query))
    assert status == 400, value
    assert key in str(value)


def test_the_name_read_is_a_desk_read_and_marks_rounds_words():
    route = next(one for one in page.PAGE.routes if one.path == "/api/name")
    assert route.kind == "read" and not route.gateway
    assert page.NAMED_EVENT.items["words"].mark == "scrub"
    step = page.NAMED_ROUND.items["step"].items
    assert (step["step"].mark, step["state"].mark) == ("scrub", "scrub")
    entry = page.NAMED["questions"].items.items
    assert (entry["text"].mark, entry["options"].items.items["text"].mark) == ("scrub", "scrub")
    assert {page.NAMED_ROUND.items[key].mark for key in ("round", "project")} == {None}


def test_a_time_is_read_as_an_instant():
    assert by_name.when("2026-11-04T10:44:00Z") == by_name.when("2026-11-04T11:44:00+01:00")
    assert by_name.when("2026-11-04T10:44:00") == by_name.when("2026-11-04T10:44:00Z")
    assert by_name.when("soon") is None and by_name.when(None) is None
