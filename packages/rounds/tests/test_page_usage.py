"""The usual usage the Rounds page shows: asked of usage beside the board's gather, for
the repos of its stages and its open builds, in words and never the internal size; kept
between gathers and never waited for; in the page's route alone."""

from __future__ import annotations

import dataclasses
import threading
import time

import pytest
from test_page import board_value, conforms, fresh, kit, loopback, run  # noqa: F401 -- fixtures

from moxi_rounds import build_usage, log, page_usage

ph = pytest.importorskip("moxi_rounds.pagehandlers")
page = pytest.importorskip("moxi_rounds.page")

ROUND = "proj-a/a-round"


@dataclasses.dataclass(frozen=True)
class Range:
    low: float | None
    high: float | None
    builds: int = 0
    needed: int = 20

    @property
    def is_known(self):
        return self.low is not None and self.high is not None


@dataclasses.dataclass(frozen=True)
class Ranges:
    whole: Range
    landed: int = 0
    accounts: tuple = ("acct-a",)


@dataclasses.dataclass(frozen=True)
class Opening:
    group: str
    opened_at: float
    closed_at: float | None = None


@dataclasses.dataclass(frozen=True)
class Guess:
    whole: Range
    landed: int


@dataclasses.dataclass(frozen=True)
class Result:
    total: float | None
    is_complete: bool = True
    cloud_checks: int = 0
    counted_runs: int = 4
    uncounted_runs: int = 0
    accounts: tuple = ("acct-a",)


@dataclasses.dataclass(frozen=True)
class Record:
    opening: Opening
    guess: Guess | None = None
    result: Result | None = None


@dataclasses.dataclass(frozen=True)
class Figure:
    account_name: str
    low: float | None = None
    high: float | None = None
    reason: str | None = None
    used: float | None = None


@dataclasses.dataclass(frozen=True)
class Held:
    state: str


#: Sizes as usage would hold them, and the points each gives on one account's week.
POINTS = {1.0: 0.1, 5.0: 0.5, 0.2: 0.02, 0.4: 0.04, 2.0: 0.2, 8.0: 0.8}


class Usage:
    """usage's API as far as the page asks it: each repo's ranges today and its
    openings, `fails` the repos whose reads raise."""

    def __init__(self, *, ranges=None, records=None, fails=(), steady=True,
                 records_fail=()):
        self.ranges = dict(ranges or {})
        self.records = dict(records or {})
        self.fails = set(fails)
        self.records_fail = set(records_fail)
        self.steady = steady
        self.calls: list[tuple] = []

    def week_rates(self):
        self.calls.append(("week_rates",))
        return {"acct-a": "rate"}

    def usual_ranges(self, repo, *, parts):
        self.calls.append(("usual_ranges", repo, tuple(parts)))
        if repo in self.fails:
            raise RuntimeError("the store is busy")
        return self.ranges.get(repo, Ranges(Range(None, None)))

    def repo_records(self, repo):
        self.calls.append(("repo_records", repo))
        if repo in self.fails or repo in self.records_fail:
            raise RuntimeError("the store is busy")
        return tuple(self.records.get(repo, ()))

    def range_figures(self, ranges, rates):
        whole = ranges.whole
        if not self.steady:
            return (Figure("Acct A", reason="rate not steady yet"),)
        return (Figure("Acct A", POINTS[whole.low], POINTS[whole.high]),)

    def held(self, record):
        """usage's rule, as its `held` gives it."""
        result, guess = record.result, record.guess
        if record.opening.closed_at is None and record.result is None:
            return Held("no result")
        if result is None:
            return Held("no result")
        if guess is None:
            return Held("no guess")
        if guess.whole.low is None:
            return Held("no range")
        if not result.is_complete or result.total is None:
            above = result.total is not None and result.total > guess.whole.high
            return Held("above" if above else "not known")
        total = result.total
        return Held("above" if total > guess.whole.high
                    else "below" if total < guess.whole.low else "inside")

    def week_figures(self, record, rates):
        """A tenth of the size in points on each account, as if it all ran there; a
        second account at twice the rate; none steady where `steady` is false."""
        self.calls.append(("week_figures",))
        made = []
        for account in record.result.accounts:
            name, per = {"acct-a": ("Acct A", 0.1), "acct-b": ("Acct B", 0.2)}[account]
            if not self.steady:
                made.append(Figure(name, reason="rate not steady yet"))
                continue
            whole = None if record.guess is None else record.guess.whole
            low = None if whole is None or whole.low is None else whole.low * per
            high = None if whole is None or whole.high is None else whole.high * per
            total = record.result.total
            made.append(Figure(name, low, high,
                               used=None if total is None else total * per))
        return tuple(made)


KNOWN = Ranges(Range(1.0, 5.0, builds=40), landed=93)


#: When the open builds of these tests were commissioned, as usage keeps an opening's time.
COMMISSIONED = 100.0


def wanted(repos=("repo-a",), builds=(), landed=()):
    return page_usage.Wanted(repos=frozenset(repos), builds=frozenset(
        (*one, COMMISSIONED) for one in builds), landed=frozenset(
        (name, stage, repo, COMMISSIONED, line) for name, stage, repo, line in landed))


# -- the words -------------------------------------------------------------------------

