"""The restart-point equations with their exact coefficients, the multipliers the model
table gives, and interfaces 1 and 2, which answered from the retired measure of past
sessions. The model table is built in each test."""

import json
import math
import subprocess
import sys

import pytest

from moxi.paths import Layout
from moxi_usage import api, models, thresholds

from conftest import doc, write_config

#: Three sets of inputs, each with w at 2.0 (every cache write for an hour).
ROWS = {
    "claude-fable-5-1": {"S": 51053, "P": 23116, "g": 2539, "w": 2.0},
    "claude-opus-5-5": {"S": 47058, "P": 23171, "g": 1476, "w": 2.0},
    "claude-opus-5": {"S": 45999, "P": 23050, "g": 1745, "w": 2.0},
}
#: Each model's cache-read price over its input price.
READS = {"claude-fable-5-1": 0.025, "claude-opus-5-5": 0.05, "claude-opus-5": 0.1}
#: What the exact equations give from those inputs, as whole-token thresholds.
EXACT = {
    "claude-fable-5-1": {"1x": 158_135, "1.5x": 331_397, "2x": 450_688},
    "claude-opus-5-5": {"1x": 100_808, "1.5x": 187_776, "2x": 247_653},
    "claude-opus-5": {"1x": 87_015, "1.5x": 153_380, "2x": 199_072},
}
#: The same inputs through the rounded coefficients 2.618 and 3.732, a few tokens lower.
ROUNDED = {
    "claude-fable-5-1": {"1x": 158_135, "1.5x": 331_393, "2x": 450_682},
    "claude-opus-5-5": {"1x": 100_807, "1.5x": 187_773, "2x": 247_650},
    "claude-opus-5": {"1x": 87_015, "1.5x": 153_378, "2x": 199_069},
}


def table(**extra):
    rows = {model: {"input": 10.0, "output": 50.0, "cache_read": 10.0 * r}
            for model, r in READS.items()}
    rows.update(extra)
    return models.Table(doc(rows))


def exact(model, mark):
    row = ROWS[model]
    return thresholds.mark_exact(row["S"], row["P"], row["g"], row["w"], READS[model], mark)


@pytest.mark.parametrize("model", sorted(EXACT))
@pytest.mark.parametrize("mark", thresholds.MARKS)
def test_the_exact_equations(model, mark):
    found = exact(model, mark)
    assert math.ceil(found) == EXACT[model][mark]
    row = ROWS[model]
    s, p, g, w, r = row["S"], row["P"], row["g"], 2.0, READS[model]
    n_star = math.sqrt(2 * (w * (s - p) + r * p) / (r * g))
    k = {"1x": 1.0, "1.5x": 1.5 + math.sqrt(1.25), "2x": 2 + math.sqrt(3)}[mark]
    assert found == pytest.approx(s + g * k * n_star, abs=1e-6)


@pytest.mark.parametrize("model", sorted(EXACT))
def test_the_rounded_coefficients_sit_a_few_tokens_under_the_exact_ones(model):
    row = ROWS[model]
    s, p, g, r = row["S"], row["P"], row["g"], READS[model]
    n_star = thresholds.optimum_calls(thresholds.restart_cost(s, p, 2.0, r), r, g)
    for mark, k in (("1x", 1.0), ("1.5x", 2.618), ("2x", 3.732)):
        assert round(s + g * k * n_star) == ROUNDED[model][mark]
    for mark in thresholds.MARKS:
        assert 0 <= EXACT[model][mark] - ROUNDED[model][mark] <= 7


def test_a_bracket_or_date_suffix_names_the_base_model():
    assert thresholds.base_model("claude-opus-5-5[1m]") == "claude-opus-5-5"
    assert thresholds.base_model("claude-opus-5-20260101") == "claude-opus-5"
    assert thresholds.base_model("gpt-5-2025-08-07") == "gpt-5"
    assert thresholds.base_model("gpt-5.3-codex") == "gpt-5.3-codex"
    assert thresholds.base_model("") is None and thresholds.base_model(None) is None


