"""The guess and the result saved for each opening of a group.

Every account, group, repo, part, model and figure here is made up; the model table is
`test_points`' small one."""

from __future__ import annotations

import json
import statistics

import pytest

import moxi.store
from moxi import modules
from moxi_usage import api, cli, groups, module, points, readings, usual

from test_points import (T, UNIT_PRICE, add_run, clock, config, account_row, forbidden,
                         priced, ready_account, stored, walk_keys)

__all__ = ["clock", "priced"]  # test_points' fixtures, used here by name

GROUP = "example/round:B1"
#: A group none of `landed`'s openings has.
NEXT = "example/round:next"
REPO = "example"


def label(run_id, part, group=GROUP):
    assert groups.label_run(run_id, group, part) == (group, part)


def a_guess(at=T, *, low=1.0, high=2.0, builds=25, parts=("builder",)):
    return usual.GroupGuess(
        at=at, parts=parts, landed=builds + 5,
        whole=usual.UsualRange(low=low, high=high, builds=builds, needed=usual.NEEDED),
        part_range=usual.UsualRange(low=low and low / 2, high=high and high / 2,
                                    builds=builds,
                                    needed=usual.NEEDED))


# --- the store ------------------------------------------------------------------------

def test_an_opening_from_before_the_guesses_reads_with_none():
    config(account_row("work", "codex"))
    conn = moxi.store.connect(readings.path())
    try:
        moxi.store.migrate(conn, readings.STEPS[:11])
        conn.execute("INSERT INTO usage_group_openings (label_group, opened_at, closed_at, "
                     "outcome) VALUES (?, ?, ?, 'finished')", (GROUP, T, T + 50))
        conn.commit()
    finally:
        conn.close()
    (found,) = usual.group_records(GROUP)
    assert found.opening == groups.GroupOpening(group=GROUP, opened_at=T, closed_at=T + 50,
                                                outcome=groups.FINISHED)
    assert (found.repo, found.guess, found.result) == (None, None, None)
    assert found.as_dict()["unknown"] == ["repo", "guess", "result"]
    assert groups.group_openings(GROUP) == (found.opening,)
    assert usual.repo_records(REPO) == ()


# --- the guess ------------------------------------------------------------------------

def test_a_guess_is_saved_once_and_never_changed():
    config(account_row("work", "codex"))
    groups.open_group(GROUP, T)
    saved = usual.save_guess(GROUP, T, repo=REPO, guess=a_guess())
    assert saved.repo == REPO and saved.guess == a_guess() and saved.result is None
    again = usual.save_guess(GROUP, T, repo=REPO, guess=a_guess(T + 10, low=5.0, high=9.0))
    assert again == saved
    assert usual.group_records(GROUP) == (saved,)
    assert usual.repo_records(REPO) == (saved,)


def test_a_guess_with_no_range_is_saved_with_its_count():
    config(account_row("work", "codex"))
    groups.open_group(GROUP, T)
    saved = usual.save_guess(GROUP, T, repo=REPO,
                             guess=a_guess(low=None, high=None, builds=7))
    assert not saved.guess.whole.is_known and not saved.guess.part_range.is_known
    assert saved.guess.whole.builds == 7 and saved.guess.landed == 12


def test_a_guess_needs_its_opening_and_keeps_its_repo():
    config(account_row("work", "codex"))
    with pytest.raises(ValueError, match="no opening"):
        usual.save_guess(GROUP, T, repo=REPO, guess=a_guess())
    groups.open_group(GROUP, T)
    usual.save_guess(GROUP, T, repo=REPO, guess=a_guess())
    with pytest.raises(ValueError, match="another repo"):
        usual.save_guess(GROUP, T, repo="other", guess=a_guess())
    with pytest.raises(ValueError):
        usual.save_guess(GROUP, T, repo=" ", guess=a_guess())


def test_a_guess_on_a_closed_opening_is_refused(clock):
    now = ready_account()
    clock["now"] = now
    landed(20)
    groups.close_group(NEXT, now, opened_at=now - 600)
    with pytest.raises(ValueError, match="has closed"):
        usual.save_guess(NEXT, now - 600, repo=REPO, guess=a_guess())
    with pytest.raises(ValueError, match="has closed"):
        usual.guess_group(NEXT, REPO, opened_at=now - 600, parts="builder", now=now)
    (found,) = usual.group_records(NEXT)
    assert (found.repo, found.guess) == (None, None)