def test_a_repos_words_are_its_range_today_with_what_it_rests_on():
    found = page_usage.gathered(wanted(), usage=Usage(ranges={"repo-a": KNOWN}))

    assert found.repos == {"repo-a": {
        "text": "usually 0.1 to 0.5 of the 100 points of Acct A's week, if it all ran "
                "there; cloud checks not counted",
        "title": "Usual usage from 40 of the last 93 landed builds; 53 left out, as not "
                 "every run of theirs was counted: builds made outside the queue are not "
                 "counted, nor are runs with no token count. Cloud checks not counted: "
                 "rounds sends them where no run record is kept."}}


def test_both_ends_under_a_tenth_read_as_one_sentence():
    usage = Usage(ranges={"repo-a": Ranges(Range(0.2, 0.4, builds=20), landed=20)})

    found = page_usage.gathered(wanted(), usage=usage).repos["repo-a"]

    assert found["text"].startswith("usually under 0.1 of the 100 points of Acct A's week")
    assert "under 0.1 to under 0.1" not in found["text"]
    assert found["title"].startswith("Usual usage from 20 of the last 20 landed builds.")


def test_a_range_on_too_few_builds_is_not_known_yet_and_says_how_many_it_has():
    usage = Usage(ranges={"repo-a": Ranges(Range(None, None, builds=7), landed=9)})

    found = page_usage.gathered(wanted(), usage=usage).repos["repo-a"]

    assert found["text"] == "usual usage not known yet"
    assert found["title"].startswith("A usual usage is shown from 20 landed builds with "
                                     "every run counted; 7 of the last 9 have it; 2 left out")


def test_a_repo_with_no_landed_build_on_record_says_so():
    found = page_usage.gathered(wanted(), usage=Usage()).repos["repo-a"]

    assert found == {"text": "usual usage not known yet",
                     "title": "A usual usage is shown from 20 landed builds with every run "
                              "counted; none is on record yet. Cloud checks not counted: "
                              "rounds sends them where no run record is kept."}


def test_a_project_built_outside_the_queue_is_told_why_it_has_no_range():
    usage = Usage(ranges={"repo-a": Ranges(Range(None, None, builds=0), landed=12)})

    found = page_usage.gathered(wanted(), usage=usage).repos["repo-a"]

    assert found["text"] == ("usual usage not known yet: builds made outside the queue are "
                             "not counted")


def test_an_account_whose_rate_is_not_steady_has_no_figure():
    usage = Usage(ranges={"repo-a": KNOWN}, steady=False)

    found = page_usage.gathered(wanted(), usage=usage).repos["repo-a"]

    assert found["text"] == "Acct A: rate not steady yet; cloud checks not counted"


def test_an_open_build_reads_the_range_saved_for_it_not_todays():
    group = build_usage.group(ROUND, "B2")
    saved = Record(Opening(group, 100.0), Guess(Range(2.0, 8.0, builds=30), landed=31))
    usage = Usage(ranges={"repo-a": KNOWN}, records={"repo-a": [
        Record(Opening(group, 50.0, closed_at=60.0), Guess(Range(1.0, 5.0, 25), 25)),
        saved]})

    found = page_usage.gathered(wanted((), [(ROUND, "B2", "repo-a")]), usage=usage)

    assert found.repos == {}
    assert found.builds == {group: {
        "text": "usually 0.2 to 0.8 of the 100 points of Acct A's week, if it all ran "
                "there; cloud checks not counted",
        "title": "Usual usage from 30 of the last 31 landed builds; 1 left out, as not "
                 "every run of theirs was counted: builds made outside the queue are not "
                 "counted, nor are runs with no token count. Cloud checks not counted: "
                 "rounds sends them where no run record is kept."}}


@pytest.mark.parametrize("records", [
    [],
    [Record(Opening(build_usage.group(ROUND, "B2"), 100.0))],
    # Only a dropped build's opening, closed: the open build's own commission saved
    # nothing.
    [Record(Opening(build_usage.group(ROUND, "B2"), 50.0, closed_at=60.0),
            Guess(Range(1.0, 5.0, 30), 30))],
    # A dropped build's opening that failed to close, its guess saved; the build
    # commissioned again saved none.
    [Record(Opening(build_usage.group(ROUND, "B2"), 50.0),
            Guess(Range(1.0, 5.0, 30), 30))],
], ids=["no-opening", "opening-with-no-guess", "only-a-dropped-opening",
        "a-dropped-opening-left-open"])
def test_an_open_build_with_no_saved_guess_says_so(records):
    usage = Usage(ranges={"repo-a": KNOWN}, records={"repo-a": records})

    found = page_usage.gathered(wanted((), [(ROUND, "B2", "repo-a")]), usage=usage)

    assert found.builds == {build_usage.group(ROUND, "B2"): {
        "text": "no guess was saved", "title": ""}}


def test_a_saved_guess_on_too_few_builds_is_not_known_yet():
    group = build_usage.group(ROUND, "B2")
    usage = Usage(records={"repo-a": [
        Record(Opening(group, 100.0), Guess(Range(None, None, builds=3), landed=5))]})

    found = page_usage.gathered(wanted((), [(ROUND, "B2", "repo-a")]), usage=usage)

    assert found.builds[group]["text"] == "usual usage not known yet"


