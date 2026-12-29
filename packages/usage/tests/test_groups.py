"""Labels on runs, the openings of a group, and the sums over an opening.

Every account, group, part, model and figure here is made up; the model table is
`test_points`' small one."""

from __future__ import annotations

import json

import pytest

import moxi.store
from moxi import modules
from moxi_usage import api, cli, groups, jobs, module, points, readings

from test_points import (DAY, T, UNIT_PRICE, UNPRICED, account_row, add_run, clock, config,
                         cost_on, forbidden, priced, ready_account, stored, walk_keys)

__all__ = ["clock", "priced"]  # test_points' fixtures, used here by name

GROUP = "example/round:B1"


def label(run_id, part, group=GROUP):
    assert groups.label_run(run_id, group, part) == (group, part)


def part_of(result, name):
    return next(item for item in result.parts if item.part == name)


def stored_runs():
    conn = readings.open_store()
    try:
        return {row[0] for row in conn.execute("SELECT run_id FROM usage_jobs")}
    finally:
        conn.close()


# --- the label ------------------------------------------------------------------------

def test_a_run_begins_with_its_label_and_one_without_has_none():
    config(account_row("work", "codex"))
    jobs.begin_job("plain", "codex-work", "codex", "work", "build", None, T)
    jobs.begin_job("named", "codex-work", "codex", "work", "build", None, T,
                   group=f" {GROUP} ", part="builder")
    conn = readings.open_store()
    try:
        found = {row[0]: (row[1], row[2]) for row in conn.execute(
            "SELECT run_id, label_group, label_part FROM usage_jobs")}
    finally:
        conn.close()
    assert found == {"plain": (None, None), "named": (GROUP, "builder")}


def test_a_repeated_begin_sets_a_missing_label_and_refuses_another():
    config(account_row("work", "codex"))
    facts = ("run", "codex-work", "codex", "work", "build", None, T)
    jobs.begin_job(*facts)
    jobs.begin_job(*facts, group=GROUP, part="builder")
    assert groups.label_run("run", "other", "check") == (GROUP, "builder")
    jobs.begin_job(*facts, group=GROUP, part="builder")
    jobs.begin_job(*facts)
    with pytest.raises(ValueError, match="label_part"):
        jobs.begin_job(*facts, group=GROUP, part="check")
    with pytest.raises(ValueError, match="label_group"):
        jobs.begin_job(*facts, group="other", part="builder")


@pytest.mark.parametrize(("group", "part"), [(GROUP, None), (None, "builder"),
                                             (GROUP, " "), ("", "builder"), (3, "builder")])
def test_a_label_is_two_texts_given_together(group, part):
    config(account_row("work", "codex"))
    with pytest.raises(ValueError):
        jobs.begin_job("run", "codex-work", "codex", "work", "build", None, T,
                       group=group, part=part)
    assert stored_runs() == set()


def test_a_run_is_labelled_later_by_its_id_and_keeps_a_label_it_has():
    config(account_row("work", "codex"))
    add_run("late", ended=T - 100)
    assert groups.label_run("late", GROUP, "check") == groups.RunLabel(GROUP, "check")
    # a second label changes nothing, and says what the run holds
    assert groups.label_run("late", "other/round:B2", "fix") == (GROUP, "check")
    assert groups.label_run("nobody", GROUP, "check") is None
    with pytest.raises(ValueError):
        groups.label_run("late", GROUP, "")


def test_a_store_from_before_labels_keeps_its_runs_with_none():
    config(account_row("work", "codex"))
    conn = moxi.store.connect(readings.path())
    try:
        moxi.store.migrate(conn, readings.STEPS[:10])
        conn.execute(
            "INSERT INTO usage_jobs (run_id, kind, usage_account_id, harness, "
            "source_root_key, started_at, session_state, telemetry_state) "
            "VALUES ('old', 'run', 'work', 'codex', 'root', ?, 'pending', 'pending')", (T,))
        conn.commit()
    finally:
        conn.close()
    assert groups.group_openings(GROUP) == ()
    assert groups.label_run("old", GROUP, "builder") == (GROUP, "builder")


# --- openings -------------------------------------------------------------------------

