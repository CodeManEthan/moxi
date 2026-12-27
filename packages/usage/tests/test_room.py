"""Whether a harness has room under a limit rule.

No test starts Codex. A pull through turns is the fake `turns` fixture.
"""

import os
import time
from types import SimpleNamespace

import pytest
from moxi_sessions.api import UNKNOWN

from moxi_usage import limits, readings
from moxi_usage.readings import Reading

from conftest import write_config

NOW = 1793400000.0
MIN = 60.0
HOUR = 3600.0
DAY = 86400.0
WEEK = 10080 * 60.0


@pytest.fixture(autouse=True)
def turns(monkeypatch):
    """turns installed, with a pull that must not be reached unless a test says so."""
    state = SimpleNamespace(available=True, calls=[], answer=None, why=None)

    def pull(*, timeout_s):
        state.calls.append(timeout_s)
        if isinstance(state.answer, BaseException):
            raise state.answer
        return state.answer

    def puller():
        if state.why is not None:
            return None, state.why
        return pull, None

    monkeypatch.setattr(limits, "_turns_available", lambda _settings: state.available)
    monkeypatch.setattr(limits, "_puller", puller)
    return state


def codex(used, minutes, resets, observed, *, slot="primary", limit_id="codex"):
    return Reading("codex", limit_id, minutes, slot, used, resets, observed, "rollout",
                   "thread-1")


def claude(used, minutes, resets, observed, *, kind=None, limit_id="plan", session_id="s1"):
    slot = kind or {300: "five_hour", 10080: "seven_day"}.get(minutes)
    return Reading("claude", limit_id, minutes, slot, used, resets, observed,
                   "session-usage", session_id)


def put(*found, now=NOW):
    conn = readings.open_store()
    try:
        return readings.store(conn, found, now=now, days=8)
    finally:
        conn.close()


@pytest.fixture
def india():
    """The shown zone pinned to UTC+05:30, on a 24-hour clock, for one test, so a
    shown time reads the same on every machine and differs from UTC by more than
    whole hours."""
    from moxi_dev.testing import time_settings

    time_settings("Asia/Kolkata", "24-hour")
    yield


def ask(harness, rule, now=NOW):
    return limits.room(harness, rule, now=now, pull=False)


def percent(window, value):
    return {"window": window, "percent": value}


def pace(window, value):
    return {"window": window, "pace": value}


def test_a_five_hour_mark_uses_an_explicit_absence_during_a_weekly_only_session():
    mark = {"marks": [percent("5h", 75)]}
    assert not ask("claude", mark).has_room
    conn = readings.open_store()
    try:
        readings.keep_claude_answer(conn, "claude", [
            Reading("claude", "plan", 300, "five_hour", None, None,
                    NOW - 60, readings.CLAUDE_USAGE),
            Reading("claude", "plan", 10080, "seven_day", 40, NOW + DAY,
                    NOW - 60, readings.CLAUDE_USAGE),
        ])
    finally:
        conn.close()
    assert ask("claude", mark).has_room
    put(claude(80, 10080, NOW + DAY, NOW - 30))
    during = ask("claude", mark)
    assert during.has_room and during.windows[0].used_percent == 0
    put(claude(80, 300, NOW + HOUR, NOW - 10))
    assert ask("claude", mark).reason == "at-mark"


# --- no rule, no reader ---------------------------------------------------------------

def test_no_rule_is_room_and_reads_no_store():
    for harness in ("claude", "codex", "grok"):
        answer = limits.room(harness, now=NOW)
        assert answer.has_room is True
        assert answer.reason == "no-rule"
        assert answer.window is None and answer.wrap is False
        assert answer.room_at is None and answer.windows == ()
        assert answer.why == f"{harness} has no limit rule, so it has room."
    assert limits.room("muse", {}, now=NOW) == limits.room("muse", None, now=NOW)
    assert not readings.path().exists()
    body = limits.room("claude", now=NOW).as_dict()
    assert body["unknown"] == ["used_percent", "resets_at", "age_s"]
    assert body["has_room"] is True and body["room_at"] is None