def test_one_gather_asks_usage_once_for_rates_and_twice_a_repo_however_many_builds():
    builds = [(f"proj-a/round-{n}", "B1", f"repo-{n % 3}") for n in range(200)]
    usage = Usage()

    found = page_usage.gathered(wanted([f"repo-{n}" for n in range(5)], builds),
                                usage=usage)

    assert len(found.builds) == 200
    assert sorted(found.repos) == [f"repo-{n}" for n in range(5)]
    assert usage.calls.count(("week_rates",)) == 1
    assert len([one for one in usage.calls if one[0] == "usual_ranges"]) == 5
    assert len([one for one in usage.calls if one[0] == "repo_records"]) == 3


def test_a_repo_usage_cant_read_is_left_out_and_the_rest_are_given():
    usage = Usage(ranges={"repo-a": KNOWN, "repo-b": KNOWN}, fails={"repo-a"})

    found = page_usage.gathered(wanted(["repo-a", "repo-b"],
                                       [(ROUND, "B1", "repo-a")]), usage=usage)

    assert list(found.repos) == ["repo-b"]
    assert found.builds == {}


def test_no_size_reaches_the_words():
    usage = Usage(ranges={"repo-a": Ranges(Range(1.0, 5.0, builds=40), landed=40)})

    found = page_usage.gathered(wanted(), usage=usage).repos["repo-a"]

    # The sizes are 1.0 and 5.0; the points 0.1 and 0.5.
    assert "1.0" not in found["text"] + found["title"]
    assert "5.0" not in found["text"] + found["title"]


COLUMNS = [{"id": "design"}, {"id": "commission"}, {"id": "build"}]


def commission_cells(at):
    return [None, {"state": "done", "done_at": at}, None]


def test_what_is_wanted_is_the_board_lines_repos_and_its_open_builds():
    rounds = [{"name": ROUND, "lines": [
        {"stage": "B1", "repo": "repo-a", "cells": commission_cells("2026-11-04T10:00:00Z")},
        {"stage": None, "repo": None, "cells": commission_cells(None)},
        {"stage": "B2", "repo": "repo-b", "cells": commission_cells(None)},
        {"stage": "B3", "repo": "", "cells": [None, None, None]}]}]

    found = page_usage.wanted_of(rounds, [(ROUND, "B1", "repo-a"), (ROUND, "B2", "repo-b"),
                                          (ROUND, "B9", "")], COLUMNS)

    # Each open build with the time its line's commission cell carries, else none.
    assert found == page_usage.Wanted(
        repos=frozenset({"repo-a", "repo-b"}),
        builds=frozenset({(ROUND, "B1", "repo-a",
                           build_usage.epoch("2026-11-04T10:00:00Z")),
                          (ROUND, "B2", "repo-b", None)}))


def test_a_stage_dropped_with_its_opening_left_open_reads_no_guess_on_the_page_as_in_show():
    usage = build_usage.usage_api()
    first, again = "2026-11-04T10:00:00Z", "2026-11-04T12:00:00Z"
    history = [
        {"type": "build.commissioned", "n": 1, "at": first, "actor": "a-lead",
         "stage": "B1", "repo": "proj-a"},
        {"type": "build.dropped", "n": 2, "at": "2026-11-04T11:00:00Z", "actor": "a-lead",
         "stage": "B1"},
        {"type": "build.commissioned", "n": 3, "at": again, "actor": "a-lead",
         "stage": "B1", "repo": "proj-a"}]
    # The first commission saved its guess; its drop never closed it, and the second
    # commission saved none.
    usage.guess_group(build_usage.group(ROUND, "B1"), "proj-a",
                      opened_at=build_usage.epoch(first), parts=build_usage.BUILDING)
    rounds = [{"name": ROUND, "lines": [{"stage": "B1", "repo": "proj-a",
                                         "cells": commission_cells(again)}]}]

    found = page_usage.gathered(
        page_usage.wanted_of(rounds, [(ROUND, "B1", "proj-a")], COLUMNS), usage=usage)

    assert build_usage.show_lines(ROUND, history, env={}) == [
        "usual usage B1: no guess was saved"]
    assert found.builds == {build_usage.group(ROUND, "B1"): {
        "text": "no guess was saved", "title": ""}}


# -- the words of a landed build -------------------------------------------------------

LANDED_KEY = page_usage.landed_key(ROUND, "B2", 7)


def landed(result, guess=Guess(Range(1.0, 5.0, builds=30), landed=31), *, fails=(),
           steady=True, at=COMMISSIONED):
    """The words usage's record gives a landed build of `ROUND`'s B2, commissioned on
    line 7, or None where it gives none."""
    record = Record(Opening(build_usage.group(ROUND, "B2"), at, closed_at=at + 50.0),
                    guess, result)
    usage = Usage(records={"repo-a": [record]}, fails=fails, steady=steady)
    found = page_usage.gathered(wanted((), (), [(ROUND, "B2", "repo-a", 7)]), usage=usage)
    return found.landed.get(LANDED_KEY)


@pytest.mark.parametrize(("total", "state", "figure"), [
    (3.0, "inside", "about 0.3"),
    (8.0, "above", "about 0.8"),
    (0.5, "below", "under 0.1"),
], ids=["inside", "above", "below"])
def test_a_landed_build_says_how_it_held_against_its_saved_range(total, state, figure):
    found = landed(Result(total))

    assert found["text"] == (f"{state} its usual range: {figure} of the 100 points of "
                             "Acct A's week, if it had all run there (usual: 0.1 to 0.5)")
    assert found["title"].startswith("Judged by its size against the usual range saved "
                                     "at its commission, from 30 of the last 31 landed "
                                     "builds. Each figure is in points of that account's "
                                     "week at today's typical rate")
    assert "cloud" not in found["text"] + found["title"]


