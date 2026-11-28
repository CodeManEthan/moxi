"""The page's reads of a window's readings, spend and periods, and the sessions' times,
find and context sort, through loopback's strict app as `test_page` drives it.

Times are fixed instants with their offsets, never the machine's zone.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from moxi_usage import api, limits, models, readings, spend, store
from moxi_usage.readings import Reading
from moxi_usage.settings import Override

from test_page import (T0, ask, fresh_handlers, get, many, names, ref, refs_of,  # noqa: F401
                       refused, served, turns, windows)
from conftest import write_config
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


def test_find_keeps_a_typed_name_a_cwd_or_a_project_whatever_the_case(found):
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


def test_find_keeps_the_work_dir_a_row_shows_where_the_sessions_module_gives_one(found):
    found.held[("claude", "b")] = {"folder": "/visible/Shown-Here", "started": T0 + 60}
    body = get("/api/sessions", q="shown-here", utc="true")
    assert [(row["session_id"], row["folder"], row["cwd"]) for row in body["rows"]] == [
        ("b", "/visible/Shown-Here", "/w/Ledger-Page")]
    # the index's cwd still finds it
    assert [row["session_id"] for row in get("/api/sessions", q="ledger-page",
                                             utc="true")["rows"]] == ["b"]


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


# --- a window's readings and paces --------------------------------------------------------------

HOUR = 3600.0
#: The clock of the readings tests: three hours after the week's newest reading.
NOW = at("2026-10-08T09:00")
#: The week's reset; it opened seven days before.
RESET = at("2026-10-08T23:00")
WEEK = readings.SEVEN_DAY
FIVE = readings.FIVE_HOUR
CLAUDE = readings.PLAN_LIMIT


@pytest.fixture
def clock(monkeypatch):
    """The page's reads see `NOW` on the clock."""
    monkeypatch.setattr(limits, "time", SimpleNamespace(time=lambda: NOW))


def put(*found: Reading) -> None:
    conn = readings.open_store()
    try:
        readings.store(conn, found, now=NOW, days=8)
    finally:
        conn.close()


def week(used: float | None, when: str, *, resets: float = RESET) -> Reading:
    return Reading("claude", CLAUDE, WEEK, "secondary", used, resets, at(when),
                   "session-usage", "s1")


def five(used: float, ago_s: float, *, resets_in_s: float = 2 * HOUR) -> Reading:
    return Reading("codex", "codex", FIVE, "primary", used, NOW + resets_in_s, NOW - ago_s,
                   "rollout", "thread-1")


@pytest.fixture
def a_week(clock):
    """A week three hours after its newest reading: 62% at 06:00, as it was at 05:00,
    and 50% a day before 06:00, then 52% an hour later."""
    put(week(10, "2026-10-02T12:00"), week(50, "2026-10-07T06:00"),
        week(52, "2026-10-07T07:00"), week(62, "2026-10-08T05:00"),
        week(62, "2026-10-08T06:00"))


def paces(body) -> dict:
    return {pace["basis"]: pace for pace in body["paces"]}


def test_a_windows_readings_are_its_periods_oldest_first_with_the_newest_level(a_week):
    body = get("/api/readings", harness="claude", limit_id=CLAUDE, minutes=str(WEEK))
    assert (body["now"], body["used_percent"], body["at"]) == (NOW, 62.0,
                                                               "2026-10-08T06:00:00Z")
    assert (body["opened"], body["resets_at"]) == ("2026-10-01T23:00:00Z",
                                                   "2026-10-08T23:00:00Z")
    assert [(r["at"][:16], r["used_percent"]) for r in body["readings"]] == [
        ("2026-10-02T12:00", 10.0), ("2026-10-07T06:00", 50.0), ("2026-10-07T07:00", 52.0),
        ("2026-10-08T05:00", 62.0), ("2026-10-08T06:00", 62.0)]
    assert body["level_since"] == "2026-10-08T05:00:00Z"
    assert body["recent_minutes"] == 60
    # what is left over the hours from the newest reading to the reset: 38 over 17
    assert body["needed_per_hour"] == pytest.approx(38 / 17)


