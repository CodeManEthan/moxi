"""Estimated marks for a model the table can't price: the id rule that finds a model's
previous version, the ratios and window an estimate takes, the words that say so, what is
kept per table, and the listener firing at an estimate. Each table is the test's own,
built here, except the sweep over the shipped one."""

import datetime
import json
import math
import re
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from moxi.paths import Layout
from moxi_sessions import api as sessions
from moxi_usage import estimates, mark, models, thresholds
from moxi_usage.settings import Override

from conftest import doc

#: 2026-10-30 22:40 UTC.
NOW = 1793400000.0
TODAY = "2026-10-30"
PRICED = {"input": 10.0, "output": 50.0, "cache_read": 0.5}
UPDATE = "for the real numbers run moxi usage prices update"
#: The rows the examples borrow from, and a prefix with no Opus.
EXAMPLE_ROWS = ("claude-opus-5-5", "claude-sonnet-5-5", "gpt-6.1-sol", "gpt-6-luna",
                "xai/grok-4.7", "xai/grok-4.6", "meta/muse-wonder-1.0",
                "us.anthropic.claude-opus-5-5", "openrouter/anthropic/claude-sonnet-5-5")


@pytest.fixture(autouse=True)
def fresh():
    estimates.reset()
    mark.reset()
    yield
    estimates.reset()
    mark.reset()


def table(rows=(), *, extra=None, snapshot=None, overrides=(), prefixes=None):
    """A model table of `rows` (ids priced alike) and `extra` (id to its row)."""
    found = {row: dict(PRICED) for row in rows}
    found.update(extra or {})
    return models.Table(doc(found, prefixes=prefixes), snapshot, overrides)


def previous(model, rows=EXAMPLE_ROWS, **kwargs):
    return estimates.previous(model, table=table(rows), **kwargs)


# --- the id rule ------------------------------------------------------------------------

@pytest.mark.parametrize("model,found", [
    ("claude-opus-5-6", "claude-opus-5-5"),
    ("claude-opus-5-6-20261220", "claude-opus-5-5"),
    ("claude-sonnet-5-6[1m]", "claude-sonnet-5-5"),
    ("gpt-6.2-sol", "gpt-6.1-sol"),
    ("gpt-6.2-luna", "gpt-6-luna"),
    ("grok-4.8", "xai/grok-4.7"),
    ("muse-wonder-1.1", "meta/muse-wonder-1.0"),
    ("us.anthropic.claude-opus-5-6", "us.anthropic.claude-opus-5-5"),
    ("openrouter/anthropic/claude-opus-5-6", None),
    ("gemini-4-neon-high", None),
    ("grok-4.7-fast", None),
    ("claude-nobody-9", None),
])
def test_the_examples(model, found):
    assert previous(model) == found


def test_grok_4_7_unknown_borrows_from_4_6():
    rows = tuple(row for row in EXAMPLE_ROWS if row != "xai/grok-4.7")
    assert previous("grok-4.7", rows) == "xai/grok-4.6"


def test_parse_reads_the_version_and_the_words_around_it():
    assert estimates.parse("claude-opus-5-6") == ("", ("claude", "opus"), (), (5, 6))
    assert estimates.parse("gpt-6.2-sol") == ("", ("gpt",), ("sol",), (6, 2))
    assert estimates.parse("claude-nobody-9") == ("", ("claude", "nobody"), (), (9, 0))
    assert estimates.parse("claude-opus-5-10") == ("", ("claude", "opus"), (), (5, 10))
    assert estimates.parse("xai/grok-4.7-fast") == ("xai", ("grok",), ("fast",), (4, 7))
    assert estimates.parse("a/b/claude-opus-5") == ("a/b", ("claude", "opus"), (), (5, 0))


@pytest.mark.parametrize("model", [
    "claude-opus-5-6-1",          # three numbers in the run
    "gpt-6.2-1",                  # a dotted number counts as two
    "5-6-opus",                   # no word before the version
    "gpt-4.20",                   # 4.2 or a twentieth
    "llama-4-70b",                # a digit in another word is a size
    "gpt-4o-mini",                # a word with a digit, no plain number
    "model-123",                  # three digits is no plain number
    "claude--opus-5",             # an empty word
    "", None, "opus",
])
def test_parse_gives_no_version_where_there_is_doubt(model):
    assert estimates.parse(model) is None


