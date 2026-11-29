"""The live restart point: a reader's own calls folded into S, P, g, w and r, the blend
with the starting growth, the three marks, and every way a point is unavailable. The
model table is built in each test; no index and no transcript is read."""

import math

import pytest

from moxi_usage import models, thresholds
from moxi_usage.thresholds import Call

from conftest import doc

MODEL = "claude-opus-5-5"
#: Opus-like prices: r 0.05, w 1.25 at a 5-minute write and 2.0 at a 1-hour one.
PRICES = {"input": 10.0, "output": 50.0, "cache_read": 0.5, "cache_write_5m": 12.5,
          "cache_write_1h": 20.0}


def table(**extra):
    rows = {MODEL: dict(PRICES)}
    rows.update(extra)
    return models.Table(doc(rows))


def example_calls():
    """The made-up example: a warm call 1 reading 20,000, S 50,000 at call 4, 30 counted
    pairs that grew 54,000, every write for an hour (w 2.0)."""
    contexts = [40_000, 45_000, 48_000, 50_000] + [50_000 + 1_600 * i for i in range(1, 27)]
    contexts.append(contexts[-1] + 2_400)
    assert len(contexts) == 31 and contexts[-1] - contexts[0] == 54_000
    out = [Call(contexts[0], 20_000, 0, 1_000, MODEL)]
    out += [Call(c, c - 1_000, 0, 1_000, MODEL) for c in contexts[1:]]
    return out


# --- the numbers ------------------------------------------------------------------------

def test_the_made_up_example_to_the_token():
    found = thresholds.point(thresholds.fold(example_calls()), table=table())
    assert found.available and found.reason is None
    assert (found.s, found.p, found.w, found.r) == (50_000, 20_000.0, 2.0, 0.05)
    assert found.g == 1_725 and found.g_calls == 30
    assert found.n_star == pytest.approx(37.6, abs=0.05)
    assert {m: t.tokens for m, t in found.marks.items()} == {
        "1x": 114_877, "1.5x": 219_850, "2x": 292_124}
    n_star = math.sqrt(2 * (2.0 * 30_000 + 0.05 * 20_000) / (0.05 * 1_725))
    assert found.marks["2x"].exact == pytest.approx(50_000 + 1_725 * (2 + math.sqrt(3))
                                                    * n_star)


def test_the_blend_counts_the_starting_growth_as_ten_calls():
    state = thresholds.fold(example_calls())
    assert thresholds.STARTING_GROWTH_TOKENS == 1_500
    assert thresholds.STARTING_WEIGHT_CALLS == 10
    assert state.growth() == (10 * 1_500 + 54_000) / 40
    assert thresholds.fold([Call(30_000, 15_000, model=MODEL)]).growth() == 1_500


def test_s_is_the_fourth_call_and_before_it_the_newest():
    calls = [Call(c, 10_000, model=MODEL) for c in (30_000, 33_000, 35_000, 38_000, 60_000)]
    for n, want in ((1, 30_000), (2, 33_000), (3, 35_000), (4, 38_000), (5, 38_000)):
        state = thresholds.fold(calls[:n])
        assert state.s == want and state.is_settled == (n >= 4)


def test_p_is_a_warm_first_calls_read_and_else_half_its_context():
    warm = thresholds.fold([Call(40_000, 4_000, model=MODEL)])       # a tenth: warm
    assert warm.p == 4_000
    cold = thresholds.fold([Call(40_000, 3_999, model=MODEL)])       # under a tenth: cold
    assert cold.p == 20_000
    unknown = thresholds.fold([Call(40_000, None, model=MODEL)])
    assert unknown.p == 20_000
    assert thresholds.PREFIX_SHARE == 0.5 and thresholds.WARM_READ_SHARE == 0.1


def test_p_is_never_more_than_s():
    state = thresholds.fold([Call(100_000, 90_000, model=MODEL),
                             Call(70_000, 60_000, model=MODEL)])
    assert state.s == 70_000 and state.p == 70_000


def test_w_is_set_by_the_first_call_that_states_the_split_and_stays():
    calls = [Call(40_000, 20_000, None, None, MODEL),       # states nothing
             Call(42_000, 20_000, 0, 0, MODEL),             # writes nothing
             Call(44_000, 20_000, 2_000, 0, MODEL),         # five minutes: share 0
             Call(46_000, 20_000, 0, 2_000, MODEL)]         # an hour: too late
    state = thresholds.fold(calls)
    assert state.share_1h == 0.0
    assert thresholds.point(state, table=table()).w == 1.25
    unsplit = thresholds.fold(calls[:2])
    assert unsplit.share_1h is None
    assert thresholds.point(unsplit, table=table()).w == 1.25