def test_an_opening_is_recorded_once_and_closed_once():
    opened = groups.open_group(GROUP, T)
    assert opened == groups.GroupOpening(group=GROUP, opened_at=T) and opened.is_open
    assert groups.open_group(GROUP, T) == opened
    closed = groups.close_group(GROUP, T + 50, missing_runs=2)
    assert closed == groups.GroupOpening(group=GROUP, opened_at=T, closed_at=T + 50,
                                         outcome=groups.FINISHED, missing_runs=2)
    assert not closed.is_open
    # the same close again, with or without the opening's time, changes nothing
    assert groups.close_group(GROUP, T + 50, missing_runs=2) == closed
    assert groups.close_group(GROUP, T + 50, opened_at=T, missing_runs=2) == closed
    assert groups.open_group(GROUP, T) == closed
    assert groups.group_openings(GROUP) == (closed,)
    with pytest.raises(ValueError, match="other facts"):
        groups.close_group(GROUP, T + 50, opened_at=T, outcome=groups.DROPPED)
    with pytest.raises(ValueError, match="other facts"):
        groups.close_group(GROUP, T + 60, opened_at=T, missing_runs=2)


def test_a_group_opens_again_after_it_closed_and_openings_never_overlap():
    groups.open_group(GROUP, T)
    with pytest.raises(ValueError, match="overlaps"):
        groups.open_group(GROUP, T + 10)
    groups.close_group(GROUP, T + 50, outcome=groups.DROPPED)
    with pytest.raises(ValueError, match="overlaps"):
        groups.open_group(GROUP, T + 49)
    with pytest.raises(ValueError, match="overlaps"):
        groups.open_group(GROUP, T - 10)
    again = groups.open_group(GROUP, T + 50)
    assert [item.opened_at for item in groups.group_openings(GROUP)] == [T, T + 50]
    assert groups.group_openings(GROUP)[0].outcome == groups.DROPPED
    assert again.is_open
    # another group's openings are its own
    assert groups.open_group("example/round:B2", T + 10).is_open
    assert groups.group_openings("example/none") == ()


@pytest.mark.parametrize("reopened_at", [T + 50, T + 51])
def test_a_close_without_opened_at_can_be_replayed_after_reopening(reopened_at):
    groups.open_group(GROUP, T)
    closed = groups.close_group(GROUP, T + 50, missing_runs=2)
    reopened = groups.open_group(GROUP, reopened_at)

    assert groups.close_group(GROUP, T + 50, missing_runs=2) == closed
    assert groups.group_openings(GROUP) == (closed, reopened)
    assert groups.close_group(GROUP, reopened_at, opened_at=reopened_at,
                              outcome=groups.DROPPED).opened_at == reopened_at
    assert groups.close_group(GROUP, T + 50, missing_runs=2) == closed


def test_a_close_with_no_opening_on_record_records_the_whole_opening():
    with pytest.raises(ValueError, match="no open opening"):
        groups.close_group(GROUP, T + 50)
    whole = groups.close_group(GROUP, T + 50, opened_at=T)
    assert whole == groups.GroupOpening(group=GROUP, opened_at=T, closed_at=T + 50,
                                        outcome=groups.FINISHED)
    earlier = groups.close_group(GROUP, T, opened_at=T - 50, outcome=groups.DROPPED)
    assert groups.group_openings(GROUP) == (earlier, whole)
    for opened, closed in ((T - 60, T - 40), (T + 49, T + 80), (T - 100, T + 100)):
        with pytest.raises(ValueError, match="overlaps"):
            groups.close_group(GROUP, closed, opened_at=opened)
    groups.open_group(GROUP, T + 100)
    with pytest.raises(ValueError, match="overlaps"):
        groups.close_group(GROUP, T + 300, opened_at=T + 200)


@pytest.mark.parametrize("change", [
    {"closed_at": T - 1}, {"outcome": "landed"}, {"missing_runs": -1},
    {"missing_runs": True}, {"missing_runs": 1.5}, {"closed_at": float("nan")}])
def test_a_close_refuses_facts_it_cannot_keep(change):
    groups.open_group(GROUP, T)
    facts = {"closed_at": T + 50, **change}
    with pytest.raises(ValueError):
        groups.close_group(GROUP, facts.pop("closed_at"), **facts)
    assert groups.group_openings(GROUP)[0].is_open


