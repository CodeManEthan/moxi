"""The room check's floor of usage points: a job's predicted share against what each
window has left, the work-profile rule, the missing-rate rule and `under 0.1`."""

from __future__ import annotations

import pytest

from test_points import (  # noqa: F401 -- priced and clock are fixtures
    DAY,
    UNPRICED,
    account_row,
    add_run,
    clock,
    config,
    priced,
    ready_account,
    seed_flow,
    seed_readings,
    stored,
    table,
    unit,
)
from moxi import times
from moxi_usage import cli, limits, points, readings
from moxi_usage.settings import Override


def ask(rule, *, now, harness="codex", account="work", work="check"):
    return limits.room(harness, rule, now=now, pull=False, usage_account=account,
                       work=work)


def floor(points_left, **more):
    return {"min_usage_points_left": points_left, **more}


def test_a_share_that_keeps_the_floor_is_admitted_and_one_that_does_not_is_refused():
    now = ready_account()
    add_run("one", ended=now - 100, tokens=[stored()])
    fits = ask(floor(80), now=now)
    assert fits.has_room and fits.reason == "under" and fits.window == "5h"
    window = fits.floor_window
    assert window.state == "fits" and window.rate_age_s is None
    assert window.usage_points_left.value == pytest.approx(85.0)
    assert window.predicted.value == pytest.approx(4.0)
    assert window.after.value == pytest.approx(81.0)
    assert "estimate" in window.predicted.provenance_labels
    assert "local-only" in window.predicted.provenance_labels
    short = ask(floor(82), now=now)
    assert not short.has_room and short.reason == "usage-points"
    assert "leaving 81.0, under the floor of 82" in short.why
    found = short.as_dict()
    assert found["floor_window"]["after"]["value"] == pytest.approx(81.0)
    assert [item["state"] for item in found["floor_windows"]] == ["short"]


def test_a_mark_reads_the_window_as_it_stands_and_a_known_no_from_either_refuses():
    now = ready_account()
    add_run("one", ended=now - 100, tokens=[stored()])
    marks = [{"window": "5h", "percent": 16}]
    assert ask({"marks": marks, **floor(80)}, now=now).reason == "under"
    assert ask({"marks": marks, **floor(82)}, now=now).reason == "usage-points"
    over = ask({"marks": [{"window": "5h", "percent": 15}], **floor(10)}, now=now)
    assert not over.has_room and over.reason == "at-mark"


def test_the_floor_reads_only_the_entry_harnesss_own_profile():
    now = ready_account()
    add_run("theirs", harness="claude", ended=now - 100, tokens=[stored()])
    answer = ask(floor(10), now=now)
    assert not answer.has_room and answer.reason == "usage-points-unknown"
    assert "codex has no profile for check" in answer.why
    assert "One ended job clears it" in answer.why
    assert ask(floor(10, when_usage_points_unknown="go"), now=now).has_room


def test_a_profile_with_an_unpriced_job_waits_naming_the_model_and_the_fix():
    now = ready_account()
    add_run("one", ended=now - 100, tokens=[stored()])
    add_run("two", ended=now - 90, tokens=[stored(model=UNPRICED)])
    answer = ask(floor(10), now=now)
    assert answer.reason == "usage-points-unknown" and not answer.has_room
    assert answer.floor_window.unpriced_models == (UNPRICED,)
    assert UNPRICED in answer.why and points.PRICE_FIX in answer.why


def test_a_price_for_the_model_lifts_the_hold_and_the_numbers_then_decide(priced):
    now = ready_account()
    add_run("one", ended=now - 100, tokens=[stored()])
    add_run("two", ended=now - 90, tokens=[stored(model=UNPRICED)])
    assert ask(floor(10), now=now).reason == "usage-points-unknown"
    priced["table"] = table(Override(id=UNPRICED, number=1, prices={
        "input": 1.0, "output": 5.0, "cache_read": 0.1, "cache_write_5m": 1.25}))
    fits = ask(floor(80), now=now)
    assert fits.has_room and fits.reason == "under"
    assert fits.floor_window.state == "fits"
    assert fits.floor_window.unpriced_models == ()
    assert fits.floor_window.after.value == pytest.approx(81.0)
    short = ask(floor(82), now=now)
    assert not short.has_room and short.reason == "usage-points"


