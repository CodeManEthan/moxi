"""The guess and the result saved for each opening of a group.

Every account, group, repo, part, model and figure here is made up; the model table is
`test_points`' small one."""

from __future__ import annotations

import json
import statistics

import pytest

import moxi.store
from moxi import modules
from moxi_usage import api, groups, module, readings, usual

from test_points import (T, UNIT_PRICE, add_run, clock, config, account_row, forbidden,
                         priced, ready_account, stored, walk_keys)

__all__ = ["clock", "priced"]  # test_points' fixtures, used here by name

GROUP = "example/round:B1"
REPO = "example"


def label(run_id, part, group=GROUP):
    assert groups.label_run(run_id, group, part) == (group, part)


def a_guess(at=T, *, low=1.0, high=2.0, builds=25, part="builder"):
    return usual.GroupGuess(
        at=at, part=part, landed=builds + 5,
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
           is_complete=True, outcome="finished", cloud_checks=0, accounts=("work",)):
    """`count` closed openings of `repo` with saved results, one an hour from `start`;
    the n-th has `total(n)`, and its builder part half of it unless `part` says."""
    conn = readings.open_store()
    try:
        with moxi.store.transaction(conn):
            for n in range(start, start + count):
                size = total(n)
                parts = {"builder": size / 2 if part is None else part(n)}
                conn.execute(
                    "INSERT INTO usage_group_openings (label_group, opened_at, closed_at, "
                    "outcome, repo, result_at, result_total, result_parts, result_counted, "
                    "result_uncounted, result_cloud_checks, result_complete, "
                    "result_accounts) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 2, 0, ?, ?, ?)",
                    (f"{repo}/round:B{n}", T + n * 3600, T + n * 3600 + 60, outcome, repo,
                     T + n * 3600 + 60, size, json.dumps(parts), cloud_checks,
                     int(is_complete), json.dumps(list(accounts))))
    finally:
        conn.close()


def cuts(values):
    found = statistics.quantiles(values, n=10)
    return pytest.approx(found[0]), pytest.approx(found[-1])


def test_a_repo_with_under_20_complete_openings_has_no_range():
    config(account_row("work", "codex"))
    landed(19)
    landed(3, start=19, is_complete=False)
    found = usual.usual_ranges(REPO, part="builder")
    assert not found.whole.is_known and not found.part_range.is_known
    assert (found.whole.builds, found.whole.needed) == (19, 20)
    assert (found.landed, found.incomplete) == (22, 3)
    assert found.as_dict()["whole"] == {"builds": 19, "needed": 20, "is_known": False}


def test_a_repos_ranges_run_from_the_10th_to_the_90th_percentile():
    config(account_row("work", "codex"))
    landed(20, cloud_checks=1, accounts=("work", "spare"))
    landed(2, start=20, is_complete=False)
    landed(5, start=22, part=lambda n: None, accounts=("work",))
    found = usual.usual_ranges(REPO, part="builder")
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
    found = usual.usual_ranges(REPO, part="builder")
    assert (found.whole.low, found.whole.high) == cuts([float(n + 1) for n in range(13, 53)])
    assert (found.whole.builds, found.landed, found.incomplete) == (40, 41, 1)
    assert usual.usual_ranges("nowhere", part="builder").whole.builds == 0


def test_a_group_opened_with_its_guess_keeps_the_ranges_as_they_stood():
    config(account_row("work", "codex"))
    landed(20)
    saved = usual.guess_group(GROUP, REPO, opened_at=T + 100 * 3600, part="builder",
                              now=T + 100 * 3600)
    assert saved.opening.is_open and saved.repo == REPO
    ranges = usual.usual_ranges(REPO, part="builder")
    assert saved.guess == ranges.as_guess(T + 100 * 3600)
    assert saved.guess.whole.is_known and saved.guess.landed == 20
    landed(20, start=20, total=lambda n: 500.0)
    again = usual.guess_group(GROUP, REPO, opened_at=T + 100 * 3600, part="builder")
    assert again == saved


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