def test_a_wrap_only_rule_is_no_rule_and_its_wrap_is_still_worked_out():
    put(claude(95.0, 300, NOW + HOUR, NOW - MIN))
    over = ask("claude", {"wrap_marks": [percent("5h", 92)]})
    assert over.has_room is True and over.reason == "no-rule" and over.wrap is True
    assert over.window is None and over.room_at is None
    assert over.why.endswith("A wrap mark is over.")
    assert over.windows[0].kind == "wrap" and over.windows[0].over is True
    under = ask("claude", {"wrap_marks": [percent("5h", 99)]})
    assert under.wrap is False and under.why == "claude has no limit rule, so it has room."


def test_a_wrap_mark_over_on_a_stale_reading_still_wraps():
    put(claude(95.0, 300, NOW + HOUR, NOW - 2000))
    answer = ask("claude", {"wrap_marks": [percent("5h", 92)]})
    assert answer.wrap is True and answer.windows[0].state == "stale"
    quiet = ask("claude", {"wrap_marks": [percent("5h", 99)]})
    assert quiet.wrap is False and quiet.windows[0].over is False


def test_a_window_groks_reader_does_not_give_is_no_reader_and_reads_no_store():
    rule = {"marks": [percent("5h", 90), percent("7d", 80)],
            "wrap_marks": [percent("5h", 92)]}
    answer = ask("grok", rule)
    assert answer.has_room is False and answer.reason == "no-reader"
    assert answer.window is None and answer.wrap is False and answer.room_at is None
    assert answer.why == "grok's reader does not give 5h"
    assert [item.state for item in answer.windows] == ["unavailable", "unread",
                                                        "unavailable"]
    # wrap marks alone are still no rule: there is nothing to refuse room for
    only = ask("grok", {"wrap_marks": [percent("7d", 80)]})
    assert only.reason == "no-rule" and only.has_room is True and only.wrap is False


def test_a_main_window_the_reader_does_not_give_is_no_reader(monkeypatch):
    monkeypatch.setattr(limits, "windows",
                        lambda name: ("7d",) if name == "claude" else ())
    put(claude(99.0, 300, NOW + HOUR, NOW - MIN),
        claude(80.0, 10080, NOW + DAY, NOW - MIN))
    answer = ask("claude", {"marks": [percent("5h", 90)],
                            "wrap_marks": [percent("7d", 50)]})
    assert answer.reason == "no-reader" and answer.has_room is False
    assert answer.window is None and answer.wrap is True
    assert answer.why == "claude's reader does not give 5h"
    five, week = answer.windows
    assert five.over is False and five.used_percent is UNKNOWN and five.state == "unavailable"
    assert week.over is True and week.used_percent == 80.0 and week.kind == "wrap"


def test_a_rule_whose_shape_is_refused_raises_and_reads_no_store():
    with pytest.raises(limits.RuleError, match="percent"):
        limits.room("claude", {"marks": [percent("5h", 200)]}, now=NOW)
    with pytest.raises(limits.RuleError, match="rule"):
        limits.room("claude", ["5h"], now=NOW)
    assert not readings.path().exists()


# --- the one over test ----------------------------------------------------------------

def test_a_percent_mark_is_over_at_the_mark_and_under_below_it(india):
    reset = NOW + HOUR
    put(claude(90.0, 300, reset, NOW - MIN))
    answer = ask("claude", {"marks": [percent("5h", 90)]})
    assert answer.has_room is False and answer.reason == "at-mark"
    assert answer.window == "5h" and answer.used_percent == 90.0
    assert answer.room_at == reset and answer.age_s == MIN
    assert answer.windows[0].over is True and answer.windows[0].state == "fresh"
    # the line shows the local time (05:10 at UTC+05:30); the fields keep UTC
    assert answer.why.endswith("at or past 90%. Room at 05:10.")
    assert limits.iso(reset) not in answer.why
    body = answer.as_dict()
    assert body["room_at"] == limits.iso(reset) and "unknown" not in body
    assert body["has_room"] is False and body["windows"][0]["over"] is True