def test_a_profile_with_a_job_with_no_tokens_waits_until_it_leaves_the_profile():
    now = ready_account()
    add_run("one", ended=now - 100, tokens=[stored()])
    add_run("bare", ended=now - 90)
    answer = ask(floor(10), now=now)
    assert answer.reason == "usage-points-unknown"
    assert "no recorded tokens" in answer.why and "It clears on" in answer.why
    when_unknown_go = ask(floor(10, when_unknown="go"), now=now)
    assert not when_unknown_go.has_room


def test_a_stale_reading_with_a_known_rate_follows_when_usage_points_unknown():
    now = ready_account()
    add_run("one", ended=now - 100, tokens=[stored()])
    later = now + 3_600
    answer = ask(floor(10), now=later)
    assert answer.reason == "usage-points-unknown" and not answer.has_room
    assert "A reading that names this window clears it" in answer.why
    assert ask(floor(10, when_usage_points_unknown="go"), now=later).has_room


def test_a_claude_floor_counts_a_current_absence_until_a_session_names_the_window():
    now = ready_account(harness="claude", windows=(("5h", 300), ("7d", 10080))) + 1000
    add_run("profile", harness="claude", ended=now - 100, tokens=[stored()])
    rule = floor(90)

    def room(now):
        return ask(rule, now=now, harness="claude")

    assert room(now).reason == "usage-points-unknown"
    conn = readings.open_store()
    try:
        assert readings.keep_claude_answer(conn, "work", [
            readings.Reading("claude", "plan", 300, "five_hour", None, None,
                             now - 10, readings.CLAUDE_USAGE),
            readings.Reading("claude", "plan", 10080, "seven_day", 40, now + DAY,
                             now - 10, readings.CLAUDE_USAGE),
        ]) == 2
    finally:
        conn.close()

    assert room(now).has_room
    add_run("first", harness="claude", started=now)
    seed_readings("work", [41], start=now + 10, minutes=10080, reset=now + DAY,
                  source="session-usage")
    second = room(now + 10)
    assert second.has_room and second.reason == "under"
    assert second.floor_window.usage_points_left.value == 100.0
    assert second.floor_window.predicted.value == pytest.approx(4.0)
    assert second.floor_window.after.value == pytest.approx(96.0)
    assert "Claude reports no 5h window now, so it counts as 0% used." in second.why
    assert second.floor_windows[1].state == "no-rate"
    too_high = ask(floor(97), now=now + 10, harness="claude")
    assert not too_high.has_room and too_high.reason == "usage-points"
    missing = ask(rule, now=now + 10, harness="claude", work="no-profile")
    assert not missing.has_room and "no profile" in missing.why
    add_run("unpriced", work="no-price", harness="claude", ended=now, tokens=[stored(model=UNPRICED)])
    unpriced = ask(rule, now=now + 10, harness="claude", work="no-price")
    assert not unpriced.has_room and unpriced.floor_window.unpriced_models == (UNPRICED,)

    stale = room(now + 891)
    assert not stale.has_room and stale.reason == "usage-points-unknown"
    assert "the reading is stale or missing" in stale.why

    seed_readings("work", [20], start=now + 20, reset=now + 5 * 3600,
                  source="session-usage")
    resumed = room(now + 20)
    assert not resumed.has_room and resumed.reason == "usage-points"
    assert resumed.floor_window.usage_points_left.value == 80.0


def test_a_window_with_no_rate_from_two_days_is_checked_at_its_last_known_rate():
    now = ready_account()
    add_run("one", ended=now - 100, tokens=[stored()])
    later = now + 3 * DAY
    seed_readings("work", [20], start=later - 10, reset=later + 3_600)
    answer = ask(floor(10), now=later)
    window = answer.floor_window
    assert answer.has_room and window.state == "fits"
    assert window.predicted.value == pytest.approx(4.0)
    assert window.rate_age_s == pytest.approx(3 * DAY + 50)
    assert f"at its last known rate, {times.duration(3 * DAY + 50)} old" in answer.why