def test_the_day_and_window_paces_run_from_the_newest_reading_not_from_now(a_week):
    found = paces(get("/api/readings", harness="claude", limit_id=CLAUDE,
                      minutes=str(WEEK)))
    day = found["day"]
    assert (day["from"], day["since"], day["readings"]) == ("newest", "2026-10-07T06:00:00Z",
                                                            4)
    assert day["per_hour"] == pytest.approx(0.5)
    # 62 + 0.5 x 17 hours from the newest reading; from now it would be 62 + 0.5 x 14
    assert day["at_reset"] == pytest.approx(70.5)
    assert (day["full_at"], day["reason"]) == (None, "resets first")
    window = found["window"]
    assert (window["from"], window["since"], window["readings"]) == (
        "newest", "2026-10-01T23:00:00Z", 5)
    assert window["per_hour"] == pytest.approx(62 / 151)
    assert window["at_reset"] == pytest.approx(62 + 62 / 151 * 17)


def test_the_recent_pace_runs_from_now_and_says_when_it_has_too_few_readings(a_week):
    recent = paces(get("/api/readings", harness="claude", limit_id=CLAUDE,
                       minutes=str(WEEK)))["recent"]
    assert recent == {"basis": "recent", "from": "now", "since": None, "per_hour": None,
                      "at_reset": None, "full_at": None, "readings": 0,
                      "reason": "0 readings of this period in the last 60 minutes; a "
                                "projection needs 3"}


@pytest.fixture
def filling(clock):
    """A Codex five-hour window that opened three hours ago, at 20, 40 and 60% fifty,
    thirty and ten minutes ago, resetting in two hours."""
    put(five(20, 50 * 60), five(40, 30 * 60), five(60, 10 * 60))


def test_the_recent_pace_is_the_rows_projection_and_its_fill_time(filling):
    body = get("/api/readings", harness="codex", limit_id="codex", minutes=str(FIVE))
    recent = paces(body)["recent"]
    assert recent["from"] == "now" and recent["readings"] == 3
    assert recent["per_hour"] == pytest.approx(60.0)
    assert recent["since"] == limits.iso(NOW - 50 * 60)
    assert recent["at_reset"] == 100.0
    row = next(r for r in limits.limits(harness="codex", now=NOW, pull=False).rows
               if r.window_minutes == FIVE)
    assert recent["full_at"] == limits.iso(row.full_at) == limits.iso(NOW + 30 * 60)
    assert recent["reason"] is None
    # with no reading a day old the day pace starts where the window opened, from 0
    day, window = paces(body)["day"], paces(body)["window"]
    assert day["since"] == window["since"] == limits.iso(NOW - 3 * HOUR)
    assert day["per_hour"] == pytest.approx(60 / (170 / 60))
    assert day["at_reset"] == 100.0
    assert day["full_at"] == limits.iso(NOW - 600 + 40 / (60 / (170 / 60)) * HOUR)
    assert day["reason"] is None and day["readings"] == 3


def test_recent_minutes_come_from_the_setting(filling):
    write_config("[limits]\nprojection_minutes = 20\n")
    body = get("/api/readings", harness="codex", limit_id="codex", minutes=str(FIVE))
    assert body["recent_minutes"] == 20
    assert paces(body)["recent"]["readings"] == 1


def test_a_window_whose_start_is_unknown_has_no_day_or_window_pace(clock):
    put(five(0, 600))
    body = get("/api/readings", harness="codex", limit_id="codex", minutes=str(FIVE))
    assert body["opened"] is None
    for basis in ("day", "window"):
        pace = paces(body)[basis]
        assert (pace["per_hour"], pace["at_reset"], pace["since"], pace["reason"]) == (
            None, None, None, "when the window opened is unknown")


def test_a_flat_day_is_not_rising_and_lands_where_it_stands(clock):
    put(week(62, "2026-10-07T06:00"), week(62, "2026-10-08T06:00"))
    day = paces(get("/api/readings", harness="claude", limit_id=CLAUDE,
                    minutes=str(WEEK)))["day"]
    assert (day["per_hour"], day["at_reset"], day["full_at"], day["reason"]) == (
        0.0, 62.0, None, "not rising")