def test_a_guess_on_an_opening_with_its_result_saved_is_refused(clock):
    now = ready_account()
    clock["now"] = now
    landed(20)
    groups.open_group(NEXT, now - 600)
    add_run("b1", started=now - 590, ended=now - 300, tokens=[stored()])
    label("b1", "builder")
    groups.close_group(NEXT, now)
    saved = usual.save_result(NEXT, repo=REPO, now=now)
    with pytest.raises(ValueError, match="has closed"):
        usual.save_guess(NEXT, now - 600, repo=REPO, guess=a_guess(low=0.0, high=9e9))
    with pytest.raises(ValueError, match="has closed"):
        usual.guess_group(NEXT, REPO, opened_at=now - 600, parts="builder", now=now)
    assert usual.group_records(NEXT) == (saved,)
    assert usual.held(saved).state == usual.NO_GUESS


def test_a_guessed_opening_gives_its_guess_back_once_closed(clock):
    now = ready_account()
    clock["now"] = now
    landed(20)
    first = usual.guess_group(NEXT, REPO, opened_at=now - 600, parts="builder",
                              now=now - 600)
    groups.close_group(NEXT, now)
    assert usual.save_guess(NEXT, now - 600, repo=REPO,
                            guess=a_guess(now, low=5.0, high=9.0)).guess == first.guess
    landed(20, start=20, total=lambda n: 500.0)
    again = usual.guess_group(NEXT, REPO, opened_at=now - 600, parts="check", now=now)
    assert again.guess == first.guess and not again.opening.is_open
    assert usual.save_result(NEXT, now=now).guess == first.guess


# --- the result -----------------------------------------------------------------------

def test_a_result_is_saved_once_after_the_close(clock):
    now = ready_account()
    clock["now"] = now
    groups.open_group(GROUP, T - 3 * 3600)
    usual.save_guess(GROUP, T - 3 * 3600, repo=REPO, guess=a_guess())
    add_run("b1", ended=now - 300, tokens=[stored(scale=3)])
    add_run("c1", ended=now - 200, tokens=[stored()])
    add_run("failed", ended=now - 100, outcome="launch-failed")
    label("b1", "builder")
    label("c1", "check")
    label("failed", "check")
    with pytest.raises(ValueError, match="still open"):
        usual.save_result(GROUP)
    groups.close_group(GROUP, now)
    saved = usual.save_result(GROUP, cloud_checks=1, now=now + 5)
    result = saved.result
    assert result.at == now + 5 and result.is_complete
    assert result.total == pytest.approx(4 * UNIT_PRICE)
    assert result.parts == {"builder": pytest.approx(3 * UNIT_PRICE),
                            "check": pytest.approx(UNIT_PRICE)}
    assert (result.counted_runs, result.uncounted_runs, result.cloud_checks) == (2, 0, 1)
    assert result.accounts == ("work",)
    assert saved.guess == a_guess()
    # a run labelled later, and a second save, change nothing on record
    add_run("late", started=T - 3 * 3600 + 10, ended=now - 50, tokens=[stored(scale=9)])
    label("late", "builder")
    assert usual.save_result(GROUP, cloud_checks=4, now=now + 60) == saved
    assert usual.group_records(GROUP) == (saved,)


def test_an_incomplete_result_is_saved_as_a_lower_bound_with_its_repo(clock):
    now = ready_account()
    clock["now"] = now
    groups.close_group(GROUP, now, opened_at=T - 3 * 3600, missing_runs=1)
    add_run("b1", ended=now - 300, tokens=[stored()])
    add_run("c1", ended=now - 200, tokens=[stored(model="example-unpriced")])
    label("b1", "builder")
    label("c1", "check")
    saved = usual.save_result(GROUP, opened_at=T - 3 * 3600, repo=REPO, now=now)
    assert saved.repo == REPO and saved.guess is None
    result = saved.result
    assert not result.is_complete and result.total == pytest.approx(UNIT_PRICE)
    assert result.parts == {"builder": pytest.approx(UNIT_PRICE), "check": None}
    assert (result.counted_runs, result.uncounted_runs) == (1, 1)
    with pytest.raises(ValueError, match="another repo"):
        usual.save_result(GROUP, repo="other")