def test_a_percent_just_under_the_mark_on_a_current_reading_has_room():
    put(claude(89.0, 300, NOW + HOUR, NOW - MIN))
    answer = ask("claude", {"marks": [percent("5h", 90)]})
    assert answer.has_room is True and answer.reason == "under" and answer.wrap is False
    assert answer.room_at is None and answer.window == "5h"
    assert "1 point under its mark of 90%" in answer.why
    assert answer.windows[0].over is False


def test_zero_and_100_are_percents():
    put(claude(0.0, 300, NOW + HOUR, NOW - MIN))
    assert ask("claude", {"marks": [percent("5h", 0)]}).reason == "at-mark"
    assert ask("claude", {"marks": [percent("5h", 100)]}).reason == "under"


def test_a_reading_over_its_mark_stays_over_when_it_is_stale():
    reset = NOW + HOUR
    put(claude(95.0, 300, reset, NOW - 2000))
    answer = ask("claude", {"marks": [percent("5h", 90)],
                            "wrap_marks": [percent("5h", 92)]})
    assert answer.has_room is False and answer.reason == "at-mark"
    assert answer.room_at == reset and answer.wrap is True
    assert answer.windows[0].state == "stale" and answer.windows[0].over is True
    assert answer.age_s == 2000


def test_a_stale_reading_under_its_mark_cannot_be_told():
    put(claude(10.0, 300, NOW + HOUR, NOW - 2000))
    waiting = ask("claude", {"marks": [percent("5h", 90)]})
    assert waiting.has_room is False and waiting.reason == "stale"
    assert waiting.room_at is None and waiting.windows[0].over is False
    assert "past limits.max_age_s" in waiting.why
    assert "no room until a newer reading" in waiting.why
    going = ask("claude", {"marks": [percent("5h", 90)], "when_unknown": "go"})
    assert going.has_room is True and going.reason == "stale"
    assert "The rule says go, so it has room." in going.why


def test_a_reading_at_max_age_is_current_and_one_second_older_is_stale():
    put(claude(10.0, 300, NOW + HOUR, NOW - 901))
    assert ask("claude", {"marks": [percent("5h", 90)]}, now=NOW).reason == "stale"
    assert ask("claude", {"marks": [percent("5h", 90)]}, now=NOW - 1).reason == "under"
    assert ask("claude", {"marks": [percent("5h", 90)]}, now=NOW - 1).age_s == 900


def test_max_age_comes_from_limits_max_age_s():
    write_config("[limits]\nmax_age_s = 100\n")
    put(claude(10.0, 300, NOW + HOUR, NOW - 101))
    assert ask("claude", {"marks": [percent("5h", 90)]}, now=NOW).reason == "stale"
    assert ask("claude", {"marks": [percent("5h", 90)]}, now=NOW - 51).reason == "under"


def test_age_counts_from_the_last_report_of_the_figures():
    reset = NOW + 3 * HOUR
    result = [{"kind": "five_hour", "percentUsed": 25, "resetsAt": reset}]
    readings.add_claude(result, observed_at=NOW - 40 * MIN, session_id="b", now=NOW)
    readings.add_claude(result, observed_at=NOW - 2 * MIN, session_id="b", now=NOW)
    answer = ask("claude", {"marks": [percent("5h", 90)]})
    assert answer.reason == "under" and answer.age_s == 2 * MIN
    rows = limits.limits(harness="claude", now=NOW, pull=False).of("claude")
    five = next(row for row in rows if row.label == "5h")
    assert answer.age_s == five.age_s


def test_a_pace_mark_at_0_percent_at_the_start_is_under():
    put(claude(0.0, 10080, NOW + WEEK, NOW))
    answer = ask("claude", {"marks": [pace("7d", 2.8)]})
    assert answer.has_room is True and answer.reason == "under"
    assert answer.windows[0].line_percent == pytest.approx(0.0)
    assert answer.windows[0].over is False and answer.room_at is None