def test_a_window_with_no_fresh_row_is_refused_as_the_opened_window_is(clock, monkeypatch):
    query = {"harness": "claude", "limit_id": CLAUDE, "minutes": str(WEEK)}
    assert "no fresh reading" in refused("/api/readings", **query)       # no store
    put(week(40, "2026-10-08T06:00", resets=NOW - HOUR))                 # reset passed
    assert "no fresh reading" in refused("/api/readings", **query)
    put(week(40, "2026-10-08T07:00"))
    assert get("/api/readings", **query)["used_percent"] == 40.0
    monkeypatch.setattr(limits, "_turns_available", lambda: False)       # Claude, no turns
    assert "no fresh reading" in refused("/api/readings", **query)
    assert "1 or more" in refused("/api/readings", **{**query, "minutes": "0"})


def test_the_api_answers_what_the_route_does(a_week):
    found = api.readings("claude", CLAUDE, WEEK, now=NOW)
    assert found.as_dict() == get("/api/readings", harness="claude", limit_id=CLAUDE,
                                  minutes=str(WEEK))
    assert api.readings("claude", "nothing", WEEK, now=NOW) is None
    with pytest.raises(ValueError, match="not a harness with limits"):
        api.readings("opencode", "x", WEEK, now=NOW)


# --- what a point costs ---------------------------------------------------------------------

MINUTE = 60.0


def codex_requests(*found: tuple[float, int], model: str = "m-a") -> None:
    """Codex requests, each `(seconds before NOW, output tokens)` and no input, so each
    costs its output at m-a's $15 a million."""
    conn = store.open_index()
    try:
        source(conn, "/c/spend.jsonl",
               [request(f"q{n}", NOW - ago, harness="codex", model=model, input_tokens=0,
                        output=output) for n, (ago, output) in enumerate(found)],
               lane="codex", harness="codex", session_id="spend", cwd="/w/app")
    finally:
        conn.close()


@pytest.fixture
def climbing(clock, monkeypatch):
    """A Codex five-hour window that opened three hours before NOW: climbs of 4, 5 and 3
    points, then a rise of 1 that makes no climb, the newest reading at 14% ten minutes
    ago; output spent before the first reading, in each climb, in the tail and after the
    newest reading; and a Claude request the Codex window does not count."""
    monkeypatch.setattr(models, "table", lambda *a, **k: table())
    put(*(five(used, ago * MINUTE) for used, ago in (
        (1, 170), (5, 140), (7, 110), (10, 80), (12, 50), (13, 20), (14, 10))))
    codex_requests((175 * MINUTE, 100_000), (150 * MINUTE, 1_200_000),
                   (100 * MINUTE, 4_500_000), (60 * MINUTE, 600_000), (15 * MINUTE, 400_000),
                   (5 * MINUTE, 999_999))
    conn = store.open_index()
    try:
        source(conn, "/p/claude.jsonl", [request("cl", NOW - 100 * MINUTE, output=7_000_000)],
               session_id="claude-one")
    finally:
        conn.close()


CODEX = {"harness": "codex", "limit_id": "codex", "minutes": str(FIVE)}


def test_typical_is_the_window_so_far_over_its_newest_percent(climbing):
    body = get("/api/per-percent", **CODEX)
    assert (body["used_percent"], body["left"], body["at"]) == (14.0, 86.0,
                                                               limits.iso(NOW - 600))
    assert body["opened"] == limits.iso(NOW - 3 * HOUR)
    # from the window's start up to the newest reading; not after it, and not Claude's
    assert body["spent"] == {"output": 6_800_000, "cost": pytest.approx(102.0),
                             "complete": True}
    assert body["typical"] == {"output": pytest.approx(6_800_000 / 14),
                               "cost": pytest.approx(102 / 14), "complete": True}
    assert body["typical_reason"] is None
    assert "this machine" in body["note"]