def test_a_result_needs_an_opening_and_a_count_of_cloud_checks():
    config(account_row("work", "codex"))
    with pytest.raises(ValueError, match="no opening"):
        usual.save_result(GROUP)
    groups.close_group(GROUP, T, opened_at=T - 10)
    for bad in (-1, 1.5, True):
        with pytest.raises(ValueError, match="cloud_checks"):
            usual.save_result(GROUP, cloud_checks=bad)


def test_a_record_outlives_its_runs_and_its_json_holds_no_size(clock):
    now = ready_account()
    clock["now"] = now
    groups.open_group(GROUP, T - 3 * 3600)
    usual.save_guess(GROUP, T - 3 * 3600, repo=REPO, guess=a_guess())
    add_run("b1", ended=now - 300, tokens=[stored(scale=2)])
    label("b1", "builder")
    groups.close_group(GROUP, now)
    saved = usual.save_result(GROUP, now=now)
    conn = readings.open_store()
    try:
        with moxi.store.transaction(conn):
            conn.execute("DELETE FROM usage_jobs")
    finally:
        conn.close()
    assert usual.group_records(GROUP) == (saved,)
    data = saved.as_dict()
    assert json.loads(json.dumps(data)) == data
    assert not [path for path, key in walk_keys(data) if forbidden(key)]
    assert not [path for path, key in walk_keys(data) if key in ("low", "high", "total")]
    assert data["result"]["parts"] == ["builder"]


# --- the ranges -----------------------------------------------------------------------

def landed(count, *, repo=REPO, start=0, total=lambda n: float(n + 1), part=None,
           is_complete=True, outcome="finished", cloud_checks=0, accounts=("work",),
           guess=None, parts=None):
    """`count` closed openings of `repo` with saved results, one an hour from `start`;
    the n-th has `total(n)`, and its builder part half of it unless `part` says, or
    the parts `parts(n)` gives."""
    conn = readings.open_store()
    try:
        with moxi.store.transaction(conn):
            for n in range(start, start + count):
                size = total(n)
                saved = ({"builder": size / 2 if part is None else part(n)}
                         if parts is None else parts(n))
                conn.execute(
                    "INSERT INTO usage_group_openings (label_group, opened_at, closed_at, "
                    "outcome, repo, result_at, result_total, result_parts, result_counted, "
                    "result_uncounted, result_cloud_checks, result_complete, "
                    "result_accounts) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 2, 0, ?, ?, ?)",
                    (f"{repo}/round:B{n}", T + n * 3600, T + n * 3600 + 60, outcome, repo,
                     T + n * 3600 + 60, size, json.dumps(saved), cloud_checks,
                     int(is_complete), json.dumps(list(accounts))))
                if guess is not None:
                    conn.execute(
                        "UPDATE usage_group_openings SET guessed_at = opened_at, "
                        "guess_parts = '[\"builder\"]', guess_low = ?, guess_high = ?, "
                        "guess_builds = 20, guess_landed = 20 WHERE label_group = ?",
                        (*guess, f"{repo}/round:B{n}"))
    finally:
        conn.close()


def cuts(values):
    found = statistics.quantiles(values, n=10)
    return pytest.approx(found[0]), pytest.approx(found[-1])


def test_a_repo_with_under_20_complete_openings_has_no_range():
    config(account_row("work", "codex"))
    landed(19)
    landed(3, start=19, is_complete=False)
    found = usual.usual_ranges(REPO, parts="builder")
    assert not found.whole.is_known and not found.part_range.is_known
    assert (found.whole.builds, found.whole.needed) == (19, 20)
    assert (found.landed, found.incomplete) == (22, 3)
    assert found.as_dict()["whole"] == {"builds": 19, "needed": 20, "is_known": False}


def test_a_repos_ranges_run_from_the_10th_to_the_90th_percentile():
    config(account_row("work", "codex"))
    landed(20, cloud_checks=1, accounts=("work", "spare"))
    landed(2, start=20, is_complete=False)
    landed(5, start=22, part=lambda n: None, accounts=("work",))
    found = usual.usual_ranges(REPO, parts="builder")
    totals = [float(n + 1) for n in range(20)] + [float(n + 1) for n in range(22, 27)]
    builder = [total / 2 for total in totals[:20]] + [0.0] * 5
    assert (found.whole.low, found.whole.high) == cuts(totals)
    assert (found.part_range.low, found.part_range.high) == cuts(builder)
    assert found.whole.builds == found.part_range.builds == 25
    assert (found.landed, found.incomplete, found.cloud_checked) == (27, 2, 20)
    assert found.accounts == ("spare", "work")
    assert not [path for path, key in walk_keys(found.as_dict()) if forbidden(key)]