def test_a_rate_of_an_earlier_plan_epoch_is_never_used():
    now = ready_account()
    add_run("one", ended=now - 100, tokens=[stored()])
    config(account_row("work", "codex", tier="Bigger"))
    later = now + 3 * DAY
    seed_readings("work", [20], start=later - 10, reset=later + 3_600)
    answer = ask(floor(99), now=later)
    assert answer.has_room and answer.reason == "no-rate"
    assert answer.floor_window is None
    assert [item.state for item in answer.floor_windows] == ["no-rate"]
    assert "doesn't apply" in answer.why


@pytest.mark.parametrize("harness", ["muse", "antigravity"])
def test_a_window_with_no_rate_ever_known_is_not_held_by_the_floor(harness):
    windows = () if harness == "muse" else (("5h", 300),)
    config(account_row("free", harness, windows=windows))
    answer = ask(floor(99), now=1_800_000_000.0, harness=harness, account="free",
                 work="nothing-ended")
    assert answer.has_room and answer.reason == "no-rate"
    assert "doesn't apply" in answer.why


def test_a_mark_still_refuses_where_the_floor_does_not_apply():
    now = ready_account()
    config(account_row("work", "codex", tier="Bigger"))
    later = now + 3 * DAY
    seed_readings("work", [95], start=later - 10, reset=later + 3_600)
    answer = ask({"marks": [{"window": "5h", "percent": 90}], **floor(1)}, now=later)
    assert not answer.has_room and answer.reason == "at-mark"


def test_the_same_job_is_a_small_share_of_one_account_and_a_large_share_of_another():
    now = ready_account(extra=(account_row("roomy", "codex", home="roomy"),))
    times_read = seed_readings("roomy", [0, 3, 6, 9, 12, 15], start=now - 550)
    seed_flow("roomy", [unit(at + 50, scale=10) for at in times_read[:-1]])
    add_run("big", ended=now - 100, tokens=[stored(scale=10)])
    tight = ask(floor(50), now=now)
    roomy = ask(floor(50), now=now, account="roomy")
    assert tight.reason == "usage-points" and not tight.has_room
    assert roomy.has_room and roomy.floor_window.predicted.value < 5
    assert tight.floor_window.predicted.value > 30


def test_the_floors_shape_is_checked():
    assert limits.check_rule("codex", floor(-1)) == [
        "min_usage_points_left: -1 is not a number from 0 to 100"]
    assert limits.check_rule("codex", {"min_usage_points_left": True})
    assert limits.check_rule("codex", floor(5, when_usage_points_unknown="maybe")) == [
        "when_usage_points_unknown: 'maybe' is not wait or go"]
    parsed = limits.rule(floor(5))
    assert parsed.min_usage_points_left == 5.0
    assert parsed.when_usage_points_unknown == "wait"


@pytest.mark.parametrize(("value", "shown"), [
    (0.03, "under 0.1"), (0.0, "0.0"), (0.05, "0.1"), (4.26, "4.3"), (None, "?")])
def test_a_share_above_zero_that_rounds_to_nothing_is_under_a_tenth(value, shown):
    assert cli._points_text(value) == shown


def test_points_jobs_prints_a_tiny_share_as_under_a_tenth_and_json_keeps_it(clock):
    now = ready_account()
    clock["now"] = now
    add_run("tiny", ended=now - 100, tokens=[stored(scale=0.01)])
    result = points.usage_point_jobs()
    cost = next(item for item in result.profiles[0].costs if item.window == "5h")
    assert cost.typical.typical.value == pytest.approx(0.03)
    assert cost.as_dict()["typical"]["typical"]["value"] == pytest.approx(0.03)
    assert any("under 0.1 of 100" in line for line in cli.point_job_lines(result))