def test_an_openings_json_names_what_it_does_not_know():
    assert groups.open_group(GROUP, T).as_dict() == {
        "group": GROUP, "opened_at": T, "missing_runs": 0,
        "unknown": ["closed_at", "outcome"]}
    assert groups.close_group(GROUP, T + 5).as_dict() == {
        "group": GROUP, "opened_at": T, "closed_at": T + 5, "outcome": "finished",
        "missing_runs": 0}


# --- a labelled run is kept while its opening is open ---------------------------------

def test_a_labelled_run_of_an_open_opening_outlives_the_retention_days():
    config(account_row("work", "codex"))
    groups.close_group(GROUP, T - 50, opened_at=T - 100)
    groups.open_group(GROUP, T)
    groups.open_group("example/closed", T)
    add_run("plain", started=T + 10, ended=T + 20)
    add_run("earlier", started=T - 60, ended=T + 20)
    add_run("before", started=T - 10, ended=T + 20)
    add_run("kept", started=T + 10, ended=T + 20)
    add_run("running", started=T + 10)
    add_run("closed", started=T + 10, ended=T + 20)
    add_run("unopened", started=T + 10, ended=T + 20)
    for run_id in ("earlier", "before", "kept", "running"):
        label(run_id, "builder")
    label("closed", "builder", "example/closed")
    label("unopened", "builder", "example/never-opened")
    groups.close_group("example/closed", T + 30)
    conn = readings.open_store()
    try:
        # one day of history, a hundred days on
        assert jobs.prune_store(conn, now=T + 100 * DAY, days=1) == 5
        conn.commit()
    finally:
        conn.close()
    assert stored_runs() == {"kept", "running"}
    groups.close_group(GROUP, T + 40)
    conn = readings.open_store()
    try:
        assert jobs.prune_store(conn, now=T + 100 * DAY, days=1) == 1
        conn.commit()
    finally:
        conn.close()
    assert stored_runs() == {"running"}


def test_beginning_a_run_prunes_and_keeps_the_open_openings_runs():
    config(account_row("work", "codex"))
    groups.open_group(GROUP, T)
    add_run("kept", started=T + 10, ended=T + 20)
    add_run("old", started=T + 10, ended=T + 20)
    label("kept", "builder")
    jobs.begin_job("new", "codex-work", "codex", "work", "build", None, T + 200 * DAY,
                   group=GROUP, part="check")
    assert stored_runs() == {"kept", "new"}


def test_partly_expired_opening_reports_a_lower_bound(clock, capsys):
    now = ready_account()
    clock["now"] = now
    groups.open_group(GROUP, T - 3 * 3600)
    add_run("early", ended=now - 500, tokens=[stored(scale=2)])
    add_run("late", ended=now - 100, tokens=[stored()])
    add_run("no-turn", ended=now - 600, outcome="launch-failed")
    for run_id in ("early", "late", "no-turn"):
        label(run_id, "builder")
    closed = groups.close_group(GROUP, now)
    before = points.group_usage_points(GROUP)
    assert before.is_complete

    def prune_before(cutoff):
        conn = readings.open_store()
        try:
            return jobs.prune_store(conn, now=cutoff + DAY, days=1)
        finally:
            conn.close()

    assert prune_before(now - 550) == 1
    assert points.group_usage_points(GROUP).is_complete
    assert prune_before(now - 300) == 1
    assert prune_before(now - 300) == 0
    assert stored_runs() == {"late"}
    after = points.group_usage_points(GROUP)
    assert after.opening == closed
    assert not after.is_complete and after.reasons == ("1 run expired from usage history",)
    assert after.whole.counted_runs == 1 and after.whole.is_lower_bound
    assert after.parts[0].share is None
    assert cost_on(after.whole).points.typical.value == pytest.approx(
        cost_on(before.whole).points.typical.value / 3)
    assert groups.close_group(GROUP, now) == closed
    assert cli.main(["points", "group", GROUP]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0].endswith("incomplete (1 run expired from usage history)")
    assert "at least 3.0 of 100" in lines[1]


# --- the sums -------------------------------------------------------------------------