def test_a_landed_build_rounds_sent_a_cloud_check_for_says_it_is_not_counted():
    found = landed(Result(3.0, cloud_checks=2))

    assert found["text"] == ("inside its usual range: about 0.3 of the 100 points of "
                             "Acct A's week, if it had all run there (usual: 0.1 to 0.5); "
                             "cloud checks not counted")
    assert found["title"].endswith("Cloud checks not counted: rounds sent 2 checks to "
                                   "the cloud, where no run record is kept.")


def test_a_build_that_ran_on_two_accounts_gives_a_part_for_each_never_added():
    found = landed(Result(3.0, accounts=("acct-a", "acct-b")))

    assert found["text"] == (
        "inside its usual range: about 0.3 of the 100 points of Acct A's week, if it had "
        "all run there (usual: 0.1 to 0.5); about 0.6 of the 100 points of Acct B's week, "
        "if it had all run there (usual: 0.2 to 1.0)")
    assert "0.9" not in found["text"]


def test_where_no_rate_is_steady_the_words_keep_how_it_held_and_drop_the_figures():
    found = landed(Result(8.0), steady=False)

    assert found["text"] == "above its usual range; Acct A: rate not steady yet"
    assert "points" not in found["text"] + found["title"]


@pytest.mark.parametrize(("total", "text"), [
    (6.0, "above its usual range: at least 0.6 of the 100 points of Acct A's week, if it "
          "had all run there (usual: 0.1 to 0.5)"),
    (3.0, "not known: at least 0.3 of the 100 points of Acct A's week, if it had all run "
          "there (usual: 0.1 to 0.5)"),
    (0.4, "not known: under 0.1 counted of the 100 points of Acct A's week, if it had all "
          "run there (usual: 0.1 to 0.5)"),
    (None, "not known"),
], ids=["above", "at-least", "under-a-tenth", "none-counted"])
def test_an_incomplete_landed_build_reads_above_or_not_known_with_at_least(total, text):
    found = landed(Result(total, is_complete=False, counted_runs=3, uncounted_runs=2))

    assert found["text"] == text
    assert "A lower bound: 2 of its 5 runs were not counted" in found["title"]


@pytest.mark.parametrize(("total", "steady", "said"), [
    (3.0, True, "so the build's total is at least its counted part, which is what each "
                "figure shows."),
    (0.4, True, "so the build's total is not known: it is at least its counted part, and "
                "where a figure says under 0.1 counted, that part is under a tenth of a "
                "point."),
    (None, True, "and no total is on record for the rest, so the build's total is not "
                 "known."),
    (3.0, False, "so the build's total is at least its counted part, of which no figure "
                 "is shown."),
], ids=["shown", "under-a-tenth", "none-counted", "no-steady-rate"])
def test_an_incomplete_builds_longer_form_says_its_total_is_at_least_its_counted_part(
        total, steady, said):
    found = landed(Result(total, is_complete=False, counted_runs=3, uncounted_runs=2),
                   steady=steady)

    assert f"A lower bound: 2 of its 5 runs were not counted, {said}" in found["title"]
    assert "at least what is shown" not in found["title"]


def test_an_incomplete_build_with_one_run_not_counted_says_so_in_the_singular():
    found = landed(Result(3.0, is_complete=False, counted_runs=3, uncounted_runs=1))

    assert "1 of its 4 runs was not counted" in found["title"]


def test_a_landed_build_with_no_saved_guess_gives_its_figure_and_says_so():
    found = landed(Result(3.0), guess=None)

    assert found["text"] == ("about 0.3 of the 100 points of Acct A's week, if it had all "
                             "run there; no guess was saved")
    assert found["title"].startswith("No usual range was saved at its commission, so it "
                                     "is not judged.")


def test_a_guess_saved_with_no_range_gives_the_figure_and_no_range_known_yet():
    found = landed(Result(3.0), guess=Guess(Range(None, None, builds=7), landed=9))

    assert found["text"] == ("about 0.3 of the 100 points of Acct A's week, if it had all "
                             "run there; no usual range was known yet")
    assert found["title"].startswith("The usual range saved at its commission needed 20 "
                                     "landed builds with every run counted and had 7")


def test_a_landed_build_with_no_result_or_unknown_to_usage_has_no_words():
    assert landed(None) is None
    # usage holds no opening at the build's own commission time.
    assert landed(Result(3.0), at=COMMISSIONED + 1) is None
    assert landed(Result(3.0), fails={"repo-a"}) is None


def test_no_size_reaches_a_landed_builds_words():
    found = landed(Result(3.0, is_complete=False, uncounted_runs=2))

    assert "3.0" not in found["text"] + found["title"]
    assert "5.0" not in found["text"] + found["title"]