def test_the_ranges_take_the_newest_40_and_count_the_landed_from_the_oldest_used():
    config(account_row("work", "codex"))
    landed(3, is_complete=False)
    landed(10, start=3, total=lambda n: 1000.0)
    landed(40, start=13)
    landed(1, start=53, is_complete=False)
    landed(1, start=54, outcome="dropped")
    landed(30, repo="other", total=lambda n: 1000.0)
    found = usual.usual_ranges(REPO, parts="builder")
    assert (found.whole.low, found.whole.high) == cuts([float(n + 1) for n in range(13, 53)])
    assert (found.whole.builds, found.landed, found.incomplete) == (40, 41, 1)
    assert usual.usual_ranges("nowhere", parts="builder").whole.builds == 0


def test_a_group_opened_with_its_guess_keeps_the_ranges_as_they_stood():
    config(account_row("work", "codex"))
    landed(20)
    saved = usual.guess_group(GROUP, REPO, opened_at=T + 100 * 3600, parts="builder",
                              now=T + 100 * 3600)
    assert saved.opening.is_open and saved.repo == REPO
    ranges = usual.usual_ranges(REPO, parts="builder")
    assert saved.guess == ranges.as_guess(T + 100 * 3600)
    assert saved.guess.whole.is_known and saved.guess.landed == 20
    landed(20, start=20, total=lambda n: 500.0)
    again = usual.guess_group(GROUP, REPO, opened_at=T + 100 * 3600, parts="builder")
    assert again == saved


def closed_out_of_order(count):
    """`count` complete finished openings of `REPO`, the n-th by close opened last but
    n: the newest opened is the oldest landed. The oldest landed has a total of 99,
    above its guess of 0 to 50; the n-th after it has n + 1, inside it."""
    conn = readings.open_store()
    try:
        with moxi.store.transaction(conn):
            for n in range(count):
                opened, closed = T + (count - n) * 3600, T + (count + 1) * 3600 + n * 60
                conn.execute(
                    "INSERT INTO usage_group_openings (label_group, opened_at, closed_at, "
                    "outcome, repo, guessed_at, guess_parts, guess_low, guess_high, "
                    "guess_builds, guess_landed, result_at, result_total, result_parts, "
                    "result_counted, result_uncounted, result_cloud_checks, "
                    "result_complete, result_accounts) VALUES (?, ?, ?, 'finished', ?, "
                    "?, '[\"builder\"]', 0.0, 50.0, 20, 20, ?, ?, '{}', 1, 0, 0, 1, "
                    "'[\"work\"]')",
                    (f"{REPO}/round:B{n}", opened, closed, REPO, opened, closed,
                     99.0 if n == 0 else float(n + 1)))
    finally:
        conn.close()


def test_the_newest_40_go_by_landing_not_by_opening():
    config(account_row("work", "codex"))
    closed_out_of_order(41)
    found = usual.usual_ranges(REPO, parts="builder")
    assert (found.whole.low, found.whole.high) == cuts([float(n + 1) for n in range(1, 41)])
    assert (found.whole.builds, found.landed, found.incomplete) == (40, 40, 0)
    record = usual.usage_record(REPO)
    assert record.entries[0].held.state == usual.ABOVE
    assert (record.judged, record.inside, record.share) == (40, 40, 1.0)


@pytest.mark.parametrize(("conservative", "is_steady"), [
    (2.9999, True), (3.0, True), (3.0001, False), (5.0, False)])
def test_a_rate_is_steady_up_to_exactly_three_times(conservative, is_steady):
    rate = points._Rate(typical=2.0, conservative=conservative, optimistic=1.0,
                        labels=())
    assert points.STEADY_SPREAD == 3.0
    assert points.is_steady(rate) is is_steady


def by_two_names(n):
    """A build whose building runs are labelled one way when n is even, the other when
    odd: its building is n + 1 either way."""
    return {("builder/build" if n % 2 else "build"): float(n + 1), "check": 100.0}