def test_a_pace_mark_is_over_only_strictly_above_its_line():
    length = 300 * 60.0
    reset = NOW + length / 2
    put(claude(50.0, 300, reset, NOW - MIN))
    on_line = ask("claude", {"marks": [pace("5h", 1)]})
    assert on_line.has_room is True and on_line.windows[0].line_percent == pytest.approx(50)
    assert on_line.windows[0].over is False


def test_a_pace_mark_above_its_line_names_when_the_line_catches_the_percent(india):
    length = 300 * 60.0
    reset = NOW + length / 2
    start = reset - length
    put(claude(50.1, 300, reset, NOW - MIN))
    answer = ask("claude", {"marks": [pace("5h", 1)]})
    assert answer.has_room is False and answer.reason == "pace"
    assert answer.room_at == pytest.approx(start + 0.501 * length)
    assert answer.room_at < reset
    assert "pace 1" in answer.why and answer.why.endswith("Room at 04:10.")
    assert answer.as_dict()["room_at"] == limits.iso(answer.room_at)


def test_a_pace_room_at_is_never_later_than_the_reset():
    put(claude(100.0, 10080, NOW + WEEK, NOW))
    answer = ask("claude", {"marks": [pace("7d", 0.1)]})
    assert answer.reason == "pace" and answer.room_at == pytest.approx(NOW + WEEK)


def test_the_weekly_pace_line_reaches_80_percent_at_two_sevenths_of_the_week():
    reset = NOW + WEEK
    moment = NOW + (2.0 / 7.0) * WEEK
    put(claude(80.0, 10080, reset, moment), now=moment)
    rule = {"marks": [percent("7d", 80), pace("7d", 2.8)]}
    answer = ask("claude", rule, now=moment)
    assert answer.windows[1].line_percent == pytest.approx(80.0)
    assert answer.windows[1].over is False
    assert answer.windows[0].over is True
    assert answer.reason == "at-mark" and answer.room_at == pytest.approx(reset)


def test_a_pace_mark_and_a_percent_mark_on_one_window_use_the_later_room_at():
    # 80% is over the pace line at the start, and at the percent mark. The percent
    # mark clears at the reset, which is later, so it decides even though it is second.
    put(claude(80.0, 10080, NOW + WEEK, NOW))
    answer = ask("claude", {"marks": [pace("7d", 2.8), percent("7d", 80)]})
    assert answer.reason == "at-mark" and answer.room_at == pytest.approx(NOW + WEEK)
    assert answer.windows[0].over is True and answer.windows[1].over is True


def test_a_pace_mark_decides_when_it_is_the_only_one_over():
    reset = NOW + WEEK
    moment = NOW + (1.0 / 7.0) * WEEK
    put(claude(50.0, 10080, reset, moment), now=moment)
    answer = ask("claude", {"marks": [percent("7d", 80), pace("7d", 2.8)]}, now=moment)
    assert answer.windows[1].line_percent == pytest.approx(40.0)
    assert answer.reason == "pace" and answer.has_room is False
    assert answer.room_at == pytest.approx(NOW + (50.0 / 280.0) * WEEK)
    assert answer.windows[0].over is False and answer.windows[1].over is True


def test_a_window_that_has_reset_is_under_however_old_the_reading_is():
    put(claude(100.0, 300, NOW - HOUR, NOW - 2 * HOUR))
    answer = ask("claude", {"marks": [percent("5h", 90)], "wrap_marks": [percent("5h", 92)]})
    assert answer.has_room is True and answer.reason == "under" and answer.wrap is False
    assert answer.windows[0].state == "reset" and answer.windows[0].over is False
    assert answer.used_percent == 100.0
    assert "counts as 0%" in answer.why
    paced = ask("claude", {"marks": [pace("5h", 2.8)]})
    assert paced.reason == "under" and paced.windows[0].over is False
    assert "under its pace of 2.8" in paced.why