def test_r_and_w_are_the_newest_calls_model():
    cheap = {**PRICES, "cache_read": 0.25}
    calls = [Call(40_000, 20_000, 0, 1_000, MODEL), Call(42_000, 20_000, model="claude-x-1")]
    found = thresholds.point(thresholds.fold(calls), table=table(**{"claude-x-1": cheap}))
    assert found.model == "claude-x-1" and found.r == 0.025 and found.w == 2.0
    unnamed = calls + [Call(43_000, 20_000, model=None)]
    assert thresholds.point(thresholds.fold(unnamed),
                            table=table(**{"claude-x-1": cheap})).model == "claude-x-1"


def test_a_cycle_starts_below_sixty_percent_and_retakes_s_and_p():
    calls = [Call(c, 20_000, model=MODEL) for c in (40_000, 45_000, 50_000, 55_000, 60_000)]
    calls.append(Call(35_000, 1_000, model=MODEL))          # 58% of 60,000: a new cycle
    calls.append(Call(37_000, 30_000, model=MODEL))
    state = thresholds.fold(calls)
    assert state.cycle == 2 and state.cycle_calls == 2
    assert state.s == 37_000 and state.p == 17_500          # cold: half of 35,000
    assert state.diff_count == 5 and state.diff_sum == 20_000 + 2_000
    assert not thresholds.fold(calls[:5]).add(Call(36_000, 1_000, model=MODEL))


def test_a_threshold_is_above_s_whenever_there_is_one():
    for n in range(1, 31):
        state = thresholds.fold(example_calls()[:n])
        found = thresholds.point(state, table=table())
        assert all(t.tokens > state.s for t in found.marks.values())


def test_a_multiple_is_worked_out_on_the_same_equation():
    state = thresholds.fold(example_calls())
    found = thresholds.point(state, table=table(), marks=("2x", "2.5x", "0.5x"))
    assert found.marks["2.5x"].tokens > found.marks["2x"].tokens
    assert found.marks["0.5x"].reason == "'0.5x' is not a mark"


def test_the_floor_is_halfway_from_s_to_the_mark():
    state = thresholds.fold(example_calls())
    found = thresholds.point(state, table=table()).marks["2x"]
    assert thresholds.floor_of(found, state) == math.floor(50_000 + (found.exact - 50_000)
                                                           / 2)
    quarter = (state.s + 2 * (2 + math.sqrt(3))
               * math.sqrt(2 * 61_000 * state.growth() / 4 / 0.05) / 2)
    assert thresholds.floor_of(found, state) == math.floor(quarter)


# --- the fold agrees with the whole -----------------------------------------------------

def fixtures():
    cycles = [Call(c, 20_000, model=MODEL) for c in (40_000, 45_000, 50_000, 55_000)]
    cycles += [Call(30_000, 2_000, 0, 500, MODEL), Call(31_000, 20_000, model=MODEL)]
    return {"example": example_calls(), "cycles": cycles,
            "codex": [Call(c, None, model="gpt-5.5") for c in (10_000, 12_000, 14_000)]
                     + [Call(16_000, 8_000, model="gpt-5.5")]}


@pytest.mark.parametrize("name", ["example", "cycles", "codex"])
def test_folding_call_by_call_gives_what_the_whole_gives(name):
    calls = fixtures()[name]
    priced = table(**{"gpt-5.5": {"input": 1.25, "output": 10.0, "cache_read": 0.125}})
    running = thresholds.Fold()
    for n, call in enumerate(calls, 1):
        running.add(call)
        whole = thresholds.fold(calls[:n])
        assert all(getattr(running, k) == getattr(whole, k) for k in thresholds.Fold.__slots__)
        a = thresholds.point(running, table=priced).as_dict()
        assert a == thresholds.point(whole, table=priced).as_dict()


def test_a_copy_folds_on_its_own():
    state = thresholds.fold(example_calls()[:5])
    twin = state.copy()
    twin.add(Call(10_000, 1_000, model=MODEL))
    assert state.cycle == 1 and twin.cycle == 2


# --- the noisy start --------------------------------------------------------------------

def noisy(n):
    contexts = [30_000, 50_000, 70_000, 90_000]
    while len(contexts) < n:
        contexts.append(contexts[-1] + 800)
    return [Call(c, 20_000, 0, 1_000, MODEL) for c in contexts[:n]]


@pytest.mark.parametrize("n,pairs,grew", [(5, 4, 60_800), (10, 9, 64_800), (40, 39, 88_800)])
def test_a_noisy_start_blends_into_the_readers_own_growth(n, pairs, grew):
    state = thresholds.fold(noisy(n))
    assert state.diff_count == pairs and state.diff_sum == grew
    assert state.growth() == pytest.approx((15_000 + grew) / (10 + pairs))