def _w(row, share=None, *, defaults=None):
    found = models.Table(doc({"m": row}, defaults=defaults)).lookup("m")
    return thresholds.write_multiplier(found, share)


ANTHROPIC = {"input": 4.0, "output": 20.0, "cache_write_5m": 5.0, "cache_write_1h": 8.0,
             "provider": "anthropic"}


def test_w_with_both_write_prices_weighs_them_by_the_one_hour_share():
    assert _w(ANTHROPIC, 1.0) == (2.0, None)
    assert _w(ANTHROPIC, 0.0) == (1.25, None)
    assert _w(ANTHROPIC, None) == (1.25, None)          # no request stated the split
    assert _w(ANTHROPIC, 0.5)[0] == pytest.approx(1.625)


def test_w_with_one_write_price_is_that_price_over_input_whatever_the_share():
    five = {"input": 4.0, "output": 20.0, "cache_write_5m": 5.0}
    hour = {"input": 4.0, "output": 20.0, "cache_write_1h": 6.0}
    assert _w(five, 1.0) == (1.25, None) and _w(five, None) == (1.25, None)
    assert _w(hour, 0.0) == (1.5, None)


def test_w_with_no_write_price_of_its_own_is_one():
    plain = {"input": 1.25, "output": 10.0, "cache_read": 0.125, "provider": "openai"}
    assert _w(plain, None) == (1.0, None)
    # A provider default fills both write prices for the lookup, but they are not the
    # row's own, so w stays 1.0.
    filled = _w(plain, 1.0, defaults={"openai": {"cache_write_5m": 1.0,
                                                 "cache_write_1h": 2.0}})
    assert filled == (1.0, None)
    # One write price of its own and one filled: the own one alone.
    partly = _w({**plain, "cache_write_5m": 1.5625}, 1.0,
                defaults={"openai": {"cache_write_1h": 2.0}})
    assert partly == (1.25, None)


def test_a_model_with_no_input_price_or_one_of_0_or_no_row_has_no_w():
    w, why = _w({"output": 20.0, "cache_write_5m": 5.0}, None)
    assert w is None and "no input price" in why
    w, why = _w({"input": 0.0, "output": 0.0, "cache_write_5m": 0.0}, None)
    assert w is None and "not above 0" in why
    w, why = thresholds.write_multiplier(table().lookup("nobody-knows"), None)
    assert w is None and "does not know nobody-knows" in why


# --- r from the model table ------------------------------------------------------------

def test_r_is_the_tables_cache_read_price_over_its_input_price():
    assert thresholds.read_multiplier("claude-opus-5", table=table()) == (0.1, None)
    lacking = table(**{"claude-new-1": {"input": 10.0, "output": 50.0}})
    assert thresholds.read_multiplier("claude-new-1", table=lacking) == (
        None, "the model table has no cache-read price for claude-new-1")
    assert thresholds.read_multiplier("claude-new-1", table=table()) == (
        None, "the model table does not know claude-new-1")


def test_a_cache_read_price_filled_from_the_providers_default_gives_no_r():
    rows = {"claude-new-1": {"input": 10.0, "output": 50.0, "provider": "anthropic"}}
    filled = models.Table(doc(rows, defaults={"anthropic": {"cache_read": 0.1}}))
    assert filled.lookup("claude-new-1").provenance.filled == ("cache_read",)
    assert thresholds.read_multiplier("claude-new-1", table=filled) == (
        None, "the model table has no cache-read price for claude-new-1")


def test_the_model_table_in_effect_gives_r():
    write_config('[[model]]\nid = "claude-opus-5"\ninput = 10.0\noutput = 50.0\n'
                 'cache_read = 1.0\n')
    assert thresholds.read_multiplier("claude-opus-5") == (0.1, None)


# --- what an estimate needs ------------------------------------------------------------