def test_an_opening_sums_its_runs_by_part_and_is_complete_once_closed(clock):
    now = ready_account()
    clock["now"] = now
    # five climbs of 3 points over five units of $0.004
    per_price = 15 / (5 * UNIT_PRICE)
    groups.open_group(GROUP, T - 3 * 3600)
    add_run("b1", ended=now - 300, tokens=[stored(), stored(scale=2)])
    add_run("b2", ended=now - 200, tokens=[stored(scale=3)])
    add_run("c1", ended=now - 100, tokens=[stored(scale=2)])
    add_run("failed", ended=now - 100, outcome="launch-failed")
    add_run("elsewhere", ended=now - 100, tokens=[stored(scale=50)])
    add_run("unlabelled", ended=now - 100, tokens=[stored(scale=50)])
    for run_id in ("b1", "b2"):
        label(run_id, "builder")
    for run_id in ("c1", "failed"):
        label(run_id, "check")
    label("elsewhere", "builder", "example/round:B2")
    result = points.group_usage_points(GROUP)
    assert not result.is_complete and result.reasons == ("the group is open",)
    assert [item.part for item in result.parts] == ["builder", "check"]
    builder, check = result.parts
    assert (builder.counted_runs, builder.uncounted_runs, builder.no_turn_runs) == (2, 0, 0)
    assert (check.counted_runs, check.uncounted_runs, check.no_turn_runs) == (1, 0, 1)
    assert (result.whole.counted_runs, result.whole.uncounted_runs,
            result.whole.no_turn_runs) == (3, 0, 1)
    assert result.whole.part is None and result.whole.share is None
    assert cost_on(builder).points.typical.value == pytest.approx(6 * UNIT_PRICE * per_price)
    assert cost_on(check).points.typical.value == pytest.approx(2 * UNIT_PRICE * per_price)
    assert cost_on(result.whole).points.typical.value == pytest.approx(
        8 * UNIT_PRICE * per_price)
    assert (builder.share, check.share) == (pytest.approx(0.75), pytest.approx(0.25))
    assert not any(item.is_lower_bound for item in (result.whole, *result.parts))
    assert {run.run_id: (run.part, run.state, run.is_counted) for run in result.runs} == {
        "b1": ("builder", "complete", True), "b2": ("builder", "complete", True),
        "c1": ("check", "complete", True), "failed": ("check", "started no turn", False)}
    groups.close_group(GROUP, now)
    closed = points.group_usage_points(GROUP)
    assert closed.is_complete and closed.reasons == () and closed.missing_runs == 0
    assert closed.whole == result.whole and closed.parts == result.parts


def test_a_run_counts_to_the_opening_that_was_open_when_it_started(clock):
    now = ready_account()
    clock["now"] = now
    first = groups.close_group(GROUP, T - 2000, opened_at=T - 3000,
                               outcome=groups.DROPPED)
    second = groups.open_group(GROUP, T - 2000)
    # started in the first and ended in the second: the first's
    add_run("dropped", started=T - 2500, ended=T - 1500, tokens=[stored()])
    add_run("at-the-close", started=T - 2000, ended=T - 1500, tokens=[stored(scale=2)])
    add_run("again", started=T - 1000, ended=T - 500, tokens=[stored(scale=4)])
    add_run("before-any", started=T - 3001, ended=T - 500, tokens=[stored(scale=8)])
    for run_id in ("dropped", "at-the-close", "again", "before-any"):
        label(run_id, "builder")
    old = points.group_usage_points(GROUP, opened_at=first.opened_at)
    new = points.group_usage_points(GROUP)
    assert new.opening == second and old.opening == first
    assert [run.run_id for run in old.runs] == ["dropped"]
    assert [run.run_id for run in new.runs] == ["at-the-close", "again"]
    assert cost_on(new.whole).points.typical.value == pytest.approx(
        6 * cost_on(old.whole).points.typical.value)
    assert old.reasons == ("the group was dropped",) and not old.is_complete
    assert points.group_usage_points(GROUP, opened_at=T - 1) is None
    assert points.group_usage_points("example/none") is None


