"""A limit rule's shape, and the main windows a reader can give."""

import pytest

from moxi_usage import limits, readings, windows
from moxi_usage.limits import LimitMark, Rule, RuleError


def test_windows_names_what_each_reader_can_give():
    assert windows.windows("claude") == ("5h", "7d")
    assert windows.windows("codex") == ("5h", "7d")
    assert windows.windows("grok") == ("7d",)
    assert windows.windows("muse") == ("7d",)
    assert windows.windows("pi") == ()
    assert windows.windows("") == ()


def test_a_rule_with_no_marks_is_no_rule():
    found = limits.rule({})
    assert found == Rule()
    assert limits.rule({"when_unknown": "go"}).when_unknown == "go"
    assert limits.check_rule("claude", {}) == []
    assert limits.check_rule("grok", {}) == []


def test_a_rule_keeps_marks_wrap_marks_and_the_default():
    found = limits.rule({
        "plan": "codex",
        "marks": [{"window": "5h", "percent": 90}, {"window": "7d", "pace": 2.8}],
        "wrap_marks": [{"window": "5h", "percent": 92}],
    })
    assert found.plan == "codex"
    assert found.marks == (LimitMark("5h", 90.0, None), LimitMark("7d", None, 2.8))
    assert found.wrap_marks == (LimitMark("5h", 92.0, None),)
    assert found.when_unknown == "wait"
    assert limits.check_rule("claude", {
        "marks": [{"window": "7d opus", "percent": 80}, {"window": "60m", "percent": 1}],
        "wrap_marks": [{"window": "15m other", "percent": 0}],
    }) == []


@pytest.mark.parametrize("key, minutes", [
    ("5h", 300), ("7d", 10080), ("1m", 1), ("60m", 60),
    ("7d opus", 10080), ("5h weekly", 300), ("15m other", 15),
])
def test_a_window_key_parses_to_its_minutes(key, minutes):
    assert limits._window_minutes(key) == minutes
    limits.rule({"marks": [{"window": key, "percent": 1}]})


@pytest.mark.parametrize("key", [
    "5 hours", "0m", "7d plan", "7d codex", "5h  opus", "", "5H", "7d opus extra",
    "m", "5hplan", None, 300,
])
def test_a_window_key_that_does_not_parse_names_window(key):
    with pytest.raises(RuleError, match=r"window"):
        limits.rule({"marks": [{"window": key, "percent": 1}]})


@pytest.mark.parametrize("mark, said", [
    ({"window": "5h"}, "percent"),
    ({"window": "5h", "percent": 90, "pace": 1}, "percent"),
    ({"window": "5h", "percent": -0.1}, "percent"),
    ({"window": "5h", "percent": 100.1}, "percent"),
    ({"window": "5h", "percent": True}, "percent"),
    ({"window": "5h", "percent": "90"}, "percent"),
    ({"window": "5h", "percent": float("nan")}, "percent"),
    ({"window": "5h", "pace": 0}, "pace"),
    ({"window": "5h", "pace": -1}, "pace"),
    ({"window": "5h", "pace": True}, "pace"),
    ({"window": "5h", "pace": float("inf")}, "pace"),
    ({"percent": 1}, "window"),
])
def test_a_mark_of_bad_shape_names_its_key(mark, said):
    with pytest.raises(RuleError, match=said):
        limits.rule({"marks": [mark]})


def test_the_ends_of_the_percent_scale_and_a_pace_above_zero_pass():
    found = limits.rule({"marks": [
        {"window": "5h", "percent": 0}, {"window": "7d", "percent": 100},
        {"window": "60m", "pace": 0.1},
    ]})
    assert [mark.percent for mark in found.marks] == [0.0, 100.0, None]
    assert found.marks[2].pace == 0.1


def test_a_wrap_mark_takes_a_percent_only():
    with pytest.raises(RuleError, match="pace"):
        limits.rule({"wrap_marks": [{"window": "5h", "pace": 2}]})
    with pytest.raises(RuleError, match="percent"):
        limits.rule({"wrap_marks": [{"window": "5h"}]})
    limits.rule({"wrap_marks": [{"window": "5h", "percent": 92}]})


def test_a_rule_object_is_checked_by_the_same_shape_rules():
    # a Rule built by hand gets no pass that its mapping would not
    with pytest.raises(RuleError, match="marks\\[0\\].percent: give percent or pace"):
        limits.room("claude", Rule(marks=(LimitMark("5h"),)), now=1.0, pull=False)
    with pytest.raises(RuleError, match="wrap_marks\\[0\\].pace"):
        limits.room("claude", Rule(wrap_marks=(LimitMark("5h", pace=2.0),)), now=1.0,
                    pull=False)
    with pytest.raises(RuleError, match="marks\\[0\\].percent: a percent"):
        limits.room("claude", Rule(marks=(LimitMark("5h", percent=True),)), now=1.0,
                    pull=False)
    with pytest.raises(RuleError, match="when_unknown"):
        limits.room("claude", Rule(when_unknown="later"), now=1.0, pull=False)
    assert not readings.path().exists()