def folded(model, read=20_000):
    return thresholds.fold(thresholds.Call(40_000, cache_read=read, model=model)
                           for _ in range(4))


def test_a_point_keeps_what_an_estimate_needs_for_a_model_the_table_cannot_price():
    found = thresholds.point(folded("claude-new-1"), table=table(), marks=("1x",))
    state, held = folded("claude-new-1"), found.estimate
    assert (held.s, held.p, held.g, held.share_1h) == (state.s, state.p, state.growth(),
                                                       None)
    assert (held.row, held.words) == (None, None)
    assert (found.s, found.p, found.g, found.w, found.r) == (None,) * 5
    assert found.reason == "the model table does not know claude-new-1"
    assert found.marks["1x"].tokens is None and "estimate" not in found.as_dict()
    lacking = table(**{"claude-new-1": {"input": 10.0, "output": 50.0}})
    assert thresholds.point(folded("claude-new-1"), table=lacking).estimate is not None
    rows = {"claude-new-1": {"input": 10.0, "output": 50.0, "provider": "anthropic"}}
    filled = models.Table(doc(rows, defaults={"anthropic": {"cache_read": 0.1}}))
    assert thresholds.point(folded("claude-new-1"), table=filled).estimate is not None


def test_a_point_keeps_no_estimate_for_a_price_unstated_reads_no_model_or_no_table():
    assert thresholds.point(folded("claude-opus-5"), table=table()).estimate is None
    free = table(**{"claude-free-1": {"input": 0.0, "output": 0.0}})
    assert thresholds.point(folded("claude-free-1"), table=free).estimate is None
    zero = table(**{"claude-zero-1": {"input": 10.0, "output": 50.0, "cache_read": 0.0}})
    assert thresholds.point(folded("claude-zero-1"), table=zero).estimate is None
    unstated = thresholds.point(folded("claude-new-1", read=None), table=table())
    assert unstated.estimate is None
    assert thresholds.point(folded(None), table=table()).estimate is None
    write_config("[[model]\n")
    unreadable = thresholds.point(folded("claude-new-1"))
    assert "cannot be read" in unreadable.reason and unreadable.estimate is None


# --- interfaces 1 and 2, from the retired measure ---------------------------------------

@pytest.mark.parametrize("population", ["main", "subagent", "claude"])
def test_interface_1s_threshold_is_unavailable_with_the_retired_reason(population):
    found = api.threshold("claude-opus-5-5[1m]", "2x", population)
    assert isinstance(found, api.Threshold)
    assert (found.model, found.mark, found.population, found.tokens, found.exact) == (
        "claude-opus-5-5", "2x", population, None, None)
    assert found.reason == ("the measure of past sessions is retired; ask "
                            "session_restart_point")
    assert api.threshold("claude-opus-5", "2.5x").reason == found.reason
    assert api.threshold("claude-opus-5", "0.5x").reason == "'0.5x' is not a mark"


def test_interface_2s_restart_point_has_no_doc_and_no_rows():
    found = api.restart_point()
    assert isinstance(found, api.RestartPoint)
    assert (found.doc, found.rows, found.measured_at) == (None, (), None)
    assert found.problem == thresholds.RETIRED
    assert found.as_dict() == {"path": None, "measured": False,
                               "problem": thresholds.RETIRED, "rows": []}


def test_an_old_measure_file_is_left_in_place_and_read_by_nothing():
    old = Layout("usage").state_dir() / "restart-point.json"
    old.parent.mkdir(parents=True, exist_ok=True)
    old.write_text(json.dumps({"schema": 1, "models": {}}), encoding="utf-8")
    assert api.restart_point().doc is None and old.exists()
    assert str(old) not in [path for path, _ in thresholds.stamp()]