def test_climbs_are_cut_at_three_points_and_give_the_range(climbing):
    body = get("/api/per-percent", **CODEX)
    assert body["climb_count"] == 3
    assert [(c["from"], c["to"], c["points"], c["output"]) for c in body["climbs"]] == [
        (limits.iso(NOW - 170 * MINUTE), limits.iso(NOW - 140 * MINUTE), 4.0, 1_200_000),
        (limits.iso(NOW - 140 * MINUTE), limits.iso(NOW - 80 * MINUTE), 5.0, 4_500_000),
        (limits.iso(NOW - 80 * MINUTE), limits.iso(NOW - 20 * MINUTE), 3.0, 600_000)]
    assert body["low"] == {"output": pytest.approx(200_000), "cost": pytest.approx(3.0),
                           "complete": True}
    assert body["high"] == {"output": pytest.approx(900_000), "cost": pytest.approx(13.5),
                            "complete": True}
    assert body["range_reason"] is None
    buys = body["buys"]
    assert buys["typical"]["output"] == pytest.approx(86 * 6_800_000 / 14)
    assert (buys["low"]["output"], buys["high"]["cost"]) == (
        pytest.approx(86 * 200_000), pytest.approx(86 * 13.5))


def test_one_climb_gives_no_range_and_says_how_many(clock, monkeypatch):
    monkeypatch.setattr(models, "table", lambda *a, **k: table())
    put(five(1, 100 * MINUTE), five(5, 60 * MINUTE), five(6, 10 * MINUTE))
    codex_requests((80 * MINUTE, 1_000_000))
    body = get("/api/per-percent", **CODEX)
    assert body["climb_count"] == 1
    assert body["low"] == body["high"] == {"output": None, "cost": None, "complete": True}
    assert body["range_reason"] == ("1 climb of 3 points or more in this window; a range "
                                    "needs 2")
    assert body["buys"]["low"]["output"] is None
    assert body["typical"]["output"] == pytest.approx(1_000_000 / 6)


def test_an_unpriced_sum_makes_its_rate_incomplete(climbing):
    codex_requests((120 * MINUTE, 50_000), model="mystery-9")
    body = get("/api/per-percent", **CODEX)
    assert body["climbs"][1]["complete"] is False
    assert body["climbs"][1]["cost"] == pytest.approx(67.5)
    assert body["spent"]["complete"] is False and body["typical"]["complete"] is False
    # high is the unpriced climb; low is another, whose sum is whole
    assert body["high"]["complete"] is False and body["buys"]["high"]["complete"] is False
    assert body["low"]["complete"] is True and body["buys"]["low"]["complete"] is True


def test_low_and_high_are_each_one_climbs_output_and_cost(clock, monkeypatch):
    """The climb with the least output a point is dearer a point than the one with the
    most: each of low and high keeps its own climb's cost, not the other's."""
    monkeypatch.setattr(models, "table", lambda *a, **k: table())
    put(five(1, 100 * MINUTE), five(5, 60 * MINUTE), five(10, 10 * MINUTE))
    conn = store.open_index()
    try:
        for name, ago, output, model in (("dear", 80, 2_000_000, "m-a"),
                                         ("cheap", 30, 4_000_000, "m-b")):
            source(conn, f"/c/{name}.jsonl",
                   [request(name, NOW - ago * MINUTE, harness="codex", model=model,
                            input_tokens=0, output=output)],
                   lane="codex", harness="codex", session_id=name, cwd="/w/app")
    finally:
        conn.close()
    body = get("/api/per-percent", **CODEX)
    assert [(c["points"], c["output"]) for c in body["climbs"]] == [(4.0, 2_000_000),
                                                                    (5.0, 4_000_000)]
    # 500,000 a point at $15 a million, and 800,000 a point at $5 a million
    assert body["low"] == {"output": pytest.approx(500_000), "cost": pytest.approx(7.5),
                           "complete": True}
    assert body["high"] == {"output": pytest.approx(800_000), "cost": pytest.approx(4.0),
                            "complete": True}
    assert body["buys"]["low"]["cost"] == pytest.approx(90 * 7.5)