def test_a_part_of_several_names_counts_builds_labelled_either_way():
    config(account_row("work", "codex"))
    landed(20, parts=by_two_names)
    found = usual.usual_ranges(REPO, parts=("builder/build", "build"))
    assert found.parts == ("build", "builder/build")
    assert found.part_range.builds == 20
    assert (found.part_range.low, found.part_range.high) == cuts(
        [float(n + 1) for n in range(20)])
    one = usual.usual_ranges(REPO, parts="build").part_range
    assert (one.low, one.high) == cuts([float(n + 1) if n % 2 == 0 else 0.0
                                        for n in range(20)])


def test_a_part_of_several_names_adds_a_builds_runs_under_each():
    config(account_row("work", "codex"))
    landed(20, parts=lambda n: {"builder/build": float(n + 1), "build": 2.0 * (n + 1),
                                "check": 100.0})
    found = usual.usual_ranges(REPO, parts=["build", "builder/build"])
    assert (found.part_range.low, found.part_range.high) == cuts(
        [3.0 * (n + 1) for n in range(20)])


def test_a_parts_names_in_another_order_or_twice_give_the_same_range():
    config(account_row("work", "codex"))
    landed(20, parts=by_two_names)
    first = usual.usual_ranges(REPO, parts=("builder/build", "build"))
    assert usual.usual_ranges(REPO, parts=("build", "builder/build")) == first
    assert usual.usual_ranges(REPO, parts=["build", " builder/build ", "build"]) == first
    assert first.as_dict()["parts"] == ["build", "builder/build"]
    for bad in ((), [], ["build", " "], [None]):
        with pytest.raises(ValueError, match="part"):
            usual.usual_ranges(REPO, parts=bad)


def test_a_guess_is_saved_with_the_names_of_its_part():
    config(account_row("work", "codex"))
    landed(20, parts=by_two_names)
    saved = usual.guess_group(NEXT, REPO, opened_at=T + 100 * 3600,
                              parts=["builder/build", "build", "build"],
                              now=T + 100 * 3600)
    assert saved.guess.parts == ("build", "builder/build")
    assert saved.guess.part_range.builds == 20 and saved.guess.part_range.is_known
    assert usual.group_records(NEXT) == (saved,)
    assert saved.as_dict()["guess"]["parts"] == ["build", "builder/build"]
    with pytest.raises(ValueError, match="part"):
        usual.save_guess(f"{NEXT}x", T, repo=REPO, guess=a_guess(parts=()))


# --- held or not ----------------------------------------------------------------------

def a_record(*, total=1.5, is_complete=True, guess=True, low=1.0, high=2.0,
             outcome="finished", has_result=True, accounts=("work",)):
    opening = groups.GroupOpening(group=GROUP, opened_at=T, closed_at=T + 60,
                                  outcome=outcome)
    result = (usual.GroupResult(at=T + 60, total=total, is_complete=is_complete,
                                accounts=accounts) if has_result else None)
    return usual.GroupRecord(opening=opening, repo=REPO,
                             guess=a_guess(low=low, high=high) if guess else None,
                             result=result)


@pytest.mark.parametrize(("changes", "state", "is_judged"), [
    ({}, usual.INSIDE, True),
    ({"total": 1.0}, usual.INSIDE, True),
    ({"total": 2.0}, usual.INSIDE, True),
    ({"total": 2.5}, usual.ABOVE, True),
    ({"total": 0.5}, usual.BELOW, True),
    ({"total": 2.5, "is_complete": False}, usual.ABOVE, False),
    ({"total": 2.0, "is_complete": False}, usual.NOT_KNOWN, False),
    ({"total": 0.5, "is_complete": False}, usual.NOT_KNOWN, False),
    ({"total": None, "is_complete": False}, usual.NOT_KNOWN, False),
    ({"guess": False}, usual.NO_GUESS, False),
    ({"low": None, "high": None}, usual.NO_RANGE, False),
    ({"outcome": "dropped"}, usual.DROPPED, False),
    ({"has_result": False}, usual.NO_RESULT, False),
])
def test_only_a_complete_result_with_a_range_is_judged(changes, state, is_judged):
    found = usual.held(a_record(**changes))
    assert (found.state, found.is_judged) == (state, is_judged)
    assert found.state in usual.HELD_STATES
    assert found.as_dict() == {"state": state, "is_judged": is_judged}