def test_the_stamp_changes_with_the_snapshot_and_the_config():
    before = thresholds.stamp()
    assert thresholds.stamp() == before
    snapshot = models.snapshot_path()
    snapshot.parent.mkdir(parents=True, exist_ok=True)
    snapshot.write_text(json.dumps(doc({})), encoding="utf-8")
    after_snapshot = thresholds.stamp()
    assert after_snapshot != before
    write_config('[[model]]\nid = "claude-opus-5"\ninput = 5.0\noutput = 25.0\n')
    assert thresholds.stamp() != after_snapshot
    assert str(Layout("usage").config_file()) in [path for path, _ in thresholds.stamp()]


def test_importing_the_module_loads_nothing_heavy():
    """A hook path imports it: no json, no dataclasses, none of usage's other modules,
    no core module until a threshold is asked for."""
    code = ("import sys; import moxi_usage.thresholds; "
            "print(' '.join(sorted(m for m in sys.modules if m in ('json', 'dataclasses', "
            "'sqlite3') or m.startswith(('moxi.', 'moxi_sessions', 'moxi_usage.')))))")
    out = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True,
                         text=True, check=True).stdout.split()
    assert out == ["moxi_usage.thresholds"]


# --- the multiple form ------------------------------------------------------------------

@pytest.mark.parametrize("mark,k", [
    ("1x", 1.0), ("1.5x", 1.5), ("2x", 2.0), ("2.25x", 2.25), ("2.5x", 2.5), ("3x", 3.0),
    ("1.0x", 1.0), ("2.50x", 2.5), ("10x", 10.0),
])
def test_a_multiple_is_k_x_with_k_at_least_1_and_at_most_two_places(mark, k):
    assert thresholds.cost_multiple(mark) == k
    assert thresholds.multiple(mark) == pytest.approx(k + math.sqrt(k * k - 1))


@pytest.mark.parametrize("mark", [
    "0.5x", "0x", "2.125x", "x", "2", "2.x", ".5x", "-2x", "+2x", "2,5x", "2.5X", " 2x",
    "2x ", "1e2x", "inf" + "x", "nanx", "٣x", "off", "", None, 2, 2.5,
])
def test_anything_else_is_no_multiple(mark):
    assert thresholds.cost_multiple(mark) is None
    assert thresholds.multiple(mark) is None


def test_the_named_marks_are_points_on_the_same_equation():
    for mark, at in thresholds.MARK_MULTIPLES.items():
        assert thresholds.multiple(mark) == at
        k = thresholds.cost_multiple(mark)
        assert at == pytest.approx(k + math.sqrt(k * k - 1), rel=1e-15)
    for model, marks in EXACT.items():
        for mark, tokens in marks.items():
            spelled = f"{thresholds.cost_multiple(mark):.2f}x"     # 1.00x, 1.50x, 2.00x
            assert math.ceil(exact(model, spelled)) == tokens


def test_a_multiple_past_2x_gives_a_threshold_past_the_2x_mark():
    row = ROWS["claude-opus-5-5"]
    r = READS["claude-opus-5-5"]
    found = exact("claude-opus-5-5", "2.5x")
    n_star = thresholds.optimum_calls(thresholds.restart_cost(row["S"], row["P"],
                                                              row["w"], r), r, row["g"])
    assert found == pytest.approx(row["S"] + row["g"] * (2.5 + math.sqrt(5.25)) * n_star)
    assert math.ceil(found) > EXACT["claude-opus-5-5"]["2x"]
    assert exact("claude-opus-5-5", "3x") > found


def test_mark_exact_refuses_what_is_not_a_mark():
    with pytest.raises(ValueError, match="'soon' is not a mark"):
        thresholds.mark_exact(1.0, 1.0, 1.0, 1.0, 1.0, "soon")


# --- percent marks ----------------------------------------------------------------------

@pytest.mark.parametrize("mark,n", [("1%", 1), ("30%", 30), ("90%", 90)])
def test_a_percent_mark_is_n_percent_from_1_to_90(mark, n):
    assert thresholds.window_percent(mark) == n
    assert thresholds.is_mark(mark)
    assert thresholds.multiple(mark) is None and thresholds.cost_multiple(mark) is None