def test_a_rule_object_of_good_shape_is_judged_as_its_mapping():
    built = Rule(marks=(LimitMark("7d", 80),), wrap_marks=(LimitMark("5h", 92.0),))
    mapping = {"marks": [{"window": "7d", "percent": 80}],
               "wrap_marks": [{"window": "5h", "percent": 92}]}
    by_rule = limits.room("grok", built, now=1.0, pull=False)
    by_mapping = limits.room("grok", mapping, now=1.0, pull=False)
    assert by_rule.as_dict() == by_mapping.as_dict()
    assert by_rule.reason == "no-reader"


def test_a_rule_object_keeps_the_old_positional_fields_and_plan_parity():
    positional = Rule((LimitMark("5h", 90),), (), "go")
    assert positional == Rule(marks=(LimitMark("5h", 90),), when_unknown="go")
    mapped = {"marks": [{"window": "5h", "percent": 90}], "when_unknown": "go"}
    assert limits.room("codex", positional, now=1.0, pull=False) == limits.room(
        "codex", mapped, now=1.0, pull=False)

    planned = Rule((LimitMark("5h", 90),), (), "go", "codex")
    assert limits.room("opencode", planned, now=1.0, pull=False) == limits.room(
        "opencode", {**mapped, "plan": "codex"}, now=1.0, pull=False)


def test_an_unknown_field_is_named():
    with pytest.raises(RuleError, match="spend"):
        limits.rule({"spend": 1})
    with pytest.raises(RuleError, match="marks\\[0\\].note"):
        limits.rule({"marks": [{"window": "5h", "percent": 1, "note": "x"}]})


@pytest.mark.parametrize("plan", [None, 1, True, "", "opencode", "missing"])
def test_plan_names_a_harness_whose_limits_usage_reads(plan):
    with pytest.raises(RuleError, match="plan"):
        limits.rule({"plan": plan})


def test_check_rule_checks_the_selected_plan_reader():
    mark = {"marks": [{"window": "5h", "percent": 90}]}
    assert limits.check_rule("opencode", {**mark, "plan": "codex"}) == []
    assert limits.check_rule("opencode", mark) == [
        "opencode has no reader, so a limit rule cannot be read"]
    assert limits.check_rule("opencode", {**mark, "plan": "grok"}) == [
        "grok's reader does not give 5h"]


@pytest.mark.parametrize("value", ["later", "", 1, True])
def test_when_unknown_is_wait_or_go(value):
    with pytest.raises(RuleError, match="when_unknown"):
        limits.rule({"when_unknown": value})


def test_a_rule_that_is_not_a_table_is_refused():
    with pytest.raises(RuleError, match="rule"):
        limits.rule(["5h"])


def test_check_rule_lists_every_problem_and_rule_raises_the_first():
    mapping = {
        "spend": 1,
        "when_unknown": "later",
        "marks": [{"window": "soon", "percent": 200, "pace": 1, "note": "x"}],
        "wrap_marks": "5h",
    }
    problems = limits.check_rule("claude", mapping)
    assert problems[0].startswith("spend:")
    assert any(problem.startswith("when_unknown:") for problem in problems)
    assert any("not a window" in problem for problem in problems)
    assert any("not both" in problem for problem in problems)
    assert any(problem.startswith("marks[0].note:") for problem in problems)
    assert any(problem.startswith("wrap_marks:") for problem in problems)
    with pytest.raises(RuleError, match="spend"):
        limits.rule(mapping)


def test_marks_on_a_reader_window_are_accepted_and_a_harness_without_one_is_refused():
    mapping = {"marks": [{"window": "7d", "percent": 80}, {"window": "7d", "pace": 2.8}]}
    assert limits.check_rule("grok", mapping) == []
    assert limits.check_rule("muse", mapping) == []
    assert limits.check_rule("pi", {"wrap_marks": [{"window": "5h", "percent": 90}]}) == [
        "pi has no reader, so a limit rule cannot be read"]
    limits.rule(mapping)                       # the shape is good; the harness is not


def test_a_main_window_the_reader_does_not_give_is_named(monkeypatch):
    monkeypatch.setattr(limits, "windows", lambda harness: ("7d",))
    problems = limits.check_rule("claude", {"marks": [
        {"window": "5h", "percent": 90}, {"window": "5h", "pace": 1},
        {"window": "7d", "percent": 97}, {"window": "7d opus", "percent": 80},
        {"window": "60m", "percent": 10},
    ]})
    assert problems == ["claude's reader does not give 5h"]


def test_check_rule_reads_no_reading():
    limits.check_rule("claude", {"marks": [{"window": "5h", "percent": 90}]})
    limits.check_rule("grok", {"marks": [{"window": "7d", "percent": 80}]})
    assert not readings.path().exists()