def test_figures_are_points_of_each_accounts_week_with_the_range_rounded_outward():
    rates = {"work": points.WeekRate(usage_account="work", account_name="Work",
                                     typical=0.13),
             "shaky": points.WeekRate(usage_account="shaky", account_name="Shaky",
                                      typical=None, reason=points.NOT_STEADY)}
    record = a_record(total=1.5, accounts=("elsewhere", "shaky", "work"))
    work_figure = usual.WeekFigure(usage_account="work", account_name="Work", low=0.1,
                                   high=0.3, used=pytest.approx(0.195))
    shaky = usual.WeekFigure(usage_account="shaky", account_name="Shaky",
                             reason=points.NOT_STEADY)
    assert usual.week_figures(record, rates) == (shaky, work_figure)
    assert shaky.as_dict()["unknown"] == ["low", "high", "used"]
    # a range's ends land on a tenth when the scaling meets one
    exact = {"work": points.WeekRate(usage_account="work", account_name="Work", typical=0.2)}
    (found,) = usual.week_figures(a_record(low=0.5, high=1.5), exact)
    assert (found.low, found.high) == (0.1, 0.3)
    assert usual.week_figures(a_record(has_result=False), rates) == ()
    (no_guess,) = usual.week_figures(a_record(guess=False, accounts=("work",)), rates)
    assert (no_guess.low, no_guess.high) == (None, None) and no_guess.used is not None
    ranges = usual.UsualRanges(repo=REPO, parts=("builder",), landed=20, incomplete=0,
                               cloud_checked=0, accounts=("work",),
                               whole=a_guess().whole, part_range=a_guess().part_range)
    (shown,) = usual.range_figures(ranges, rates)
    assert (shown.low, shown.high, shown.used) == (0.1, 0.3, None)


#: Climbs whose conservative rate is five times their optimistic one.
UNSTEADY = (3, 9, 3, 9, 3)


def test_a_weekly_rate_is_given_where_it_is_steady(clock):
    now = ready_account(windows=(("7d", 10_080),))
    clock["now"] = now
    (rate,) = points.week_rates().values()
    assert rate.usage_account == "work" and rate.reason is None
    assert rate.typical == pytest.approx(15 / (5 * UNIT_PRICE))


def test_a_weekly_rate_that_is_not_steady_gives_no_figure(clock):
    now = ready_account(windows=(("7d", 10_080),), deltas=UNSTEADY)
    clock["now"] = now
    (rate,) = points.week_rates().values()
    assert (rate.typical, rate.reason) == (None, points.NOT_STEADY)


def test_an_account_with_no_weekly_window_has_no_weekly_rate(clock):
    now = ready_account()
    clock["now"] = now
    assert points.week_rates() == {}