def test_a_failing_read_of_the_landed_builds_leaves_the_repos_range_as_it_is():
    usage = Usage(ranges={"repo-a": KNOWN}, records_fail={"repo-a"})

    found = page_usage.gathered(wanted(("repo-a",), (), [(ROUND, "B2", "repo-a", 7)]),
                                usage=usage)

    assert found.repos["repo-a"]["text"].startswith("usually 0.1 to 0.5 of the 100 points")
    assert found.landed == {}
    assert ("repo_records", "repo-a") in usage.calls


def test_two_builds_of_one_stage_each_read_their_own_opening():
    group = build_usage.group(ROUND, "B2")
    usage = Usage(records={"repo-a": [
        Record(Opening(group, 100.0, closed_at=150.0), Guess(Range(1.0, 5.0, 30), 31),
               Result(8.0)),
        Record(Opening(group, 200.0, closed_at=250.0), Guess(Range(1.0, 5.0, 30), 31),
               Result(3.0))]})
    asked = page_usage.Wanted(landed=frozenset({(ROUND, "B2", "repo-a", 100.0, 3),
                                                (ROUND, "B2", "repo-a", 200.0, 9)}))

    found = page_usage.gathered(asked, usage=usage).landed

    assert found[page_usage.landed_key(ROUND, "B2", 3)]["text"].startswith("above")
    assert found[page_usage.landed_key(ROUND, "B2", 9)]["text"].startswith("inside")


def test_open_and_landed_builds_of_a_repo_read_its_records_once():
    builds = [(f"proj-a/round-{n}", "B1", f"repo-{n % 3}") for n in range(200)]
    recent = [(f"proj-a/done-{n}", "B1", f"repo-{n % 4}", n) for n in range(10)]
    usage = Usage()

    page_usage.gathered(wanted([f"repo-{n}" for n in range(5)], builds, recent),
                        usage=usage)

    assert usage.calls.count(("week_rates",)) == 1
    assert len([one for one in usage.calls if one[0] == "usual_ranges"]) == 5
    # repo-0 to repo-2 for both, repo-3 for its landed builds alone.
    assert sorted(one[1] for one in usage.calls if one[0] == "repo_records") == [
        "repo-0", "repo-1", "repo-2", "repo-3"]


def test_the_landed_builds_are_the_recent_ones_that_landed_with_their_commission():
    entries = [
        (("b", 1), {"round": ROUND, "stage": "B1", "build": 3,
                    "landed": {"repo": "repo-a", "commissioned_at": "2026-11-04T10:00:00Z"}},
         None),
        (("a", 1), {"round": ROUND, "stage": "B2", "build": 5, "landed": None}, None),
        (("c", 1), {"round": ROUND, "stage": "B3", "build": 8,
                    "landed": {"repo": "repo-a", "commissioned_at": None}}, None),
        (("d", 1), {"round": ROUND, "stage": "B4", "build": 9,
                    "landed": {"repo": "repo-a", "commissioned_at": "2026-11-05T10:00:00Z"}},
         None)]
    recent = [{"round": ROUND, "stage": "B1", "build": 3},
              {"round": ROUND, "stage": "B2", "build": 5},
              {"round": ROUND, "stage": "B3", "build": 8}]

    assert page_usage.landed_of(recent, entries) == (
        (ROUND, "B1", "repo-a", build_usage.epoch("2026-11-04T10:00:00Z"), 3),
        (ROUND, "B3", "repo-a", None, 8))


def test_an_open_rounds_stages_keep_their_newest_landed_build_off_the_strip():
    def entry(round_, stage, build, *, is_landed=True):
        return (("a", build), {"round": round_, "stage": stage, "build": build,
                               "landed": {"repo": "repo-a", "commissioned_at": None}
                               if is_landed else None}, None)

    entries = [entry(ROUND, "B1", 3), entry(ROUND, "B1", 9),
               entry(ROUND, "B2", 4), entry(ROUND, "B2", 11, is_landed=False),
               entry("proj-a/closed", "B1", 5)]

    # None of them is among the recent builds; only the open round's are wanted, and
    # of a stage its newest build alone, where that landed.
    assert page_usage.landed_of([], entries, shown=[ROUND]) == (
        (ROUND, "B1", "repo-a", None, 9),)
    # A recent build is given once.
    assert page_usage.landed_of([{"round": ROUND, "stage": "B1", "build": 9}], entries,
                                shown=[ROUND]) == ((ROUND, "B1", "repo-a", None, 9),)


def test_the_board_keeps_an_open_builds_words_and_a_landed_ones_apart():
    group = build_usage.group(ROUND, "B2")
    answer = page_usage.Answer(builds={group: {"text": "a", "title": ""}},
                               landed={LANDED_KEY: {"text": "b", "title": ""}})

    assert answer.board(wanted((), [(ROUND, "B2", "repo-a")])) == {
        "usual_usage": {}, "build_usage": {group: {"text": "a", "title": ""}},
        "landed_usage": {}}
    assert answer.board(wanted((), (), [(ROUND, "B2", "repo-a", 7)])) == {
        "usual_usage": {}, "build_usage": {},
        "landed_usage": {LANDED_KEY: {"text": "b", "title": ""}}}


def test_a_build_that_lands_is_asked_for_at_once():
    clock = Clock()
    made = []

    def usage():
        made.append(1)
        return Usage()

    asker = page_usage.Asker(usage=usage, clock=clock)
    asker.take(wanted((), [(ROUND, "B2", "repo-a")]))
    assert asker.wait(30)
    assert len(made) == 1

    # Its answer is fresh, but a landed build is more than it was made for.
    asker.take(wanted((), (), [(ROUND, "B2", "repo-a", 7)]))
    assert asker.wait(30)
    assert len(made) == 2