def test_a_window_no_longer_reported_still_counts_as_reset_room():
    put(codex(100.0, 300, NOW - HOUR, NOW - 2 * HOUR),
        codex(20.0, 10080, NOW + DAY, NOW - MIN))
    answer = ask("codex", {"marks": [percent("5h", 90)]})
    assert answer.has_room is True and answer.reason == "under"
    assert answer.age_s is UNKNOWN
    assert answer.windows[0].state == "reset" and answer.windows[0].over is False
    assert "counts as 0%" in answer.why


def test_a_window_with_no_reading_is_unread_and_names_the_history():
    five = ask("claude", {"marks": [percent("5h", 90)]})
    assert five.reason == "unread" and five.has_room is False and five.window == "5h"
    assert "Claude has not reported this window in the last 8 days" in five.why
    short = ask("claude", {"marks": [percent("60m", 50)]})
    assert short.reason == "unread" and short.window == "60m"
    scoped = ask("claude", {"marks": [percent("7d opus", 80)]})
    assert scoped.reason == "unread" and scoped.window == "7d opus"
    week = ask("codex", {"marks": [percent("7d", 90)]})
    assert "no Codex reading of this window in the last 8 days" in week.why
    going = ask("claude", {"marks": [percent("5h", 90)], "when_unknown": "go"})
    assert going.has_room is True and going.reason == "unread"


def test_a_scoped_window_that_has_been_read_is_judged():
    put(claude(30.0, 10080, NOW + DAY, NOW - MIN, kind="seven_day_opus", limit_id="opus"))
    answer = ask("claude", {"marks": [percent("7d opus", 80)]})
    assert answer.reason == "under" and answer.window == "7d opus"
    assert answer.used_percent == 30.0


def test_unavailable_marks_say_whether_they_need_turns(turns):
    put(claude(None, 300, NOW + HOUR, NOW - MIN))
    missing = ask("claude", {"marks": [percent("5h", 90)]})
    assert missing.reason == "unavailable" and "has no percent" in missing.why
    assert missing.windows[0].state == "unavailable"
    turns.available = False
    put(claude(10.0, 10080, NOW + DAY, NOW - MIN, kind="seven_day_opus", limit_id="opus"))
    down = ask("claude", {"marks": [percent("5h", 90), percent("7d opus", 50)]})
    assert down.reason == "unavailable"
    assert "turns is not installed" in down.why
    assert down.used_percent is UNKNOWN
    assert all(item.state == "unavailable" for item in down.windows)
    opened = ask("claude", {"marks": [percent("5h", 90)], "when_unknown": "go"})
    assert opened.has_room is True and opened.reason == "unavailable"


def test_a_known_no_beats_a_window_that_cannot_be_told():
    put(claude(95.0, 300, NOW + HOUR, NOW - MIN),
        claude(10.0, 10080, NOW + DAY, NOW - 2000))
    answer = ask("claude", {"marks": [percent("5h", 90), percent("7d", 90)]})
    assert answer.reason == "at-mark" and answer.window == "5h" and answer.has_room is False


def test_the_first_window_that_cannot_be_told_decides():
    put(claude(10.0, 300, NOW + HOUR, NOW - 2000),
        claude(10.0, 10080, NOW + DAY, NOW - MIN))
    first = ask("claude", {"marks": [percent("5h", 90), percent("7d", 90)]})
    assert first.reason == "stale" and first.window == "5h"
    later = ask("claude", {"marks": [percent("7d", 90), percent("5h", 90)]})
    assert later.reason == "stale" and later.window == "5h"


def test_the_over_mark_with_the_latest_room_at_decides():
    put(claude(95.0, 300, NOW + HOUR, NOW - MIN),
        claude(95.0, 10080, NOW + DAY, NOW - MIN))
    answer = ask("claude", {"marks": [percent("5h", 90), percent("7d", 90)]})
    assert answer.window == "7d" and answer.room_at == NOW + DAY
    assert answer.reason == "at-mark"