def test_points_group_shows_no_figure_on_a_window_whose_rate_is_not_steady(clock, capsys):
    now = ready_account(deltas=UNSTEADY)
    clock["now"] = now
    groups.open_group(GROUP, T - 3 * 3600)
    add_run("b1", ended=now - 300, tokens=[stored()])
    label("b1", "builder")
    result = points.group_usage_points(GROUP)
    cost = next(item for item in result.whole.costs if item.window == "5h")
    assert cost.points.typical.value is None and cost.reason == points.NOT_STEADY
    assert cli.main(["points", "group", GROUP]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[1] == f"  whole: 1 run counted; ? ({points.NOT_STEADY})"


# --- the record -----------------------------------------------------------------------

def test_the_record_gives_the_share_that_held_and_what_was_left_out():
    config(account_row("work", "codex"))
    landed(2, guess=(10.0, 20.0))  # below
    landed(3, start=2, total=lambda n: 15.0, guess=(10.0, 20.0))  # inside
    landed(1, start=5, total=lambda n: 25.0, guess=(10.0, 20.0))  # above
    landed(1, start=6, total=lambda n: 25.0, is_complete=False, guess=(10.0, 20.0))
    landed(1, start=7, total=lambda n: 12.0, is_complete=False, guess=(10.0, 20.0))
    landed(2, start=8)  # no guess
    landed(1, start=10, outcome="dropped", guess=(10.0, 20.0))
    groups.open_group(f"{REPO}/round:B99", T + 99 * 3600)
    found = usual.usage_record(REPO)
    assert [item.held.state for item in found.entries] == [
        usual.BELOW, usual.BELOW, usual.INSIDE, usual.INSIDE, usual.INSIDE, usual.ABOVE,
        usual.ABOVE, usual.NOT_KNOWN, usual.NO_GUESS, usual.NO_GUESS, usual.DROPPED]
    assert (found.judged, found.inside, found.share) == (6, 3, 0.5)
    assert (found.incomplete, found.incomplete_above, found.no_guess) == (2, 1, 2)
    data = found.as_dict()
    assert json.loads(json.dumps(data)) == data
    assert not [path for path, key in walk_keys(data) if forbidden(key)]
    assert data["left_out"] == {"incomplete": 2, "incomplete_above": 1, "no_guess": 2}


def test_the_share_is_over_the_newest_40_judged():
    config(account_row("work", "codex"))
    landed(1, total=lambda n: 1.0, is_complete=False, guess=(10.0, 20.0))
    landed(5, start=1, total=lambda n: 99.0, guess=(10.0, 20.0))
    landed(40, start=6, total=lambda n: 15.0, guess=(10.0, 20.0))
    landed(1, start=46, guess=(None, None))
    found = usual.usage_record(REPO)
    assert (found.judged, found.inside, found.share) == (40, 40, 1.0)
    assert (found.incomplete, found.no_guess) == (0, 1)
    assert usual.usage_record("nowhere").as_dict()["unknown"] == ["share"]


def test_points_record_prints_the_share_and_each_build_in_points_of_a_week(clock, capsys):
    now = ready_account(windows=(("7d", 10_080),))
    clock["now"] = now
    per = 15 / (5 * UNIT_PRICE)  # points of the week per size
    guess = (0.05 / per, 0.55 / per)
    landed(1, total=lambda n: 0.3 / per, guess=guess, cloud_checks=1)
    landed(1, start=1, total=lambda n: 0.2 / per, is_complete=False, guess=guess)
    landed(1, start=2, total=lambda n: 0.4 / per)
    assert cli.main(["points", "record", REPO]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == (f"{REPO}: inside its usual range 1 of the last 1 judged (100%); "
                        "left out: 1 incomplete, 1 with no guess")
    assert lines[1].startswith(f"  {REPO}/round:B0: closed ")
    assert lines[1].endswith(": inside its usual range; Work's week: 0.3 (usual under 0.1 "
                             "to 0.6) of 100; cloud checks not counted")
    assert lines[2].endswith(": not known; Work's week: at least 0.2 (usual under 0.1 to "
                             "0.6) of 100")
    assert lines[3].endswith(": no guess was saved; Work's week: 0.4 of 100")
    assert len(lines) == 4
    assert cli.main(["points", "record", REPO, "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["repo"] == REPO and len(data["builds"]) == 3
    assert data["builds"][0]["figures"][0]["used"] == pytest.approx(0.3)


def test_points_record_shows_no_figure_on_a_rate_not_steady(clock, capsys):
    now = ready_account(windows=(("7d", 10_080),), deltas=UNSTEADY)
    clock["now"] = now
    landed(1, guess=(0.5, 2.0))
    assert cli.main(["points", "record", REPO]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[1].endswith(f": inside its usual range; Work: {points.NOT_STEADY}")


def test_points_record_exits_1_for_a_repo_with_no_closed_build(capsys):
    config(account_row("work", "codex"))
    assert cli.main(["points", "record", "nowhere"]) == 1
    assert capsys.readouterr().out == "nowhere: no closed build on record\n"


# --- the interface --------------------------------------------------------------------

def test_interface_24_exports_the_guesses_and_results():
    assert 24 in module.INTERFACES
    found = modules.load("usage", interface=24)
    assert found.ok, found.state
    assert found.api.save_guess is usual.save_guess
    assert found.api.save_result is usual.save_result
    assert found.api.group_records is usual.group_records
    assert found.api.repo_records is usual.repo_records
    assert {"GroupGuess", "GroupRecord", "GroupResult", "UsualRange"} <= set(api.__all__)
    assert found.api.GroupRecord is usual.GroupRecord
    assert found.api.usual_ranges is usual.usual_ranges
    assert found.api.guess_group is usual.guess_group
    assert "UsualRanges" in api.__all__
    assert found.api.held is usual.held
    assert found.api.week_rates is points.week_rates
    assert found.api.week_figures is usual.week_figures
    assert found.api.range_figures is usual.range_figures
    assert found.api.HELD_STATES == usual.HELD_STATES
    assert {"Held", "WeekFigure", "WeekRate"} <= set(api.__all__)
    assert found.api.usage_record is usual.usage_record
    assert {"RecordEntry", "UsageRecord"} <= set(api.__all__)