def test_a_per_model_cap_has_no_spend(clock, monkeypatch):
    monkeypatch.setattr(models, "table", lambda *a, **k: table())
    put(Reading("codex", "codex_other", FIVE, "primary", 20, NOW + 2 * HOUR,
                NOW - 600, "rollout", "thread-1"),
        Reading("codex", "codex_other", FIVE, "primary", 10, NOW + 2 * HOUR,
                NOW - 1200, "rollout", "thread-1"))
    codex_requests((15 * MINUTE, 1_000_000))
    body = get("/api/per-percent", harness="codex", limit_id="codex_other",
               minutes=str(FIVE))
    assert body["spent"] is None and body["climbs"] == [] and body["climb_count"] == 0
    assert body["typical"] == {"output": None, "cost": None, "complete": True}
    assert body["typical_reason"] == body["range_reason"] == (
        "spend is summed only against the harness's main limit")
    assert body["left"] == 80.0


def test_with_no_index_nothing_is_summed_and_none_is_made(clock):
    put(five(1, 100 * MINUTE), five(5, 60 * MINUTE))
    body = get("/api/per-percent", **CODEX)
    assert body["spent"] is None and "no token index" in body["typical_reason"]
    assert not store.index_path().exists()


def test_a_window_with_no_start_has_no_typical_rate(clock, monkeypatch):
    monkeypatch.setattr(models, "table", lambda *a, **k: table())
    codex_requests((15 * MINUTE, 1_000_000))
    put(five(0, 600))
    body = get("/api/per-percent", **CODEX)
    assert (body["spent"], body["typical_reason"]) == (None, "when the window opened is "
                                                             "unknown")


def test_per_percent_is_refused_as_readings_is_and_the_api_answers_the_route(climbing):
    assert "no fresh reading" in refused("/api/per-percent", harness="claude",
                                         limit_id=CLAUDE, minutes=str(WEEK))
    assert api.per_percent("codex", "codex", FIVE, now=NOW).as_dict() == get(
        "/api/per-percent", **CODEX)


# --- a window's periods ---------------------------------------------------------------------


@pytest.fixture
def stepped(clock, monkeypatch):
    """A Codex five-hour window that opened three hours before NOW, with a reading of the
    period before it, and Codex output in it and in the four before it: before and after
    each earlier period's point three hours in, and a Claude request in the last one."""
    monkeypatch.setattr(models, "table", lambda *a, **k: table())
    put(five(20, 600), five(30, 300),
        Reading("codex", "codex", FIVE, "primary", 50, NOW - 3 * HOUR, NOW - 4 * HOUR,
                "rollout", "thread-1"))
    codex_requests((2 * HOUR, 100_000), (7 * HOUR, 200_000), (4 * HOUR, 300_000),
                   (12 * HOUR, 400_000), (17 * HOUR, 500_000))
    conn = store.open_index()
    try:
        source(conn, "/p/claude.jsonl", [request("cl", NOW - 6 * HOUR, input_tokens=0,
                                                 output=1_000_000)], session_id="claude-one")
    finally:
        conn.close()


def by(found, harness="codex"):
    return next(item for item in found if item["harness"] == harness)


def test_periods_step_back_from_the_windows_start_the_current_first(stepped):
    body = get("/api/periods", **CODEX, count="5")
    assert [(p["opened"], p["resets_at"], p["open"]) for p in body["periods"]] == [
        (limits.iso(NOW - (3 + 5 * k) * HOUR), limits.iso(NOW + (2 - 5 * k) * HOUR), k == 0)
        for k in range(5)]
    assert [by(p["by_harness"])["output"] for p in body["periods"]] == [
        100_000, 500_000, 400_000, 500_000, 0]
    assert by(body["periods"][1]["by_harness"], "claude")["output"] == 1_000_000
    assert by(body["periods"][1]["by_harness"])["cost"] == pytest.approx(7.5)
    assert [p["used_percent"] for p in body["periods"]] == [30.0, 50.0, None, None, None]
    assert body["history_days"] == 8.0 and body["reason"] is None