# -- the asker -------------------------------------------------------------------------

class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def test_the_asker_answers_at_once_and_the_answer_comes_with_the_next_take():
    moved = []
    asker = page_usage.Asker(usage=lambda: Usage(ranges={"repo-a": KNOWN}),
                             on_new=lambda: moved.append(1))

    first = asker.take(wanted())
    assert asker.wait(30)

    assert first == {"usual_usage": {}, "build_usage": {}, "landed_usage": {}}
    assert moved == [1]
    assert asker.take(wanted())["usual_usage"]["repo-a"]["text"].startswith("usually 0.1")


def test_a_usage_that_hangs_never_holds_the_board():
    held, gone = threading.Event(), threading.Event()

    def slow():
        held.set()
        gone.wait(30)
        return Usage(ranges={"repo-a": KNOWN})

    asker = page_usage.Asker(usage=slow)
    asker.take(wanted())
    assert held.wait(30)

    # A second take while usage hangs answers at once, and asks nothing more.
    assert asker.take(wanted()) == {"usual_usage": {}, "build_usage": {}, "landed_usage": {}}
    gone.set()
    assert asker.wait(30)


@pytest.mark.parametrize("usage", [lambda: None, lambda: Usage(fails={"repo-a"})],
                         ids=["missing", "failing"])
def test_usage_missing_or_failing_gives_nothing_and_tells_no_change(usage):
    moved = []
    asker = page_usage.Asker(usage=usage, on_new=lambda: moved.append(1))

    asker.take(wanted())
    assert asker.wait(30)

    assert asker.take(wanted()) == {"usual_usage": {}, "build_usage": {}, "landed_usage": {}}
    assert moved == []


def test_usage_whose_rates_fail_gives_nothing():
    class Broken(Usage):
        def week_rates(self):
            raise RuntimeError("no store")

    asker = page_usage.Asker(usage=Broken)
    asker.take(wanted())
    assert asker.wait(30)

    assert asker.take(wanted()) == {"usual_usage": {}, "build_usage": {}, "landed_usage": {}}


def test_the_answer_is_kept_until_it_is_old_or_more_is_wanted():
    clock = Clock()
    made = []

    def usage():
        made.append(1)
        return Usage(ranges={"repo-a": KNOWN, "repo-b": KNOWN})

    asker = page_usage.Asker(usage=usage, clock=clock)
    asker.take(wanted())
    assert asker.wait(30)
    asker.take(wanted())
    clock.now += page_usage.REFRESH_S - 1
    asker.take(wanted())
    assert asker.wait(30)
    assert len(made) == 1

    # Less than was asked is cut from the answer kept, and asks nothing.
    assert asker.take(wanted([]))["usual_usage"] == {}
    assert len(made) == 1
    # More than was asked is asked for.
    asker.take(wanted(["repo-a", "repo-b"]))
    assert asker.wait(30)
    assert len(made) == 2
    clock.now += page_usage.REFRESH_S
    asker.take(wanted(["repo-a", "repo-b"]))
    assert asker.wait(30)
    assert len(made) == 3


@pytest.mark.filterwarnings("ignore::pytest.PytestUnhandledThreadExceptionWarning")
def test_the_fences_refusal_reaches_the_next_take():
    from moxi_rounds.errors import UnfencedTest

    def refused():
        raise UnfencedTest("a real store")

    asker = page_usage.Asker(usage=refused)
    asker.take(wanted())
    assert asker.wait(30)

    with pytest.raises(UnfencedTest):
        asker.take(wanted())


# -- on the board, and nowhere else ------------------------------------------------------

def board_usage():
    return Usage(ranges={"kestrel": KNOWN})


def test_the_board_carries_each_repos_usual_usage_in_its_shape(kit, monkeypatch):
    monkeypatch.setattr(ph.BOARD.usage_asker, "usage", board_usage)
    first = board_value(kit)
    assert ph.BOARD.usage_asker.wait(30)

    value = board_value(kit)

    lb = loopback()
    assert conforms(value, lb.Out("table", items={"now": lb.Out("float"), **page.BOARD,
                                                  **page.MARKED}))
    assert first["usual_usage"] == {}
    assert value["usual_usage"]["kestrel"]["text"].startswith("usually 0.1 to 0.5 of the "
                                                              "100 points")
    # Every open build of the kit is given, here with no guess saved.
    assert value["build_usage"]
    assert {one["text"] for one in value["build_usage"].values()} <= {
        "no guess was saved", "usual usage not known yet"}