def test_a_bracket_suffix_and_a_date_come_off_both_ids():
    assert previous("claude-opus-5-6[1m]", ("claude-opus-5-5-20260101",)) == \
        "claude-opus-5-5-20260101"
    assert previous("claude-opus-5-6-2026-12-20", ("claude-opus-5-5",)) == "claude-opus-5-5"


def test_a_bare_id_looks_bare_then_under_its_provider_then_the_fixed_prefixes():
    assert previous("claude-x-2", ("claude-x-1", "acme/claude-x-1",
                                   "anthropic/claude-x-1"), provider="acme") == "claude-x-1"
    assert previous("claude-x-2", ("acme/claude-x-1", "anthropic/claude-x-1"),
                    provider="acme") == "acme/claude-x-1"
    assert previous("claude-x-2", ("acme/claude-x-1", "anthropic/claude-x-1")) == \
        "anthropic/claude-x-1"
    assert previous("claude-x-2", ("acme/claude-x-1",)) is None


def test_a_prefixed_id_looks_only_under_its_own_prefix():
    assert previous("acme/claude-x-2", ("claude-x-1", "anthropic/claude-x-1")) is None
    assert previous("acme/claude-x-2", ("acme/claude-x-1",)) == "acme/claude-x-1"


def test_the_highest_version_below_and_never_the_same_or_a_newer_one():
    rows = ("claude-opus-5-4", "claude-opus-5-5", "claude-opus-5-7", "claude-opus-4-9")
    assert previous("claude-opus-5-6", rows) == "claude-opus-5-5"
    assert previous("claude-opus-5-5", rows) == "claude-opus-5-4"
    assert previous("claude-opus-4-9", rows) is None
    assert previous("claude-opus-5-10", ("claude-opus-5-9", "claude-opus-5-2")) == \
        "claude-opus-5-9"
    assert previous("claude-opus-6", ("claude-opus-5-9",)) == "claude-opus-5-9"


def test_of_two_rows_with_that_version_the_undated_one():
    assert previous("claude-opus-5-6", ("claude-opus-5-5-20260101", "claude-opus-5-5")) == \
        "claude-opus-5-5"


def test_the_words_must_match_in_the_same_place():
    assert previous("claude-opus-5-6", ("claude-sonnet-5-5",)) is None
    assert previous("gpt-6.2-sol", ("gpt-6-luna",)) is None
    assert previous("gpt-6.2-sol", ("gpt-sol-6.1",)) is None


def test_a_row_with_no_r_above_0_lends_nothing_and_an_older_one_is_not_tried():
    no_read = {"input": 10.0, "output": 50.0}
    found = table(("claude-opus-5-4",), extra={"claude-opus-5-5": no_read})
    assert estimates.previous("claude-opus-5-6", table=found) is None
    zero = table(("claude-opus-5-4",), extra={"claude-opus-5-5": {**PRICED, "cache_read": 0}})
    assert estimates.previous("claude-opus-5-6", table=zero) is None


def test_prefix_rows_are_never_borrowed_from_and_exact_config_rows_are():
    with_prefix = table(prefixes={"claude-opus-5-5": dict(PRICED)})
    assert estimates.previous("claude-opus-5-6", table=with_prefix) is None
    prefix_row = Override(id="claude-opus-5-5", match="prefix", prices=dict(PRICED), number=1)
    assert estimates.previous("claude-opus-5-6", table=table(overrides=[prefix_row])) is None
    exact_row = Override(id="claude-opus-5-5", prices=dict(PRICED), number=1)
    assert estimates.previous("claude-opus-5-6", table=table(overrides=[exact_row])) == \
        "claude-opus-5-5"


def test_a_dated_config_row_lends_only_in_its_period():
    row = Override(id="claude-opus-5-5", prices=dict(PRICED), start=NOW + 100, number=1)
    found = table(overrides=[row])
    assert estimates.previous("claude-opus-5-6", table=found, at=NOW) is None
    assert estimates.previous("claude-opus-5-6", table=found, at=NOW + 200) == \
        "claude-opus-5-5"