def test_an_equal_room_at_goes_to_the_first_mark():
    reset = NOW + DAY
    put(claude(95.0, 300, reset, NOW - MIN), claude(95.0, 10080, reset, NOW - MIN))
    answer = ask("claude", {"marks": [percent("5h", 90), percent("7d", 90)]})
    assert answer.window == "5h" and answer.room_at == reset
    swapped = ask("claude", {"marks": [percent("7d", 90), percent("5h", 90)]})
    assert swapped.window == "7d"


def test_under_can_be_decided_by_the_pace_line():
    moment = NOW + WEEK / 7
    put(claude(30.0, 10080, NOW + WEEK, moment), now=moment)
    answer = ask("claude", {"marks": [percent("7d", 80), pace("7d", 2.8)]}, now=moment)
    assert answer.reason == "under" and answer.has_room is True
    assert "10 points under its pace line of 40%" in answer.why


def test_under_picks_the_mark_with_the_least_room_left():
    put(claude(80.0, 300, NOW + HOUR, NOW - MIN),
        claude(50.0, 10080, NOW + DAY, NOW - MIN))
    closer = ask("claude", {"marks": [percent("5h", 90), percent("7d", 90)]})
    assert closer.reason == "under" and closer.window == "5h"
    assert "10 points under its mark of 90%" in closer.why
    put(claude(89.0, 10080, NOW + DAY, NOW - 30, session_id="s2"))
    weekly = ask("claude", {"marks": [percent("5h", 90), percent("7d", 90)]})
    assert weekly.window == "7d" and "1 point under its mark of 90%" in weekly.why


def test_an_equal_headroom_goes_to_the_first_mark():
    put(claude(80.0, 300, NOW + HOUR, NOW - MIN),
        claude(87.0, 10080, NOW + DAY, NOW - MIN))
    answer = ask("claude", {"marks": [percent("5h", 90), percent("7d", 97)]})
    assert answer.reason == "under" and answer.window == "5h"


def test_wrap_is_independent_of_room():
    put(claude(93.0, 300, NOW + HOUR, NOW - MIN))
    both = ask("claude", {"marks": [percent("5h", 90)], "wrap_marks": [percent("5h", 92)]})
    assert both.has_room is False and both.wrap is True and both.reason == "at-mark"
    room_only = ask("claude", {"marks": [percent("5h", 97)],
                               "wrap_marks": [percent("5h", 92)]})
    assert room_only.has_room is True and room_only.wrap is True and room_only.reason == "under"
    assert [item.kind for item in room_only.windows] == ["mark", "wrap"]


def test_a_rule_object_answers_the_same_as_its_mapping():
    put(claude(40.0, 300, NOW + HOUR, NOW - MIN))
    mapping = {"marks": [percent("5h", 90), pace("7d", 2.8)],
               "wrap_marks": [percent("5h", 92)], "when_unknown": "go"}
    assert ask("claude", mapping) == ask("claude", limits.rule(mapping))


def test_codex_uses_the_same_over_test():
    put(codex(10.0, 300, NOW + HOUR, NOW - MIN))
    answer = ask("codex", {"marks": [percent("5h", 90)]})
    assert answer.reason == "under" and answer.used_percent == 10.0


def test_a_cross_harness_rule_reads_the_named_plan_and_keeps_the_entry_harness():
    put(codex(10.0, 300, NOW + HOUR, NOW - MIN))
    answer = ask("opencode", {"plan": "codex", "marks": [percent("5h", 90)]})
    assert answer.harness == "opencode"
    assert answer.reason == "under" and answer.used_percent == 10.0
    assert answer.windows[0].state == "fresh"

    empty = ask("opencode", {"plan": "codex", "marks": [percent("7d", 90)]})
    assert empty.reason == "unread"
    assert "no Codex reading" in empty.why


def test_an_explicit_same_harness_plan_is_the_default():
    put(codex(10.0, 300, NOW + HOUR, NOW - MIN))
    mapping = {"marks": [percent("5h", 90)]}
    assert ask("codex", mapping) == ask("codex", {**mapping, "plan": "codex"})