def test_each_open_build_on_the_board_reads_the_guess_of_its_own_commission(kit,
                                                                          monkeypatch):
    clock = Clock()
    records: dict[str, list] = {}
    monkeypatch.setattr(ph.BOARD.usage_asker, "clock", clock)
    monkeypatch.setattr(ph.BOARD.usage_asker, "usage",
                        lambda: Usage(ranges={"kestrel": KNOWN}, records=records))
    first = board_value(kit)
    assert ph.BOARD.usage_asker.wait(30)
    place = [one["id"] for one in first["columns"]].index("commission")
    for one in first["rounds"]:
        for line in one["lines"]:
            if not line.get("building"):
                continue
            label = build_usage.group(one["name"], line["stage"])
            at = build_usage.epoch(line["cells"][place]["done_at"])
            records.setdefault(line["repo"], []).extend([
                # Its own commission's guess, and a newer opening of the same group,
                # still open, that is not its commission's.
                Record(Opening(label, at), Guess(Range(2.0, 8.0, builds=30), landed=30)),
                Record(Opening(label, at + 60.0), Guess(Range(1.0, 5.0, 30), 30))])
    assert records
    # The answer is old: the next gather asks usage again.
    clock.now += page_usage.REFRESH_S
    board_value(kit)
    assert ph.BOARD.usage_asker.wait(30)

    value = board_value(kit)

    assert value["build_usage"]
    assert {one["text"] for one in value["build_usage"].values()} == {
        "usually 0.2 to 0.8 of the 100 points of Acct A's week, if it all ran there; "
        "cloud checks not counted"}


def test_the_feed_and_the_name_read_carry_no_usage(kit, monkeypatch):
    monkeypatch.setattr(ph.BOARD.usage_asker, "usage", board_usage)
    board_value(kit)
    assert ph.BOARD.usage_asker.wait(30)

    [(_, board), (feed_status, feed), (name_status, named)] = run(
        ("/api/rounds", None), ("/api/feed", None),
        ("/api/name", {"name": "builder-1", "since": "2000-01-01T00:00:00Z"}))

    assert board["usual_usage"]
    assert feed_status == 200 and name_status == 200
    for sent in (feed, named):
        assert "usual_usage" not in sent and "build_usage" not in sent
        assert "points of" not in repr(sent)
    assert "points of" not in repr(ph.feed_of(board))


def test_a_usage_that_hangs_leaves_the_board_whole_and_unheld(kit, monkeypatch):
    asked, gone = threading.Event(), threading.Event()

    def hangs():
        asked.set()
        gone.wait(60)
        return board_usage()

    monkeypatch.setattr(ph.BOARD.usage_asker, "usage", hangs)
    try:
        value = board_value(kit)
        assert asked.wait(30)
        # The board came whole while usage hung, and its lock is free.
        assert value["state"] == "up" and value["rounds"]
        assert value["usual_usage"] == {} and value["build_usage"] == {}
        assert ph.BOARD.lock.acquire(timeout=5)
        ph.BOARD.lock.release()
    finally:
        gone.set()
    assert ph.BOARD.usage_asker.wait(30)
    assert board_value(kit)["usual_usage"]["kestrel"]["text"].startswith("usually 0.1")


# -- a landed build on the board, and nowhere else ---------------------------------------

def landed_board(kit, monkeypatch):
    """The board with `kestrel/tally`'s landed B1 among its recent builds, usage holding
    a complete result inside its saved range for the opening of its commission."""
    import page_kit

    name = page_kit.seed_ruled_round(kit)
    clock = Clock()
    records: dict[str, list] = {}
    monkeypatch.setattr(ph.BOARD.usage_asker, "clock", clock)
    monkeypatch.setattr(ph.BOARD.usage_asker, "usage",
                        lambda: Usage(ranges={"kestrel": KNOWN}, records=records))
    first = board_value(kit)
    assert ph.BOARD.usage_asker.wait(30)
    [entry] = [one for one in first["recent"] if one["round"] == name]
    assert entry["on"]["step"] == "landed"
    history = log.read_round(log.round_log(kit / "tally"))
    [span] = build_usage.spans(history)
    records["kestrel"] = [Record(Opening(build_usage.group(name, "B1"), span.opened_at,
                                         closed_at=span.closed_at),
                                 Guess(Range(1.0, 5.0, builds=30), landed=31),
                                 Result(3.0, cloud_checks=1))]
    clock.now += page_usage.REFRESH_S
    board_value(kit)
    assert ph.BOARD.usage_asker.wait(30)
    return name, entry, board_value(kit)


def test_a_landed_build_among_the_recent_ones_carries_its_words_on_the_board(kit,
                                                                           monkeypatch):
    name, entry, value = landed_board(kit, monkeypatch)

    key = page_usage.landed_key(name, "B1", entry["build"])
    assert value["landed_usage"] == {key: {
        "text": "inside its usual range: about 0.3 of the 100 points of Acct A's week, if "
                "it had all run there (usual: 0.1 to 0.5); cloud checks not counted",
        "title": value["landed_usage"][key]["title"]}}
    # The landed build has no open build's words, and the strip gives no repo or time.
    assert build_usage.group(name, "B1") not in value["build_usage"]
    assert all("landed" not in one for one in value["recent"])
    lb = loopback()
    assert conforms(value, lb.Out("table", items={"now": lb.Out("float"), **page.BOARD,
                                                  **page.MARKED}))