def test_each_earlier_period_is_summed_up_to_this_ones_elapsed_point(stepped):
    body = get("/api/periods", **CODEX, count="5")
    assert body["elapsed_s"] == 3 * HOUR
    assert [by(p["to_elapsed"])["output"] for p in body["periods"]] == [
        100_000, 200_000, 400_000, 500_000, 0]


def test_usual_is_the_median_of_the_closed_periods_and_needs_three(stepped):
    usual = by(get("/api/periods", **CODEX, count="5")["usual"])
    assert usual == {"harness": "codex", "cost": pytest.approx(6.75),
                     "output": pytest.approx(450_000),
                     "cost_to_elapsed": pytest.approx(4.5),
                     "output_to_elapsed": pytest.approx(300_000)}
    assert get("/api/periods", **CODEX, count="3")["usual"] is None


def test_a_period_before_the_oldest_reading_is_projected(stepped):
    assert get("/api/periods", **CODEX, count="2")["projected"] is False
    assert get("/api/periods", **CODEX, count="3")["projected"] is True
    assert len(get("/api/periods", **CODEX)["periods"]) == 13


def test_periods_of_a_per_model_cap_sum_nothing(clock):
    put(Reading("codex", "codex_other", FIVE, "primary", 20, NOW + 2 * HOUR, NOW - 600,
                "rollout", "thread-1"),
        Reading("codex", "codex_other", FIVE, "primary", 10, NOW + 2 * HOUR, NOW - 1200,
                "rollout", "thread-1"))
    body = get("/api/periods", harness="codex", limit_id="codex_other", minutes=str(FIVE))
    assert body["usual"] is None and body["reason"] == (
        "spend is summed only against the harness's main limit")
    assert all(p["by_harness"] is None and p["to_elapsed"] is None
               for p in body["periods"])


def test_periods_are_refused_with_no_start_or_a_count_out_of_range(stepped, clock):
    from moxi_usage import page

    assert "1 or more" in refused("/api/periods", **CODEX, count="0")
    status, _ = ask_status("/api/periods", **CODEX, count="54")
    assert status == 400
    assert page.PERIODS_MAX == spend.PERIODS_MAX
    with pytest.raises(ValueError, match="1 to 53"):
        api.periods("codex", "codex", FIVE, count=54, now=NOW)
    assert api.periods("codex", "codex", FIVE, count=4, now=NOW).as_dict() == get(
        "/api/periods", **CODEX, count="4")


def test_a_window_with_no_start_has_no_periods(clock):
    put(five(0, 600))
    assert "when it opened is unknown" in refused("/api/periods", **CODEX)


def test_a_higher_percent_in_the_tie_window_is_every_reads_percent_and_a_periods(clock):
    """A Claude week at 40% ten minutes ago and a lagging 38% a minute ago: the 40% wins
    within the tie window, in limits, readings, per-percent and the current period alike;
    the week before, read at its newest reading, keeps its higher 55% the same way."""
    before = RESET - 7 * 24 * HOUR
    put(week(10, "2026-10-02T12:00"), week(40, "2026-10-08T08:50"),
        week(38, "2026-10-08T08:59"), week(55, "2026-10-01T20:00", resets=before),
        week(54, "2026-10-01T20:05", resets=before))
    query = {"harness": "claude", "limit_id": CLAUDE, "minutes": str(WEEK)}
    rows = [row for row in get("/api/limits")["rows"]
            if (row["harness"], row["window_minutes"]) == ("claude", WEEK)]
    assert [row["used_percent"] for row in rows] == [40.0]
    assert get("/api/readings", **query)["used_percent"] == 40.0
    assert get("/api/per-percent", **query)["used_percent"] == 40.0
    assert [p["used_percent"] for p in get("/api/periods", **query, count="2")["periods"]] == [
        40.0, 55.0]


# --- what resuming a session costs ------------------------------------------------------------

#: The day of the resume tests' requests, and a price period that holds its noon.
NOON = at("2026-10-01T12:00")
DEARER = Override(id="m-a", prices={"input": 3.0, "output": 15.0, "cache_write_1h": 9.0},
                  start=NOON - HOUR, end=NOON + HOUR, number=1)