def test_a_cross_harness_rule_accepts_only_the_plan_harness_account(tmp_path):
    write_config(
        f'[[usage_account]]\nid = "codex-plan"\nname = "Codex plan"\n'
        f'harness = "codex"\nhome = {str(tmp_path / "codex")!r}\ndefault = true\n'
        f'[[usage_account]]\nid = "opencode-lane"\nname = "OpenCode lane"\n'
        f'harness = "opencode"\nhome = {str(tmp_path / "opencode")!r}\ndefault = true\n')
    mapping = {"plan": "codex", "marks": [percent("5h", 90)]}
    answer = limits.room("opencode", mapping, usage_account="codex-plan", now=NOW,
                         pull=False)
    assert answer.usage_account_id == "codex-plan"
    with pytest.raises(ValueError, match="belongs to opencode, not codex"):
        limits.room("opencode", mapping, usage_account="opencode-lane", now=NOW,
                    pull=False)


def test_a_cross_harness_plan_selects_the_account_even_with_no_marks(tmp_path):
    write_config(
        f'[[usage_account]]\nid = "codex-plan"\nname = "Codex plan"\n'
        f'harness = "codex"\nhome = {str(tmp_path / "codex")!r}\ndefault = true\n'
        f'[[usage_account]]\nid = "opencode-lane"\nname = "OpenCode lane"\n'
        f'harness = "opencode"\nhome = {str(tmp_path / "opencode")!r}\ndefault = true\n')
    answer = limits.room("opencode", {"plan": "codex"}, now=NOW, pull=False)
    assert answer.usage_account_id == "codex-plan"
    with pytest.raises(ValueError, match="belongs to opencode, not codex"):
        limits.room("opencode", {"plan": "codex"}, usage_account="opencode-lane",
                    now=NOW, pull=False)


def test_pull_refreshes_a_stale_codex_reading_before_the_answer(turns):
    # Older than the Codex pull (600s) and still inside limits.max_age_s (900s), so
    # the stored reading is under and a pull is due.
    put(codex(5.0, 300, NOW + HOUR, NOW - 700))
    stale = limits.room("codex", {"marks": [percent("5h", 10)]}, now=NOW, pull=False)
    assert stale.reason == "under" and stale.used_percent == 5.0 and turns.calls == []
    turns.answer = SimpleNamespace(
        payload={"rateLimits": {"limitId": "codex", "planType": "pro",
                                "primary": {"usedPercent": 12.0, "windowDurationMins": 300,
                                            "resetsAt": NOW + HOUR},
                                "secondary": {"usedPercent": 33.0,
                                              "windowDurationMins": 10080,
                                              "resetsAt": NOW + DAY}}},
        received_at=NOW - 1, via="host")
    pulled = limits.room("codex", {"marks": [percent("5h", 10)]}, now=NOW, pull=True)
    assert turns.calls == [3.0]
    assert pulled.reason == "at-mark" and pulled.used_percent == 12.0


def test_room_is_on_usage_interface_6():
    from moxi import modules

    from moxi_usage import api, module
    from moxi_usage import windows as window_names

    assert module.INTERFACES == set(range(1, 23))
    found = modules.load("usage", interface=6)
    assert found.ok and found.api is api
    assert modules.load("usage", interface=7).ok
    assert modules.load("usage", interface=8).ok
    assert modules.load("usage", interface=9).ok
    assert modules.load("usage", interface=10).ok
    assert modules.load("usage", interface=11).ok
    assert modules.load("usage", interface=12).ok
    assert modules.load("usage", interface=13).ok
    assert modules.load("usage", interface=15).ok
    assert modules.load("usage", interface=17).ok
    assert modules.load("usage", interface=19).ok
    assert modules.load("usage", interface=20).ok
    assert modules.load("usage", interface=22).ok
    assert api.room is limits.room
    assert api.windows is window_names.windows
    assert api.rule is limits.rule and api.check_rule is limits.check_rule
    assert api.Rule is limits.Rule and api.LimitMark is limits.LimitMark
    assert issubclass(api.RuleError, ValueError)