def test_a_landed_build_off_the_strip_keeps_its_words_on_its_open_rounds_page(
        kit, monkeypatch):
    import page_kit

    name, entry, _value = landed_board(kit, monkeypatch)
    key = page_usage.landed_key(name, "B1", entry["build"])
    # Ten newer acts of another round push it off the strip.
    busy = kit / "busy"
    page_kit.opening.open_round("kestrel/busy", description="busy", by="planner")
    page_kit.design(busy, "kestrel/busy",
                    "".join(page_kit.stage(f"B{n}") for n in range(1, 11)))
    later_s = time.time() + 60
    for n in range(1, 11):
        log.append(log.round_log(busy), "build.commissioned", {
            "stage": f"B{n}", "repo": "kestrel", "branch": f"busy-b{n}",
            "base": page_kit.BASE, "target": "main", "builder": "builder-1",
            "build": f"{n:016x}", "worktree": f"/w/busy-{n}"},
            by="lead", at=log.stamp(later_s + n))

    value = board_value(kit)
    assert ph.BOARD.usage_asker.wait(30)
    value = board_value(kit)

    assert name not in {one["round"] for one in value["recent"]}
    assert name in {one["name"] for one in value["rounds"]}
    assert value["landed_usage"][key]["text"].startswith("inside its usual range: about 0.3")


def test_the_feed_and_the_name_read_carry_no_landed_builds_words(kit, monkeypatch):
    landed_board(kit, monkeypatch)

    [(_, board), (feed_status, feed), (name_status, named)] = run(
        ("/api/rounds", None), ("/api/feed", None),
        ("/api/name", {"name": "builder-1", "since": "2000-01-01T00:00:00Z"}))

    assert board["landed_usage"]
    assert feed_status == 200 and name_status == 200
    for sent in (feed, named, ph.feed_of(board)):
        assert "landed_usage" not in sent
        assert "points of" not in repr(sent) and "usual range" not in repr(sent)


def _says_no_usage(sent) -> None:
    text = sent if isinstance(sent, str) else repr(sent)
    assert "usual range" not in text and "points of" not in text
    assert "Acct A" not in text and "landed_usage" not in text


def test_each_of_the_rounds_own_outputs_carries_no_landed_builds_words(
        kit, monkeypatch, capsys):
    """With a landed build's words on the board, each other way out of rounds is run
    itself: show, as a person and as a launched agent, with and without --json, list
    --json, the read API, the connector's list and show, a brief, a start text, a
    notice and a queue message."""
    import page_kit
    from connector_kit import call
    from test_connector_rounds import API, cut, plain
    from test_start_lines import ENV, LEAD, Seats, stand_in

    from moxi_rounds import (api, briefing, connector, finished, landed, leads,
                             start_lines)
    from moxi_rounds.cli import main

    name, _entry, value = landed_board(kit, monkeypatch)
    assert value["landed_usage"]
    # Any of them that asked usage would get the words' source.
    monkeypatch.setattr(build_usage, "usage_api",
                        lambda *args, **kwargs: ph.BOARD.usage_asker.usage())
    capsys.readouterr()

    for env in ({}, {"MOXI_USAGE_CLI": "all"}):
        for key, one in env.items():
            monkeypatch.setenv(key, one)
        assert main(["show", name]) == 0
        assert main(["show", name, "--json"]) == 0
        assert main(["list", "--json"]) == 0
        _says_no_usage(capsys.readouterr().out)
    _says_no_usage(api.round_data(name))
    _says_no_usage(api.builds("kestrel"))

    _state, provider = connector.build(API, now=lambda: "2027-01-01T00:00:00Z",
                                       notes=lambda: None, secrets=lambda: plain,
                                       sessions=lambda: cut)
    listed, _fields = call(provider, connector.LIST_TOOL, None)
    shown, _fields = call(provider, connector.SHOW_TOOL, {"round": name})
    for result in (listed, shown):
        assert name in repr(result)
        _says_no_usage(result)

    # A brief's commission block, of a round with a build open.
    page_kit.opening.open_round("kestrel/briefed", description="briefed", by="planner")
    page_kit.design(kit / "briefed", "kestrel/briefed", page_kit.stage("B1"))
    page_kit.append(kit / "briefed", "build.commissioned", stage="B1", repo="kestrel",
                    branch="briefed-b1", base=page_kit.BASE, target="main",
                    builder="builder-1", build="00aa", worktree="/w/briefed",
                    scratch="/w/briefed-scratch")
    block = briefing.block_lines("kestrel/briefed", "B1")
    assert block
    _says_no_usage(block)

    # The start text of the landed round's lead.
    leads.mark(name, LEAD, by="planner")
    monkeypatch.setattr(start_lines, "_is_tender", lambda key: False)
    stand_in(monkeypatch, Seats([], handoff=None))
    started = start_lines.lines(ENV, cwd="/work", bound_s=60.0)
    assert any(name in one for one in started)
    _says_no_usage(started)

    # The notice of the landing, and the message to the queue's keeper.
    notice = landed.text(name, "B1", target="main", commit=page_kit.TIP)
    assert name in notice
    _says_no_usage(notice)
    _says_no_usage(finished.request_text(name, ready_now=False))
    capsys.readouterr()


def test_only_the_pages_own_gather_makes_a_landed_builds_words():
    """The connector, the read API, briefs, start texts, notices and queue messages
    never call for the words: only the page's asker does."""
    from pathlib import Path

    import moxi_rounds

    source = Path(moxi_rounds.__file__).parent
    calling = sorted(path.name for path in source.rglob("*.py")
                     if "landed_words" in path.read_text(encoding="utf-8")
                     or "landed_usage" in path.read_text(encoding="utf-8"))

    assert calling == ["build_usage.py", "page.py", "page_usage.py", "pagehandlers.py"]