@pytest.mark.parametrize("via_cli", [False, True])
def test_openings_and_runs_use_the_same_snapshot(clock, monkeypatch, capsys, via_cli):
    now = ready_account()
    clock["now"] = now
    old = groups.open_group(GROUP, T - 3000)
    add_run("old", started=T - 2500, ended=T - 2100, tokens=[stored()])
    label("old", "builder")
    openings_of = groups.openings_of

    def close_and_reopen_after_read(conn, group):
        snapshot = openings_of(conn, group)
        monkeypatch.setattr(groups, "openings_of", openings_of)
        groups.close_group(group, T - 2000)
        groups.open_group(group, T - 2000)
        add_run("next", started=T - 1500, ended=T - 1000, tokens=[stored()])
        label("next", "builder", group)
        return snapshot

    monkeypatch.setattr(groups, "openings_of", close_and_reopen_after_read)
    if via_cli:
        assert cli.main(["points", "group", GROUP, "--json"]) == 0
        snapshot, = json.loads(capsys.readouterr().out)["openings"]
        assert snapshot["opening"] == old.as_dict()
        assert [run["run_id"] for run in snapshot["runs"]] == ["old"]
    else:
        snapshot = points.group_usage_points(GROUP)
        assert snapshot.opening == old
        assert [run.run_id for run in snapshot.runs] == ["old"]
    assert [run.run_id for run in points.group_usage_points(GROUP).runs] == ["next"]


def test_a_run_not_counted_makes_the_figure_a_lower_bound_and_the_opening_incomplete(clock):
    now = ready_account()
    clock["now"] = now
    groups.open_group(GROUP, T - 3 * 3600)
    add_run("ok", ended=now - 300, tokens=[stored()])
    add_run("silent", ended=now - 300)
    add_run("unpriced", ended=now - 300, tokens=[stored(model=UNPRICED)])
    add_run("partial", ended=now - 300, tokens=[stored(scale=2, output=None)])
    add_run("running", tokens=[stored(scale=50)])
    add_run("checked", ended=now - 300, tokens=[stored()])
    for run_id in ("ok", "silent", "unpriced", "partial", "running"):
        label(run_id, "builder")
    label("checked", "check")
    groups.close_group(GROUP, now)
    result = points.group_usage_points(GROUP)
    assert not result.is_complete and result.reasons == ("4 runs not counted",)
    builder, check = result.parts
    assert (builder.counted_runs, builder.uncounted_runs) == (1, 4)
    assert builder.is_lower_bound and result.whole.is_lower_bound
    assert not check.is_lower_bound
    # no share while a figure is a lower bound
    assert builder.share is None and check.share is None
    assert {run.run_id: run.state for run in result.runs if not run.is_counted} == {
        "silent": points.NO_TOKENS, "unpriced": "unpriced", "partial": "partial",
        "running": "no end recorded"}
    assert result.unpriced_models == (UNPRICED,)
    # the run that left a class out adds what it reported; the others add nothing
    one = cost_on(check).points.typical.value
    reported = 2 * (UNIT_PRICE - 200 * 5.0 / 1e6) / UNIT_PRICE
    assert cost_on(builder).points.typical.value == pytest.approx((1 + reported) * one)
    assert "estimate" in cost_on(builder).points.typical.provenance_labels


def test_an_opening_with_no_counted_run_or_a_missing_run_is_incomplete(clock):
    now = ready_account()
    clock["now"] = now
    empty = points.group_usage_points(
        groups.close_group("example/empty", T, opened_at=T - 10).group)
    assert not empty.is_complete and empty.reasons == (points.NO_COUNTED_RUN,)
    assert empty.parts == () and empty.runs == ()
    cost = cost_on(empty.whole)
    assert cost.points.typical.value is None and cost.reason == points.NO_COUNTED_RUN
    groups.open_group(GROUP, T - 3 * 3600)
    add_run("ok", ended=now - 300, tokens=[stored()])
    label("ok", "builder")
    groups.close_group(GROUP, now, missing_runs=1)
    result = points.group_usage_points(GROUP)
    assert not result.is_complete and result.missing_runs == 1
    assert result.reasons == ("1 run with no usage record",)
    assert result.whole.is_lower_bound and not result.parts[0].is_lower_bound
    assert result.parts[0].share is None


def test_a_groups_json_holds_no_size(clock):
    now = ready_account()
    clock["now"] = now
    groups.open_group(GROUP, T - 3 * 3600)
    add_run("ok", ended=now - 300, tokens=[stored()])
    add_run("running")
    label("ok", "builder")
    label("running", "builder")
    data = points.group_usage_points(GROUP).as_dict()
    assert json.loads(json.dumps(data)) == data
    assert not [path for path, key in walk_keys(data) if forbidden(key)]
    assert data["whole"]["unknown"] == ["part", "share"]
    assert data["runs"][1]["unknown"] == ["ended_at"]
    assert data["opening"]["group"] == GROUP