@pytest.fixture
def resumes(monkeypatch):
    """Claude sessions whose main files wrote mostly at the 1-hour price, half at each,
    above a tier's bound, inside a dated price, with a model priced without cache writes
    and with one the table does not know; the first has a subagent that wrote at 5
    minutes only."""
    monkeypatch.setattr(models, "table", lambda *a, **k: table(DEARER))
    t = NOON + 3 * HOUR
    conn = store.open_index()
    try:
        source(conn, "/p/hour.jsonl", [
            request("h1", t, input_tokens=20_000, cache_write=1000, cache_write_1h=600),
            request("h2", t + 60, input_tokens=100_000)], session_id="hour")
        source(conn, "/p/hour/subagents/agent-a.jsonl", [
            request("ha", t + 30, input_tokens=9_000, cache_write=50_000)],
            session_id="hour", kind="subagent", agent_id="a")
        source(conn, "/p/five.jsonl", [
            request("f1", t, input_tokens=40_000, cache_write=1000, cache_write_1h=500)],
            session_id="five")
        source(conn, "/p/big.jsonl", [request("b1", t, input_tokens=250_000)],
               session_id="big")
        source(conn, "/p/dated.jsonl", [
            request("d1", NOON, input_tokens=100_000, cache_write=10, cache_write_1h=10)],
            session_id="dated")
        source(conn, "/p/half.jsonl", [request("p1", t, model="half", input_tokens=1000)],
               session_id="half")
        source(conn, "/p/odd.jsonl", [request("o1", t, model="mystery-9", input_tokens=10)],
               session_id="odd")
    finally:
        conn.close()


def resume_of(session):
    return get("/api/session", session=session, harness="claude")["context"]["resume"]


def test_resume_is_the_context_at_the_one_hour_write_price_when_most_writes_were(resumes):
    # the main file wrote 600 of 1000 at the hour: 100,000 tokens at m-a's $6 a million;
    # the subagent's 5-minute writes are not the main agent's
    assert resume_of("hour") == {"dollars": 0.6, "write": "1h", "model": "m-a",
                                 "reason": None}


def test_resume_is_at_the_five_minute_price_at_half_or_with_no_writes(resumes):
    # half at each is not more than half: 40,000 at $3.75
    assert resume_of("five") == {"dollars": 0.15, "write": "5m", "model": "m-a",
                                 "reason": None}
    # above 200,000 the tier's write price, its input price times the provider's: $7.50
    assert resume_of("big")["dollars"] == pytest.approx(1.875)
    assert resume_of("big")["write"] == "5m"


def test_resume_takes_the_price_at_the_newest_requests_time(resumes):
    assert resume_of("dated") == {"dollars": 0.9, "write": "1h", "model": "m-a",
                                  "reason": None}


def test_resume_with_no_write_price_has_no_dollars_and_says_why(resumes):
    assert resume_of("half") == {
        "dollars": None, "write": "5m", "model": "half",
        "reason": "the model table has no 5-minute cache-write price for half"}
    assert resume_of("odd") == {
        "dollars": None, "write": "5m", "model": "mystery-9",
        "reason": "the model table does not know mystery-9"}


def test_resume_rides_on_every_sessions_row(resumes):
    rows = get("/api/sessions", utc="true")["rows"]
    found = {row["session_id"]: row["context"]["resume"]["dollars"] for row in rows}
    assert found == pytest.approx({"hour": 0.6, "five": 0.15, "big": 1.875, "dated": 0.9,
                                   "half": None, "odd": None})


def test_the_api_answers_the_resume_the_routes_carry(resumes):
    for session in ("hour", "five", "half", "odd"):
        found = api.session_resume(session, harness="claude")
        assert isinstance(found, api.Resume)
        assert found.as_dict() == resume_of(session)
    # with no harness, the one that holds the session
    assert api.session_resume("hour") == api.session_resume("hour", harness="claude")
    assert api.session_resume("hour", harness="codex") is None
    assert api.session_resume("nobody") is None


def test_no_index_has_no_resume_and_makes_none():
    assert api.session_resume("hour") is None
    assert not store.index_path().exists()