@pytest.mark.parametrize("value", [
    "030%", "30.0%", " 30%", "30 %", "+30%", "30%\n", "30", "0%", "91%", "٣٠%", "３０%",
    "100%", "-5%", "%", "off", "", "3x", None, 30, 0.3, ["30%"],
])
def test_anything_else_is_no_percent_and_no_mark(value):
    assert thresholds.window_percent(value) is None
    assert thresholds.is_mark(value) is False


def test_the_named_marks_are_marks_and_no_percent():
    assert thresholds.MARKS == ("1x", "1.5x", "2x")
    for mark in thresholds.MARKS:
        assert thresholds.is_mark(mark)
        assert thresholds.window_percent(mark) is None
    assert thresholds.multiple("30%") is None and thresholds.cost_multiple("30%") is None
    assert api.is_mark is thresholds.is_mark and api.MARKS == ("1x", "1.5x", "2x")


def percent_point(model="claude-opus-5-5", calls=4, marks=("30%",)):
    state = thresholds.fold(thresholds.Call(40_000, cache_read=20_000, model=model)
                            for _ in range(calls))
    return thresholds.point(state, table=table(), marks=marks)


def test_the_point_leaves_a_percent_to_the_window():
    found = percent_point(marks=("30%", "1x"))
    share = found.marks["30%"]
    assert not share.available
    assert share.reason == "30% is a share of the context window, not of the restart point"
    assert found.marks["1x"].available
    assert "words" not in share.as_dict() and "model_id" not in found.as_dict()
    assert percent_point(calls=0).marks["30%"].reason == thresholds.NO_CONTEXT
    assert found.model_id == "claude-opus-5-5"
    dated = percent_point(model="claude-opus-5-5-20260101[1m]")
    assert (dated.model, dated.model_id) == ("claude-opus-5-5", "claude-opus-5-5-20260101[1m]")


@pytest.mark.parametrize("mark,window,tokens", [
    ("30%", 1_000_000, 300_000), ("7%", 200_000, 14_000), ("30%", 200_001, 60_001),
    ("90%", 1_000_000, 900_000), ("1%", 200_000, 2_000),
])
def test_a_percent_threshold_is_the_least_whole_count_at_or_above_its_share(
        mark, window, tokens):
    from moxi_usage import mark as listener

    found = percent_point(marks=(mark,))
    assert listener.bound_thresholds(found, hard_mark=None, reported_window=window) is None
    share = found.marks[mark]
    assert (share.tokens, share.reason, share.words) == (tokens, None, None)
    assert share.exact == window * thresholds.window_percent(mark) / 100
    assert share.tokens >= share.exact > share.tokens - 1


def test_a_percent_is_worked_out_in_whole_numbers():
    assert math.ceil(200_000 * 0.07) == 14_001          # the float runs one token high
    assert -(-200_000 * 7 // 100) == 14_000


def test_a_percent_has_no_mark_before_a_call():
    from moxi_usage import mark as listener

    found = percent_point(calls=0)
    listener.bound_thresholds(found, hard_mark=None, reported_window=1_000_000)
    assert found.marks["30%"].tokens is None
    assert found.marks["30%"].reason == thresholds.NO_CONTEXT


def test_a_percents_floor_is_the_lower_of_halfway_and_its_threshold():
    state = thresholds.fold(thresholds.Call(310_000, cache_read=300_000, model="m")
                            for _ in range(4))
    below = thresholds.Threshold("m", "30%", None, 300_000, None, 300_000.0)
    assert thresholds.floor_of(below, state) == 300_000          # halfway is 305,000
    above = thresholds.Threshold("m", "50%", None, 500_000, None, 500_000.0)
    assert thresholds.floor_of(above, state) == 405_000          # halfway
    named = thresholds.Threshold("m", "2x", None, 300_000, None, 300_000.0)
    assert thresholds.floor_of(named, state) == 305_000          # as it was