def test_no_mark_fires_before_s_settles_and_one_fires_where_the_blend_says():
    calls = noisy(400)
    fired = None
    for n in range(1, len(calls) + 1):
        state = thresholds.fold(calls[:n])
        one = thresholds.point(state, table=table()).marks["1x"].tokens
        if n < 4:
            assert one > state.last_context
        if fired is None and state.last_context >= one:
            fired = (n, one)
    assert fired is not None
    n, one = fired
    state = thresholds.fold(calls[:n])
    s, p, g = 90_000, 20_000, state.growth()
    assert one == math.ceil(s + g * math.sqrt(2 * (2.0 * (s - p) + 0.05 * p) / (0.05 * g)))
    early = 20_000                                   # the first calls' own growth
    assert one < math.ceil(s + early * math.sqrt(2 * (2.0 * (s - p) + 0.05 * p)
                                                  / (0.05 * early)))


# --- unavailable ------------------------------------------------------------------------

def test_no_calls_and_no_model_are_unavailable():
    found = thresholds.point(thresholds.Fold(), table=table())
    assert found.reason == thresholds.NO_CONTEXT
    assert all(t.reason == thresholds.NO_CONTEXT for t in found.marks.values())
    unnamed = thresholds.point(thresholds.fold([Call(40_000, 20_000)]), table=table())
    assert unnamed.reason == "no model is known for the session"


@pytest.mark.parametrize("row,reason", [
    (None, "the model table does not know claude-new-1"),
    ({"input": 0.0, "output": 0.0, "cache_read": 0.0},
     "the model table's input price for claude-new-1 is not above 0"),
    ({"input": 10.0, "output": 50.0}, "the model table has no cache-read price for "
                                      "claude-new-1"),
])
def test_a_model_the_table_cannot_price_is_unavailable_with_its_reason(row, reason):
    priced = table(**({"claude-new-1": row} if row is not None else {}))
    calls = [Call(40_000, 20_000, model="claude-new-1")] * 1
    found = thresholds.point(thresholds.fold(calls), table=priced)
    assert found.reason == reason and not any(t.available for t in found.marks.values())


def test_fable_with_no_history_gets_its_own_r_and_w():
    fable = {"input": 8.0, "output": 40.0, "cache_read": 0.2, "cache_write_5m": 10.0,
             "cache_write_1h": 16.0}
    calls = [Call(40_000, 20_000, 0, 1_000, "claude-fable-5-2")]
    found = thresholds.point(thresholds.fold(calls),
                             table=table(**{"claude-fable-5-2": fable}))
    assert found.available and found.r == 0.025 and found.w == 2.0


def test_calls_that_state_no_cache_read_are_unavailable_until_one_does():
    priced = table(**{"gpt-5.5": {"input": 1.25, "output": 10.0, "cache_read": 0.125}})
    calls = [Call(c, None, model="gpt-5.5") for c in (10_000, 12_000, 14_000, 16_000)]
    state = thresholds.fold(calls)
    found = thresholds.point(state, table=priced)
    assert found.reason == "this session's calls report no cache reads"
    assert state.calls == 4 and state.s == 16_000
    state.add(Call(18_000, 9_000, model="gpt-5.5"))
    again = thresholds.point(state, table=priced)
    assert again.available and again.w == 1.0 and again.p == 5_000


def test_calls_that_give_no_restart_point_are_unavailable():
    calls = [Call(100_000, 50_000, model=MODEL)]
    calls += [Call(100_000 - 2_000 * i, 50_000, model=MODEL) for i in range(1, 15)]
    found = thresholds.point(thresholds.fold(calls), table=table())
    assert found.g <= 0 and found.reason == "this session's calls give no restart point"


def test_the_json_carries_the_inputs_and_each_mark():
    out = thresholds.point(thresholds.fold(example_calls()), table=table()).as_dict()
    assert out["S"] == 50_000 and out["P"] == 20_000 and out["g_calls"] == 30
    assert out["starting_growth"] == 1_500 and "reason" not in out
    assert out["marks"]["1x"]["tokens"] == 114_877 and "exact" in out["marks"]["1x"]
    none = thresholds.point(thresholds.Fold(), table=table()).as_dict()
    assert none["marks"]["2x"] == {"reason": thresholds.NO_CONTEXT}


# --- reading a request ------------------------------------------------------------------

def test_a_request_reads_as_a_call():
    from moxi_sessions.api import UNKNOWN, Request

    request = Request(harness="claude", request_id="r", model=MODEL, input_tokens=40_000,
                      cache_read_input_tokens=20_000, cache_creation_5m_input_tokens=0,
                      cache_creation_1h_input_tokens=1_000)
    assert thresholds.call_of(request) == Call(40_000, 20_000, 0, 1_000, MODEL)
    bare = Request(harness="claude", request_id="r", response_model="gpt-5.5", input_tokens=10)
    assert thresholds.call_of(bare) == Call(10, None, None, None, "gpt-5.5")
    assert thresholds.call_of(Request(harness="claude", request_id="r", input_tokens=0)) is None
    assert thresholds.call_of(Request(harness="claude", request_id="r", input_tokens=UNKNOWN)) is None