def test_over_the_shipped_table_each_row_borrows_only_a_lower_version_of_the_same_words():
    """With one row taken out, a search for it finds what `previous` finds for its id in
    the whole table: it looks only at strictly lower versions, so the row itself and its
    dated twins, of the same version, are never candidates. A sample checks that against
    tables with the row really gone."""
    shipped = models.Table(models.shipped())
    borrowed = {}
    for row_id in shipped.rows:
        found = estimates.previous(row_id, table=shipped)
        if found is None:
            continue
        borrowed[row_id] = found
        asked, lent = estimates.parse(row_id), estimates.parse(found)
        assert asked is not None and lent is not None
        assert (lent[1], lent[2]) == (asked[1], asked[2]), (row_id, found)
        if asked[0]:
            assert lent[0] == asked[0], (row_id, found)
        else:
            assert lent[0] in ("", *models.PROVIDER_PREFIXES), (row_id, found)
        assert lent[3] < asked[3], (row_id, found)
        r, _why = thresholds.read_multiplier(found, table=shipped)
        assert r is not None and r > 0, (row_id, found)
    assert borrowed
    for row_id in sorted(borrowed)[::max(1, len(borrowed) // 12)]:
        rows = dict(models.shipped()["models"])
        del rows[row_id]
        gone = models.Table({**models.shipped(), "models": rows})
        assert estimates.previous(row_id, table=gone) == borrowed[row_id]


# --- where it lives ---------------------------------------------------------------------

def test_which_files_import_estimates():
    source = Path(estimates.__file__).parent
    pattern = re.compile(r"^\s*(from \.estimates import|from \. import estimates\b|"
                         r"import moxi_usage\.estimates|from moxi_usage\.estimates import|"
                         r"from moxi_usage import estimates\b)", re.MULTILINE)
    found = sorted(path.name for path in source.glob("*.py")
                   if path.name != "estimates.py" and pattern.search(path.read_text("utf-8")))
    assert found == ["ceiling.py", "doctor.py", "mark.py", "safety.py", "stop.py"]
    # api.py names the module as a home of its names and imports it only when asked
    assert not pattern.search((source / "api.py").read_text("utf-8"))
    assert '"estimates"' in (source / "api.py").read_text("utf-8")


def test_the_standing_ratios_and_the_assumed_window():
    assert thresholds.ESTIMATED_READ_RATIO == 0.1
    assert thresholds.ESTIMATED_WRITE_RATIO == 1.25
    assert thresholds.ASSUMED_WINDOW_TOKENS == 200_000
    for name in ("ASSUMED_WINDOW_TOKENS", "ESTIMATED_READ_RATIO", "ESTIMATED_WRITE_RATIO"):
        assert name in thresholds.__all__


def test_the_check_numbers():
    standing = thresholds.mark_exact(50_000, 25_000, 1_500, 1.25, 0.1, "2x")
    borrowed = thresholds.mark_exact(50_000, 25_000, 1_500, 1.25, 0.05, "2x")
    assert round(standing, -3) == 169_000 and round(borrowed, -3) == 215_000


# --- the estimate -----------------------------------------------------------------------

def point_of(model, found, marks=("2x",), s=50_000, p=25_000, g=1_500):
    """An unavailable point of `model` with an estimate of S, P and g."""
    return thresholds.Point(
        model=model, reason="unpriced",
        marks={m: thresholds.Threshold(model, m, None, None, "unpriced") for m in marks},
        estimate=thresholds.Estimate(s, p, g, None, found))


def tokens(point):
    return {name: found.tokens for name, found in point.marks.items()}


def exact(mark_name, r, w=1.25, s=50_000, p=25_000, g=1_500):
    return math.ceil(thresholds.mark_exact(s, p, g, w, r, mark_name))


WRITES = {**PRICED, "cache_write_5m": 12.5, "window": 1_000_000}


def test_the_ratios_come_from_the_previous_version_else_the_standing_ones():
    found = table(extra={"claude-opus-5-5": WRITES})
    point = point_of("claude-opus-5-6", found)
    mark.bound_thresholds(point, hard_mark=None, reported_window=None)
    assert tokens(point) == {"2x": exact("2x", 0.05)}
    assert (point.estimate.row, point.estimate.words) == (
        "claude-opus-5-5", f"estimated from claude-opus-5-5; {UPDATE}")
    point = point_of("claude-nobody-9", found)
    mark.bound_thresholds(point, hard_mark=None, reported_window=None)
    assert tokens(point) == {"2x": exact("2x", 0.1)}
    assert point.estimate.words == f"estimated from standing ratios; {UPDATE}"


def test_the_previous_versions_write_ratio_takes_the_readers_one_hour_share():
    hour = {**WRITES, "cache_write_1h": 20.0}
    point = point_of("claude-opus-5-6", table(extra={"claude-opus-5-5": hour}))
    point.estimate.share_1h = 0.5
    mark.bound_thresholds(point, hard_mark=None, reported_window=None)
    assert tokens(point) == {"2x": exact("2x", 0.05, w=(1.25 + 2.0) / 2)}


def test_the_window_comes_reported_then_own_then_borrowed_then_assumed():
    marks = ("3x", "5x")
    rows = {"claude-opus-5-5": {**WRITES, "window": 500_000}}
    own = {"input": 10.0, "output": 50.0, "window": 400_000}
    on = {"3x": exact("3x", 0.05), "5x": exact("5x", 0.05)}
    assert 135_000 < on["3x"] < 360_000 < 450_000 < on["5x"]

    point = point_of("claude-opus-5-6", table(extra=rows), marks)
    mark.bound_thresholds(point, hard_mark="5x", reported_window=150_000)
    assert tokens(point) == {"3x": 135_000, "5x": 135_000}

    point = point_of("claude-opus-5-6", table(extra={**rows, "claude-opus-5-6": own}), marks)
    mark.bound_thresholds(point, hard_mark="5x", reported_window=None)
    assert tokens(point) == {"3x": on["3x"], "5x": 360_000}

    point = point_of("claude-opus-5-6", table(extra=rows), marks)
    mark.bound_thresholds(point, hard_mark="5x", reported_window=None)
    assert tokens(point) == {"3x": on["3x"], "5x": 450_000}


def test_the_assumed_window_caps_the_notice_and_the_crossing_and_never_the_stop():
    marks = ("3x", "5x")
    point = point_of("claude-nobody-9", table(), marks)
    mark.bound_thresholds(point, hard_mark="5x", reported_window=None)
    assert exact("3x", 0.1) > 180_000 and exact("5x", 0.1) > 180_000
    assert tokens(point) == {"3x": 180_000, "5x": exact("5x", 0.1)}
    point = point_of("claude-nobody-9", table(), marks)
    mark.bound_thresholds(point, hard_mark=None, reported_window=None)
    assert tokens(point) == {"3x": 180_000, "5x": 180_000}


def test_a_reader_that_does_not_grow_gets_no_estimate():
    point = point_of("claude-nobody-9", table(), ("2x", "3x"), g=0)
    mark.bound_thresholds(point, hard_mark="3x", reported_window=None)
    assert tokens(point) == {"2x": None, "3x": None} and point.estimate.words is None
    mark.bound_thresholds(point, hard_mark="3x", reported_window=100_000)
    assert tokens(point) == {"2x": None, "3x": 90_000} and point.estimate.words is None


def fold_of(model, read=25_000):
    return thresholds.fold(thresholds.Call(50_000, cache_read=read, model=model)
                           for _ in range(4))


def test_a_row_with_input_price_0_and_no_cache_read_price_has_no_mark_and_no_words():
    found = table(extra={"claude-free-1": {"input": 0.0, "output": 0.0}})
    point = thresholds.point(fold_of("claude-free-1"), table=found, marks=("2x",))
    assert point.estimate is None
    mark.bound_thresholds(point, hard_mark=None, reported_window=None)
    assert tokens(point) == {"2x": None} and mark.estimate_words(point) is None


def test_a_model_found_only_with_its_provider_gets_its_exact_mark_and_no_words():
    found = table(("acme/acme-coder-2",))
    point = thresholds.point(fold_of("acme-coder-2"), table=found, marks=("2x",))
    assert point.estimate is not None
    mark.bound_thresholds(point, hard_mark=None, reported_window=None, provider="acme")
    folded = fold_of("acme-coder-2")
    assert tokens(point) == {"2x": math.ceil(thresholds.mark_exact(
        folded.s, folded.p, folded.growth(), 1.0, 0.05, "2x"))}
    assert mark.estimate_words(point) is None


# --- the words --------------------------------------------------------------------------

def snapshot_on(date):
    return doc({"other-model-1": dict(PRICED)}, date=date)


def test_the_words_for_a_borrowed_and_a_standing_estimate():
    assert estimates.words("claude-opus-5-6", "claude-opus-5-5") == \
        f"estimated from claude-opus-5-5; {UPDATE}"
    assert estimates.words("claude-nobody-9", None) == f"estimated from standing ratios; {UPDATE}"
    assert estimates.words("claude-nobody-9", None, basis_only=True) == \
        "estimated from standing ratios"
    assert estimates.sentence("claude-opus-5-6", "estimated from claude-opus-5-5") == \
        "The mark for claude-opus-5-6 is estimated from claude-opus-5-5."


@pytest.mark.parametrize("date,fresh", [(TODAY, True), ("2026-10-29", True),
                                        ("2026-10-28", False)])
def test_a_snapshot_of_today_or_yesterday_names_the_config_row(date, fresh):
    found = table(snapshot=snapshot_on(date))
    said = estimates.words("claude-nobody-9", None, table=found, now=NOW)
    config = str(Layout("usage").config_file())
    if fresh:
        assert said == (f"estimated from standing ratios; the price table of {date} lacks "
                        f"it too: add a [[model]] row to {config} with id, input, output, "
                        "cache_read and window")
    else:
        assert said == f"estimated from standing ratios; {UPDATE}"


def test_the_shipped_layers_date_alone_names_the_command():
    found = models.Table(doc({}, date=TODAY))
    assert estimates.words("claude-nobody-9", None, table=found, now=NOW).endswith(UPDATE)


def test_the_kept_record_says_the_same_and_only_its_basis_once_the_table_prices_it(
        monkeypatch):
    kept = {"model": "claude-opus-5-6", "from": "claude-opus-5-5"}
    monkeypatch.setattr(models, "table", lambda env=None: table(("claude-opus-5-5",)))
    assert estimates.sentence_of(kept) == (
        f"The mark for claude-opus-5-6 is estimated from claude-opus-5-5; {UPDATE}.")
    monkeypatch.setattr(models, "table", lambda env=None: table(("claude-opus-5-6",)))
    assert estimates.sentence_of(kept) == (
        "The mark for claude-opus-5-6 is estimated from claude-opus-5-5.")
    assert estimates.sentence_of({"model": 3}) is None


# --- what is kept -----------------------------------------------------------------------

def test_what_was_found_is_kept_per_table_and_dropped_when_the_table_changes(monkeypatch):
    searched = []
    real = estimates.previous
    monkeypatch.setattr(estimates, "previous",
                        lambda *a, **k: searched.append(a) or real(*a, **k))
    first = table(("claude-opus-5-5",))
    for _ in range(3):
        assert estimates.choice("claude-opus-5-6", table=first) == (
            estimates.BORROWED, "claude-opus-5-5")
    assert len(searched) == 1
    estimates.choice("claude-opus-5-6", table=first, provider="acme")
    assert len(searched) == 2
    second = table(("claude-opus-5-4",))
    assert estimates.choice("claude-opus-5-6", table=second) == (
        estimates.BORROWED, "claude-opus-5-4")
    assert len(searched) == 3


def test_a_dated_config_row_for_the_model_takes_over_when_its_period_starts():
    row = Override(id="claude-opus-5-6", prices=dict(PRICED), start=NOW + 100, number=1)
    found = table(("claude-opus-5-5",), overrides=[row])
    assert estimates.choice("claude-opus-5-6", table=found, at=NOW) == (
        estimates.BORROWED, "claude-opus-5-5")
    assert estimates.choice("claude-opus-5-6", table=found, at=NOW + 200) == (
        estimates.OWN, None)


def test_a_priced_model_causes_no_search(monkeypatch):
    monkeypatch.setattr(estimates, "previous", lambda *a, **k: pytest.fail("searched"))
    found = table(("claude-opus-5-5",))
    point = thresholds.point(fold_of("claude-opus-5-5"), table=found, marks=("2x",))
    assert point.estimate is None
    mark.bound_thresholds(point, hard_mark=None, reported_window=500_000)
    assert point.marks["2x"].tokens is not None


def test_a_priced_model_does_not_import_estimates():
    code = ("import sys; sys.path.insert(0, sys.argv[1]); from conftest import doc; "
            "from moxi_usage import mark, models, thresholds; "
            "t = models.Table(doc({'m-1': {'input': 10.0, 'output': 50.0, "
            "'cache_read': 0.5}})); "
            "f = thresholds.fold(thresholds.Call(50000, cache_read=25000, model='m-1') "
            "for _ in range(4)); "
            "p = thresholds.point(f, table=t, marks=('2x',)); "
            "mark.bound_thresholds(p, hard_mark=None, reported_window=500000); "
            "assert p.marks['2x'].tokens; print('moxi_usage.estimates' in sys.modules)")
    out = subprocess.run([sys.executable, "-c", code, str(Path(__file__).parent)],
                         capture_output=True, text=True, check=True).stdout.split()
    assert out == ["False"]


def test_a_percent_on_a_priced_model_with_a_window_does_not_import_estimates():
    code = ("import sys; sys.path.insert(0, sys.argv[1]); from conftest import doc; "
            "from moxi_usage import mark, models, thresholds; "
            "t = models.Table(doc({'m-1': {'input': 10.0, 'output': 50.0, "
            "'cache_read': 0.5, 'window': 1000000}})); "
            "f = thresholds.fold(thresholds.Call(50000, cache_read=25000, model='m-1') "
            "for _ in range(4)); "
            "p = thresholds.point(f, table=t, marks=('30%',)); "
            "mark.bound_thresholds(p, hard_mark=None, reported_window=500000); "
            "assert p.marks['30%'].tokens == 150000; "
            "print('moxi_usage.estimates' in sys.modules)")
    out = subprocess.run([sys.executable, "-c", code, str(Path(__file__).parent)],
                         capture_output=True, text=True, check=True).stdout.split()
    assert out == ["False"]


def test_a_percent_on_an_unpriced_model_looks_in_the_points_own_table():
    found = table(extra={"claude-own-4-1": {"input": 10.0, "output": 50.0,
                                            "window": 400_000}})
    point = point_of("claude-own-4-1", found, marks=("30%",))
    point.calls = 4
    assert mark.bound_thresholds(point, hard_mark=None, reported_window=None) is None
    assert (tokens(point), point.marks["30%"].words) == ({"30%": 120_000}, None)
    assert point.estimate.words is None                  # nothing else was estimated
    point = point_of("claude-opus-5-6", table(extra={"claude-opus-5-5": WRITES}),
                     marks=("30%", "2x"))
    point.calls = 4
    mark.bound_thresholds(point, hard_mark=None, reported_window=None)
    assert tokens(point) == {"30%": 300_000, "2x": exact("2x", 0.05)}
    assert point.marks["30%"].words == f"estimated from claude-opus-5-5; {UPDATE}"
    assert point.estimate.words == f"estimated from claude-opus-5-5; {UPDATE}"
    assert mark.estimate_words(point, "30%") == point.marks["30%"].words
    point = point_of("claude-nobody-9", table(), marks=("30%",))
    point.calls = 4
    mark.bound_thresholds(point, hard_mark=None, reported_window=None)
    assert tokens(point) == {"30%": 60_000}
    assert mark.estimate_words(point, "30%") == (
        f"estimated from an assumed 200,000-token window; {UPDATE}")
    assert mark.estimate_words(point) is None and mark.estimate_words(point, "2x") is None


# --- the whole of it at the listener ----------------------------------------------------

S, P, G = 40_000, 20_000, thresholds.STARTING_GROWTH_TOKENS
SESSION = "0190b000-0000-7000-8000-0000000004e1"


@pytest.fixture()
def opus_table(monkeypatch):
    """A shipped table whose newest Opus is claude-opus-5-5 (r 0.05, a 1M window)."""
    monkeypatch.setattr(models, "_shipped", doc({
        "claude-opus-5-5": {**PRICED, "window": 1_000_000},
        "claude-opus-5": {**PRICED, "cache_read": 1.0}}))
    monkeypatch.setattr(models, "_cached", None)
    monkeypatch.setattr(thresholds, "STARTING_WEIGHT_CALLS", 10 ** 15)


def listened(model, tmp_path, warn_at="2x"):
    """A Claude session on `model`, settled at S and P, and a call to the listener; and
    the line the first call past the catch-up told the session."""
    transcript = sessions.testing.ClaudeTranscript(Path(sessions.root("claude")),
                                                   session_id=SESSION)

    def context(tokens, read=1_000):
        transcript.user("go")
        transcript.assistant("ok", usage=sessions.testing.usage(
            input_tokens=tokens - read, cache_read=read, cache_write=0), model=model)
        transcript.flush()

    def heard():
        return mark.on_tool(SimpleNamespace(
            event="after-tool", harness="claude", session_id=SESSION,
            env={"MOXI_HOME": str(tmp_path / "moxi"), "MOXI_USAGE_WARN_AT": warn_at},
            agent_id=None, tool="Bash",
            tool_use_id="toolu_1", is_error=False, point="after",
            record_path=str(transcript.path), cwd="/work/project"))

    for _ in range(4):
        context(S, read=P)
    assert heard() is None                       # a catch-up says nothing
    told = heard()
    assert heard() is None
    return context, heard, told


def test_the_listener_warns_a_newer_opus_at_its_previous_versions_mark(opus_table, tmp_path):
    at = math.ceil(thresholds.mark_exact(S, P, G, 1.0, 0.05, "2x"))
    context, heard, told = listened("claude-opus-5-6", tmp_path)
    assert told == (f"context marks for claude-opus-5-6 are estimated from claude-opus-5-5; "
                    f"{UPDATE}. They are capped at 90% of its 1,000,000-token window.")
    context(at - 1)
    assert heard() is None
    context(at)
    line = heard()
    assert line == (f"context {mark.thousands(at)}k: past the 2x mark for claude-opus-5-6 "
                    f"(estimated from claude-opus-5-5; {UPDATE})")


def test_the_listener_warns_an_unknown_family_by_180k_on_the_standing_ratios(opus_table, tmp_path):
    at = min(math.ceil(thresholds.mark_exact(S, P, G, 1.25, 0.1, "2x")), 180_000)
    context, heard, told = listened("claude-nobody-9", tmp_path)
    assert told == (f"context marks for claude-nobody-9 are estimated from standing ratios; "
                    f"{UPDATE}. They are capped at 90% of an assumed 200,000-token window, "
                    "the stop mark aside.")
    context(at - 1)
    assert heard() is None
    context(at)
    assert heard() == (f"context {mark.thousands(at)}k: past the 2x mark for "
                       f"claude-nobody-9 (estimated from standing ratios; {UPDATE})")
    assert at <= 180_000


def test_today_is_counted_in_utc():
    date = datetime.datetime.fromtimestamp(NOW, datetime.timezone.utc).date().isoformat()
    assert date == TODAY


# --- the line a session is told ---------------------------------------------------------

def told_line(model, said, window, *, assumed=False):
    capped = (f"an assumed {window:,}-token window, the stop mark aside" if assumed
              else f"its {window:,}-token window")
    return f"context marks for {model} are {said}. They are capped at 90% of {capped}."


def test_the_line_names_the_window_reported_own_borrowed_or_assumed():
    rows = {"claude-opus-5-5": {**WRITES, "window": 500_000}}
    own = {"input": 10.0, "output": 50.0, "window": 400_000}
    borrowed = f"estimated from claude-opus-5-5; {UPDATE}"
    for extra, reported, window in ((rows, 150_000, 150_000),
                                    ({**rows, "claude-opus-5-6": own}, None, 400_000),
                                    (rows, None, 500_000)):
        point = point_of("claude-opus-5-6", table(extra=extra))
        mark.bound_thresholds(point, hard_mark=None, reported_window=reported)
        assert (point.estimate.window, point.estimate.assumed) == (window, False)
        assert estimates.line_of(point) == told_line("claude-opus-5-6", borrowed, window)
    point = point_of("claude-nobody-9", table())
    mark.bound_thresholds(point, hard_mark=None, reported_window=None)
    assert (point.estimate.window, point.estimate.assumed) == (200_000, True)
    assert estimates.line_of(point) == told_line(
        "claude-nobody-9", f"estimated from standing ratios; {UPDATE}", 200_000,
        assumed=True)
    assert "window" not in point.as_dict() and "estimate" not in point.as_dict()


def test_a_point_with_no_estimate_or_an_exact_mark_has_no_line():
    point = point_of("claude-nobody-9", table(), g=0)
    mark.bound_thresholds(point, hard_mark=None, reported_window=None)
    assert estimates.line_of(point) is None and point.estimate.window is None
    point = thresholds.point(fold_of("acme-coder-2"), table=table(("acme/acme-coder-2",)),
                             marks=("2x",))
    mark.bound_thresholds(point, hard_mark=None, reported_window=None, provider="acme")
    assert estimates.line_of(point) is None


@pytest.mark.parametrize("date,fresh", [(TODAY, True), ("2026-10-27", False)])
def test_the_line_with_a_snapshot_of_today_or_of_three_days_ago(date, fresh, monkeypatch):
    monkeypatch.setattr(estimates.time, "time", lambda: NOW)
    point = point_of("claude-nobody-9", table(snapshot=snapshot_on(date)))
    mark.bound_thresholds(point, hard_mark=None, reported_window=None)
    config = str(Layout("usage").config_file())
    said = (f"estimated from standing ratios; the price table of {date} lacks it too: add "
            f"a [[model]] row to {config} with id, input, output, cache_read and window"
            if fresh else f"estimated from standing ratios; {UPDATE}")
    assert estimates.line_of(point) == told_line("claude-nobody-9", said, 200_000,
                                                 assumed=True)


def test_the_remedy_for_several_models_asks_a_row_for_each():
    found = table(snapshot=snapshot_on(TODAY))
    config = str(Layout("usage").config_file())
    assert estimates.remedy(found, now=NOW, count=2) == (
        f"the price table of {TODAY} lacks them too: add a [[model]] row for each to "
        f"{config} with id, input, output, cache_read and window")
    assert estimates.names_config(estimates.remedy(found, now=NOW))
    assert estimates.remedy(table(), now=NOW, count=3) == UPDATE
    assert not estimates.names_config(UPDATE)


@pytest.mark.parametrize("launcher", [True, False], ids=["launcher", "no-launcher"])
def test_with_the_fetch_on_the_words_add_that_moxi_fetches_once_a_day(launcher,
                                                                      monkeypatch):
    from moxi import modules

    available = modules.available
    monkeypatch.setattr(modules, "available",
                        lambda name: launcher if name == "launcher" else available(name))
    path = Layout("usage").config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("[prices]\nfetch_unknown = true\n", encoding="utf-8")
    daily = f"; {estimates.DAILY}" if launcher else ""
    assert estimates.fetches_daily() is launcher
    assert estimates.remedy(table(), now=NOW) == UPDATE + daily
    assert not estimates.names_config(UPDATE + daily)
    fresh = estimates.remedy(table(snapshot=snapshot_on(TODAY)), now=NOW)
    assert fresh.endswith(f"cache_read and window{daily}") and estimates.names_config(fresh)
    assert estimates.words("claude-opus-5-6", "claude-opus-5-5", table=table(),
                           now=NOW) == f"estimated from claude-opus-5-5; {UPDATE}{daily}"
    path.write_text("[prices]\nfetch_unknown = false\n", encoding="utf-8")
    assert estimates.remedy(table(), now=NOW) == UPDATE and not estimates.fetches_daily()


# --- what a session was told ------------------------------------------------------------

def test_session_estimates_reads_the_models_a_session_was_told(opus_table, tmp_path):
    _context, _heard, told = listened("claude-opus-5-6", tmp_path)
    assert told is not None
    found = estimates.session_estimates(SESSION)
    assert found == estimates.session_estimates(SESSION, harness="claude")
    [one] = found
    assert (one.model, one.row, one.provider) == ("claude-opus-5-6", "claude-opus-5-5", None)
    assert one.words == f"estimated from claude-opus-5-5; {UPDATE}"
    assert isinstance(one.at, float)
    assert one.as_dict() == {"model": "claude-opus-5-6", "row": "claude-opus-5-5",
                             "provider": None, "at": one.at, "words": one.words}
    assert estimates.session_estimates(SESSION, harness="codex") == []


def test_session_estimates_of_a_session_with_no_file_is_empty_and_creates_nothing():
    marks_dir = mark.state_dir()
    assert not marks_dir.exists()
    assert estimates.session_estimates("0190b000-0000-7000-8000-0000000004ff") == []
    assert estimates.session_estimates("0190b000-0000-7000-8000-0000000004ff",
                                       harness="claude") == []
    assert estimates.session_estimates("../not-an-id") == []
    assert not marks_dir.exists()


def test_session_estimates_keeps_the_order_told_and_skips_what_it_cannot_read(opus_table):
    path = mark.state_file("claude", SESSION)
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"schema": mark.SCHEMA, "harness": "claude",
                                "session_id": SESSION, "readers": [], mark.TOLD_KEY: [
        {"model": "claude-nobody-9", "from": None, "at": NOW},
        {"model": 3, "from": None, "at": NOW},
        "claude-x-1",
        {"model": "claude-opus-5-6", "from": "claude-opus-5-5", "provider": "acme",
         "at": NOW + 1},
        {"model": "claude-opus-5-5", "from": None, "at": NOW + 2},          # priced now
    ]}))
    before = path.read_bytes()
    found = estimates.session_estimates(SESSION)
    assert [(one.model, one.row, one.provider) for one in found] == [
        ("claude-nobody-9", None, None), ("claude-opus-5-6", "claude-opus-5-5", "acme")]
    assert path.read_bytes() == before
    path.write_text(json.dumps({"schema": mark.SCHEMA, mark.TOLD_KEY: {"model": "m"}}))
    assert estimates.session_estimates(SESSION) == []
    path.write_text("{not json")
    assert estimates.session_estimates(SESSION) == []