# --- the command ----------------------------------------------------------------------

def test_points_group_prints_each_opening_with_its_parts(clock, capsys):
    now = ready_account()
    clock["now"] = now
    groups.close_group(GROUP, T - 2000, opened_at=T - 3000, outcome=groups.DROPPED)
    groups.open_group(GROUP, T - 2000)
    add_run("b1", started=T - 1900, ended=T - 300, tokens=[stored(scale=3)])
    add_run("c1", started=T - 1800, ended=T - 200, tokens=[stored()])
    add_run("c2", started=T - 1700, ended=T - 100, tokens=[stored(model=UNPRICED)])
    label("b1", "builder")
    label("c1", "check")
    assert cli.main(["points", "group", GROUP]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0].startswith(f"{GROUP}: opened ") and lines[0].endswith(
        ": incomplete (the group was dropped; no run was counted)")
    assert ", dropped " in lines[0]
    assert lines[1] == "  whole: 0 runs counted; ? (no run was counted)"
    assert lines[2].endswith(", still open: incomplete (the group is open)")
    assert lines[3] == ("  whole: 2 runs counted; Work 5h 12.0 of 100 "
                        "[estimate, local-only]")
    assert lines[4] == ("  builder: 1 run counted, 75% of the whole; Work 5h 9.0 of 100 "
                        "[estimate, local-only]")
    assert lines[5].startswith("  check: 1 run counted, 25% of the whole; Work 5h 3.0 of ")
    assert len(lines) == 6
    label("c2", "check")
    groups.close_group(GROUP, T)
    assert cli.main(["points", "group", GROUP]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert ", closed " in lines[2] and lines[2].endswith(
        ": incomplete (1 run not counted)")
    assert lines[3] == ("  whole: 2 runs counted, 1 not counted; Work 5h at least 12.0 "
                        "of 100 [estimate, local-only]")
    assert lines[5] == ("  check: 1 run counted, 1 not counted; Work 5h at least 3.0 "
                        "of 100 [estimate, local-only]")
    assert lines[6] == "  not counted: c2 (check): unpriced"
    assert lines[7].startswith(f"note: {UNPRICED} has no price")
    assert cli.main(["points", "group", GROUP, "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["group"] == GROUP and len(data["openings"]) == 2
    assert data["openings"][1]["reasons"] == ["1 run not counted"]


def test_points_group_exits_1_for_a_group_with_no_opening(capsys):
    config(account_row("work", "codex"))
    assert cli.main(["points", "group", "example/none"]) == 1
    assert capsys.readouterr().out == "example/none: no opening on record\n"
    assert cli.main(["points", "group", "example/none", "--json"]) == 1
    assert json.loads(capsys.readouterr().out) == {"group": "example/none", "openings": []}


@pytest.mark.parametrize(("scale", "bound"), [(0.0135, "0.04"), (0.054, "0.1")])
def test_points_group_displays_a_bound_without_rounding_up(clock, capsys, scale, bound):
    now = ready_account()
    clock["now"] = now
    groups.open_group(GROUP, T - 3 * 3600)
    add_run("priced", ended=now - 100, tokens=[stored(scale=scale)])
    label("priced", "builder")
    groups.close_group(GROUP, now, missing_runs=1)

    assert cli.main(["points", "group", GROUP]) == 0
    assert f"at least {bound} of 100" in capsys.readouterr().out


# --- the interface --------------------------------------------------------------------

def test_interface_23_exports_labels_groups_and_their_sums():
    assert 23 in module.INTERFACES
    found = modules.load("usage", interface=23)
    assert found.ok, found.state
    assert found.api.label_run is groups.label_run
    assert found.api.open_group is groups.open_group
    assert found.api.close_group is groups.close_group
    assert found.api.group_openings is groups.group_openings
    assert found.api.group_usage_points is points.group_usage_points
    assert (found.api.GROUP_FINISHED, found.api.GROUP_DROPPED) == ("finished", "dropped")
    assert {"GroupOpening", "GroupPartPoints", "GroupRun", "GroupUsagePoints",
            "RunLabel"} <= set(api.__all__)
    assert found.api.RunLabel is groups.RunLabel
