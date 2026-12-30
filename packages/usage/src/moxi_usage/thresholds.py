"""Restart-point marks in tokens, worked out live from a reader's own calls: the equations and nothing guessed.

The model is Wilson's economic order quantity. Restarting a session costs a cache write of
its settled context; carrying on costs a cache read of the whole context on every call,
and the context grows each call. All costs are in units of the base input price, so no
dollar figure enters anywhere. For a reader's own `s` (the settled context), `p` (the
prefix a fresh start reads from cache), `g` (the growth per call), its model's write
multiplier `w` (the model's cache-write price over its input price, weighed by the
reader's 1-hour share of writes) and its read multiplier `r` (its cache-read price over
its input price), both from the model table:

    W       = w(S - P) + rP                 what one restart costs
    N*      = sqrt(2W / (rg))               the restart interval, in calls
    C(1x)   = S + gN*
    C(1.5x) = S + g(1.5 + sqrt(1.25))N*     ~= S + 2.618gN*
    C(2x)   = S + g(2 + sqrt(3))N*          ~= S + 3.732gN*

Each is one equation at one point. The mark `<k>x` is the restart interval at which the read
cost per call is k times the least it can be, and it sits at `k + sqrt(k^2 - 1)` times N*.
Besides the three named marks, a threshold may be asked for at any multiple `<k>x`, k a
decimal of at most two places and at least 1 (`2.5x`, `3x`), on the same equation
(`multiple`); the named marks are the multiples 1, 1.5 and 2.

A warning mark (`is_mark`) is one of the named marks or a **percent mark** `<n>%`, n a
whole number from 1 to 90 in ASCII digits with no leading zero (`window_percent`): n% of
the context window `moxi usage context` measures the session against. It rests on no
restart point, so `point` leaves it unavailable, with a reason that says it is a share of
the window, and `moxi_usage.mark.bound_thresholds` works it out from the window.

The exact coefficients are used, not the rounded ones. A mark's threshold is the smallest
whole token count at or above the exact C (`ceil`), so `tokens >= threshold.tokens` on an
integer count is the same comparison as `tokens >= C` on the real number.

**The live point.** A reader (a main session, or one of its agents) works its inputs out
from its own calls (`Fold`, `point`): S, P and the 1-hour share from its own cycle, g
blended from the shipped starting growth (`STARTING_GROWTH_TOKENS`) and its own
differences, r and w from its newest model's prices. So a fresh install, with no history
of any session, warns from its first session. The point keeps the newest call's model id
as the call names it (`model_id`), which a percent mark's window is looked up by.

**Unavailable is an answer, not a fallback.** A mark needs a model the table can price
with a cache-read price of its own, a call that states its cache read, and inputs that
give a restart point. Without them `point` answers `unavailable` with the reason, and
computes no mark: `moxi usage restart-point` says so. A model the table can't price (it
doesn't know it, or its row lacks an input or a cache-read price of its own; an input
price of 0 is a price) keeps the reader's S, P, g and 1-hour share in the point's
`estimate` (an `Estimate`) when its calls state a cache read. From those the places that
fire or show a mark work out an estimated one (`moxi_usage.estimates`, through
`moxi_usage.mark.bound_thresholds`), on the price ratios of the model's previous version
in the table, else on `ESTIMATED_READ_RATIO` and `ESTIMATED_WRITE_RATIO`, and say that it
is an estimate. `point` itself never estimates.

`threshold(model, mark, population)` and `restart_point()`, which answered from a
measure of past sessions, are unavailable: that measure is retired, and a session's own
restart point is `moxi_usage.marks.session_restart_point`.

For a caller on a hook path (the warn-at listener): this module imports only `math` and
`os`, and reads the model table at the first call that needs it. `stamp()` is a few
`stat` calls that change whenever the model table does.
"""

from __future__ import annotations

import math
import os
from collections.abc import Mapping
from typing import Any

#: The selectable marks and their multiples of N*. `off` is not a mark: it is the absence
#: of one.
MARK_MULTIPLES = {
    "1x": 1.0,
    "1.5x": 1.5 + math.sqrt(1.25),
    "2x": 2.0 + math.sqrt(3.0),
}
MARKS = tuple(MARK_MULTIPLES)
OFF = "off"
#: The least and the most n of a percent mark `<n>%`.
PERCENT_MIN = 1
PERCENT_MAX = 90
#: The most decimal places the k of a multiple `<k>x` may have.
MULTIPLE_PLACES = 2

#: Why interface 1's `threshold` and interface 2's `restart_point` give no answer.
RETIRED = "the measure of past sessions is retired; ask session_restart_point"


class Threshold:
    """One mark, or why there is none.

    `model` is the base model (a bracket suffix and a date suffix taken off), `mark` one
    of `MARKS` or a multiple `<k>x`, `population` None for a reader's live mark. `tokens`
    is the threshold, None exactly when the mark is unavailable, and then `reason` says
    why. `exact` is C as a real number. For a percent mark `<n>%` `mark` is that and
    `words` say, once `moxi_usage.mark.bound_thresholds` has worked it out from a borrowed
    or assumed window, that it is an estimate; None otherwise, and `as_dict` leaves it
    out."""

    __slots__ = ("model", "mark", "population", "tokens", "reason", "exact", "words")

    def __init__(self, model: str | None, mark: str, population: str | None,
                 tokens: int | None, reason: str | None = None,
                 exact: float | None = None):
        self.model = model
        self.mark = mark
        self.population = population
        self.tokens = tokens
        self.reason = reason
        self.exact = exact
        self.words: str | None = None

    @property
    def available(self) -> bool:
        return self.tokens is not None

    def as_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"model": self.model, "mark": self.mark}
        if self.population is not None:
            out["population"] = self.population
        if self.tokens is None:
            out["reason"] = self.reason
        else:
            out["tokens"] = self.tokens
            out["exact"] = self.exact
        return out

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Threshold):
            return NotImplemented
        return all(getattr(self, name) == getattr(other, name) for name in self.__slots__)

    def __repr__(self) -> str:
        what = self.tokens if self.tokens is not None else f"unavailable: {self.reason}"
        return f"Threshold({self.model!r}, {self.mark!r}, {self.population!r}, {what})"


class RestartPoint:
    """Interface 2's answer from the measure of past sessions, which is retired: `doc`
    None, `rows` empty and `problem` the reason (`RETIRED`). `path` is None."""

    __slots__ = ("path", "doc", "problem", "rows")

    def __init__(self, path: str | None = None, doc: dict | None = None,
                 problem: str | None = RETIRED, rows: tuple = ()):
        self.path = path
        self.doc = doc
        self.problem = problem
        self.rows = rows

    @property
    def measured_at(self) -> float | None:
        return None

    def as_dict(self) -> dict[str, Any]:
        return {"path": self.path, "measured": False, "problem": self.problem, "rows": []}


def restart_point(*, env: Mapping[str, str] | None = None, table: Any = None
                  ) -> RestartPoint:
    """Interface 2's restart point: unavailable, since the measure of past sessions is
    retired (`RETIRED`)."""
    return RestartPoint()


# --- the equations ----------------------------------------------------------------------

def write_multiplier(facts: Any, share_1h: float | None = None
                     ) -> tuple[float | None, str | None]:
    """w, one model's cache-write price over its input price, from its model-table
    answer `facts`, and None; or None and why there is none.

    Only the row's own write prices count: a price the lookup filled from the provider's
    default (`provenance.filled`) is not the row's. With both a 5-minute and a 1-hour
    price, `w` weighs them by `share_1h`, the 1-hour share of the model's cache writes
    (0 when no request stated it); with one of them, that price over the input price;
    with neither, 1.0, since the writes bill as input. A model with no input price, or
    one of 0, has no `w`."""
    from moxi_sessions.api import UNKNOWN

    model = facts.model
    if not facts.known:
        return None, f"the model table does not know {model}"
    base = facts.input
    if base is UNKNOWN:
        return None, f"the model table has no input price for {model}"
    if not base > 0:
        return None, f"the model table's input price for {model} is not above 0"
    filled = set(facts.provenance.filled)
    own = {name: float(getattr(facts, name)) for name in ("cache_write_5m", "cache_write_1h")
           if name not in filled and getattr(facts, name) is not UNKNOWN}
    five, hour = own.get("cache_write_5m"), own.get("cache_write_1h")
    if five is not None and hour is not None:
        share = share_1h or 0.0
        return (hour * share + five * (1.0 - share)) / float(base), None
    if five is not None or hour is not None:
        return (five if five is not None else hour) / float(base), None
    return 1.0, None


def restart_cost(s: float, p: float, w: float, r: float) -> float:
    """W = w(S - P) + rP: what one restart costs, in base-input-price tokens."""
    return w * (s - p) + r * p


def optimum_calls(restart: float, r: float, g: float) -> float:
    """N* = sqrt(2W / (rg)): the restart interval, in calls, that costs least."""
    return math.sqrt(2.0 * restart / (r * g))


def cost_multiple(mark: object) -> float | None:
    """k of a mark written `<k>x`, k a decimal of at most `MULTIPLE_PLACES` places and at
    least 1 (`1x`, `2x`, `2.5x`, `3.25x`); None for anything else. A named mark is read
    the same way: `1.5x` is 1.5."""
    if not isinstance(mark, str) or not mark.endswith("x"):
        return None
    whole, dot, places = mark[:-1].partition(".")
    if not (whole.isascii() and whole.isdigit()):
        return None
    if dot and not (places.isascii() and places.isdigit()
                    and 1 <= len(places) <= MULTIPLE_PLACES):
        return None
    k = float(mark[:-1])
    return k if math.isfinite(k) and k >= 1.0 else None


def window_percent(mark: object) -> int | None:
    """n of a percent mark `<n>%`: ASCII digits with no leading zero, from `PERCENT_MIN`
    to `PERCENT_MAX`, then `%`, and nothing else. None for anything else; never raises."""
    if not isinstance(mark, str) or not mark.endswith("%"):
        return None
    digits = mark[:-1]
    if not (digits.isascii() and digits.isdigit()) or digits[0] == "0":
        return None
    n = int(digits)
    return n if PERCENT_MIN <= n <= PERCENT_MAX else None


def is_mark(value: object) -> bool:
    """Whether `value` is a warning mark: one of `MARKS` or a percent mark
    (`window_percent`). False for anything else: `off`, None, a multiple such as `3x`, a
    number."""
    return isinstance(value, str) and (value in MARKS or window_percent(value) is not None)


def multiple(mark: object) -> float | None:
    """The multiple of N* at which `mark` sits: a named mark's (`MARK_MULTIPLES`), or for
    a mark `<k>x`, `k + sqrt(k^2 - 1)`; None for anything that is not a mark."""
    if isinstance(mark, str) and mark in MARK_MULTIPLES:
        return MARK_MULTIPLES[mark]
    k = cost_multiple(mark)
    if k is None:
        return None
    return k + math.sqrt(k * k - 1.0)


def mark_exact(s: float, p: float, g: float, w: float, r: float, mark: str) -> float:
    """C(mark) as a real number of context tokens, for a named mark or a multiple
    `<k>x`. Raises `ValueError` for anything that is not a mark."""
    at = multiple(mark)
    if at is None:
        raise ValueError(f"{mark!r} is not a mark")
    restart = restart_cost(s, p, w, r)
    return s + g * at * optimum_calls(restart, r, g)


# --- the live point ---------------------------------------------------------------------

#: g0, the starting growth in tokens a call: a reader's growth before it has calls of its
#: own. Measured over 21 days of interactive and headless main sessions on Claude Code
#: and Codex, and Claude Code agents, in November 2026: main sessions grew 1,425 tokens a
#: call on Claude Code and 1,575 on Codex, agents 2,484 on Claude Code. A threefold error
#: in it moves the median firing point by about 2%.
STARTING_GROWTH_TOKENS = 1500
#: How many of a reader's own calls the starting growth counts as, in the blend
#: `g = (weight x g0 + the reader's differences) / (weight + their number)`. Measured on
#: the same sample: a weight of 3, 10 or 30 calls fires a mark within 1% of the same
#: context, and the growth over a session's first 10 calls runs at about 2.4 times its
#: growth over the whole session.
STARTING_WEIGHT_CALLS = 10
#: P, the shared prefix, as a share of a cycle's first context when that call missed the
#: cache. Measured on the same sample: a first call that read the cache warm read a median
#: 55% of its context on Claude Code main sessions and 56% on agents, so a half errs
#: toward an earlier mark there; on Codex, whose warm first calls read about 25%, a cold
#: first call's mark comes 7 to 9% early.
PREFIX_SHARE = 0.5
#: A cycle's first call read the cache warm when its cache read is at least this share of
#: its context. On the same sample the first calls' read share splits in two, with none
#: between a tenth and a fifth.
WARM_READ_SHARE = 0.1
#: r for a model the table can't price whose previous version it doesn't price either:
#: the median of every shipped row with a cache-read price of its own and an input price
#: above 0 (1,660 rows of the table of 2026-10-30; 1,560 of them with a window, 1,390 with
#: one of 200,000 or more, and the median is 0.1 in each).
ESTIMATED_READ_RATIO = 0.1
#: w for such a model: the median of every shipped row with a cache-write price of its own
#: (its 5-minute one, else its 1-hour one) and an input price above 0 (530 rows of the
#: same table).
ESTIMATED_WRITE_RATIO = 1.25
#: The window assumed for such a model when neither the harness, its own row nor its
#: previous version's gives one: the window of most of the 1,560 rows above with one
#: (1,390 hold 200,000 or more). It caps the notice and the crossing, never the stop.
ASSUMED_WINDOW_TOKENS = 200_000
#: A call whose context is below this share of the call before starts a new cycle (a
#: compaction, or a clear that keeps the session id).
CYCLE_RATIO = 0.6
#: S is the context of a cycle's call of this number, where a fresh start settles.
SETTLE_CALL = 4

NO_CONTEXT = "this session has no call with a context yet"
NO_MODEL = "no model is known for the session"
NO_READS = "this session's calls report no cache reads"
NO_POINT = "this session's calls give no restart point"


class Call:
    """One request of a reader, as the live point reads it: `context` (the whole prompt,
    above 0), `cache_read`, `write_5m` and `write_1h` (each None when the harness did not
    state it) and `model` (None when unnamed)."""

    __slots__ = ("context", "cache_read", "write_5m", "write_1h", "model")

    def __init__(self, context: int, cache_read: int | None = None,
                 write_5m: int | None = None, write_1h: int | None = None,
                 model: str | None = None):
        self.context = context
        self.cache_read = cache_read
        self.write_5m = write_5m
        self.write_1h = write_1h
        self.model = model

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Call):
            return NotImplemented
        return all(getattr(self, name) == getattr(other, name) for name in self.__slots__)

    def __repr__(self) -> str:
        return "Call(" + ", ".join(f"{name}={getattr(self, name)!r}"
                                   for name in self.__slots__) + ")"


def _count(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


def call_of(request: Any) -> Call | None:
    """The `Call` of one of sessions' `Request` records, or None when its context is
    unknown or not above 0."""
    context = _count(getattr(request, "input_tokens", None))
    if not context:
        return None
    model = getattr(request, "model", None)
    if not isinstance(model, str) or not model:
        model = getattr(request, "response_model", None)
    return Call(context, _count(getattr(request, "cache_read_input_tokens", None)),
                _count(getattr(request, "cache_creation_5m_input_tokens", None)),
                _count(getattr(request, "cache_creation_1h_input_tokens", None)),
                model if isinstance(model, str) and model else None)


class Fold:
    """A reader's calls folded one by one: the running form of `point`.

    A cycle starts at the first call, and again at any call whose context is below
    `CYCLE_RATIO` of the call before. Per cycle, P is the first call's cache read when it
    read at least `WARM_READ_SHARE` of its context, else `PREFIX_SHARE` of that context,
    and never more than S; S is the context of the cycle's call `SETTLE_CALL`, and before
    it the newest call's. Across cycles, the differences between consecutive calls are
    summed, every pair counted but one that starts a cycle. The 1-hour share of cache
    writes is set by the first call that writes to the cache and states both lifetimes,
    and stays; until then it is 0. `model` is the newest named model, and `reads_stated`
    whether any call stated its cache read."""

    __slots__ = ("calls", "cycle", "cycle_calls", "prefix", "settled", "last_context",
                 "diff_sum", "diff_count", "share_1h", "model", "reads_stated")

    def __init__(self) -> None:
        self.calls = 0
        self.cycle = 0
        self.cycle_calls = 0
        self.prefix = 0.0
        self.settled = 0
        self.last_context = 0
        self.diff_sum = 0
        self.diff_count = 0
        self.share_1h: float | None = None
        self.model: str | None = None
        self.reads_stated = False

    def add(self, call: Call) -> bool:
        """Fold one call. True when it starts a new cycle."""
        context = call.context
        starts = self.calls == 0 or context < CYCLE_RATIO * self.last_context
        if starts:
            self.cycle += 1
            self.cycle_calls = 0
            read = call.cache_read
            warm = read is not None and read >= WARM_READ_SHARE * context
            self.prefix = float(read) if warm else PREFIX_SHARE * context
        else:
            self.diff_sum += context - self.last_context
            self.diff_count += 1
        self.calls += 1
        self.cycle_calls += 1
        if self.cycle_calls <= SETTLE_CALL:
            self.settled = context
        self.last_context = context
        if call.cache_read is not None:
            self.reads_stated = True
        if call.model:
            self.model = call.model
        if self.share_1h is None and call.write_5m is not None and call.write_1h is not None:
            written = call.write_5m + call.write_1h
            if written > 0:
                self.share_1h = call.write_1h / written
        return starts

    @property
    def is_settled(self) -> bool:
        """True from the cycle's call `SETTLE_CALL` on: S no longer moves."""
        return self.cycle_calls >= SETTLE_CALL

    @property
    def s(self) -> int:
        return self.settled

    @property
    def p(self) -> float:
        return min(self.prefix, float(self.settled))

    def growth(self, starting: float = STARTING_GROWTH_TOKENS) -> float:
        """g, the blend of the starting growth and the reader's own differences."""
        return ((STARTING_WEIGHT_CALLS * starting + self.diff_sum)
                / (STARTING_WEIGHT_CALLS + self.diff_count))

    def copy(self) -> Fold:
        twin = Fold()
        for name in self.__slots__:
            setattr(twin, name, getattr(self, name))
        return twin


def fold(calls: Any) -> Fold:
    """Every call of `calls`, in order, folded."""
    state = Fold()
    for call in calls:
        state.add(call)
    return state


class Estimate:
    """What an estimated mark needs from a reader whose model the table can't price: the
    fold's `s`, `p`, `g` and `share_1h` (its 1-hour share of cache writes, None when no
    call stated it), and `table`, the model table the point read. Once a mark is
    estimated from it (`moxi_usage.estimates`), `words` say so and `row` names the table
    row its ratios came from, None for the standing ratios; both are None until then.
    `window` is then the window, in tokens, the marks are capped to, and `assumed`
    whether that is the assumed one (`ASSUMED_WINDOW_TOKENS`); None and False until
    then."""

    __slots__ = ("s", "p", "g", "share_1h", "table", "row", "words", "window", "assumed")

    def __init__(self, s: float, p: float, g: float, share_1h: float | None, table: Any):
        self.s = s
        self.p = p
        self.g = g
        self.share_1h = share_1h
        self.table = table
        self.row: str | None = None
        self.words: str | None = None
        self.window: int | None = None
        self.assumed = False

    def __repr__(self) -> str:
        return "Estimate(" + ", ".join(f"{name}={getattr(self, name)!r}"
                                       for name in self.__slots__ if name != "table") + ")"


class Point:
    """A reader's restart point: its inputs and each mark's `Threshold`.

    `reason` is None when the inputs give marks; otherwise every mark is unavailable with
    it, and the inputs that could not be had are None. `context` is the newest call's,
    `calls` the calls folded, `cycle` the cycle's number from 1 and `cycle_calls` its
    calls so far; `s`, `p` and `g` in tokens, `g_calls` the differences g counts besides
    the starting growth, `w` and `r` the multipliers, `n_star` the restart interval in
    calls. `estimate` is an `Estimate` when the model is one the table can't price and the
    calls state a cache read, else None. `model_id` is the newest named model's id as its
    call names it, bracket suffix and date kept (`model` is its base id). `as_dict`
    leaves both out."""

    __slots__ = ("model", "context", "calls", "cycle", "cycle_calls", "s", "p", "g",
                 "g_calls", "w", "r", "n_star", "marks", "reason", "estimate", "model_id")

    def __init__(self, **values: Any):
        for name in self.__slots__:
            setattr(self, name, values.get(name))

    @property
    def available(self) -> bool:
        return self.reason is None

    def as_dict(self) -> dict[str, Any]:
        """`{model, context_tokens, calls, cycle, S, P, g, g_calls, starting_growth, w, r,
        n_star, marks}`, each mark `{tokens, exact}` or `{reason}`, and `reason` when the
        point is unavailable. An input that could not be had is null."""
        out: dict[str, Any] = {"model": self.model, "context_tokens": self.context,
                               "calls": self.calls, "cycle": self.cycle, "S": self.s,
                               "P": self.p, "g": self.g, "g_calls": self.g_calls,
                               "starting_growth": STARTING_GROWTH_TOKENS, "w": self.w,
                               "r": self.r, "n_star": self.n_star,
                               "marks": {mark: _mark_dict(found)
                                         for mark, found in self.marks.items()}}
        if self.reason is not None:
            out["reason"] = self.reason
        return out


def _mark_dict(found: Threshold) -> dict[str, Any]:
    if found.tokens is None:
        return {"reason": found.reason}
    return {"tokens": found.tokens, "exact": found.exact}


def _inputs(state: Fold, table: Any) -> tuple[dict[str, Any], str | None]:
    """The point's inputs from a fold, and None; or what could be had and why there is
    no point."""
    values: dict[str, Any] = {"calls": state.calls, "cycle": state.cycle,
                              "cycle_calls": state.cycle_calls,
                              "context": state.last_context or None}
    if state.calls == 0:
        return values, NO_CONTEXT
    base = base_model(state.model)
    values["model"] = base
    if base is None:
        return values, NO_MODEL
    try:
        r, why = read_multiplier(base, table=table)
        if r is None:
            if state.reads_stated and unpriced(table.lookup(base)):
                values["estimate"] = Estimate(state.s, state.p, state.growth(),
                                              state.share_1h, table)
            return values, why
        w, why = write_multiplier(table.lookup(base), state.share_1h)
    except Exception as exc:                 # a config or table that cannot be read
        from moxi.config import ConfigError

        if not isinstance(exc, ConfigError):
            raise
        return values, f"the model table cannot be read: {exc}"
    if w is None:
        return values, why
    s, p, g = state.s, state.p, state.growth()
    values.update(s=s, p=p, g=g, g_calls=state.diff_count, w=w, r=r)
    if not state.reads_stated:
        return values, NO_READS
    restart = restart_cost(s, p, w, r)
    if g <= 0 or r <= 0 or restart <= 0:
        return values, NO_POINT
    values["n_star"] = optimum_calls(restart, r, g)
    return values, None


def point(state: Fold, *, table: Any = None, marks: Any = MARKS,
          env: Mapping[str, str] | None = None) -> Point:
    """The restart point a fold gives: each of `marks` (named marks, multiples `<k>x` or
    percent marks `<n>%`) as a `Threshold`, or unavailable with the reason. A percent mark
    is always unavailable here, with a reason that says it is a share of the window
    (`NO_CONTEXT` with no call folded): `moxi_usage.mark.bound_thresholds` works it out.
    `table` is the model table; left out, the table in effect."""
    if table is None and state.calls:
        try:
            from .models import table as current

            table = current(env)
        except Exception as exc:             # a config that cannot be read
            from moxi.config import ConfigError

            if not isinstance(exc, ConfigError):
                raise
            reason = f"the model table cannot be read: {exc}"
            return Point(calls=state.calls, cycle=state.cycle,
                         cycle_calls=state.cycle_calls, context=state.last_context,
                         model=base_model(state.model), reason=reason,
                         marks={mark: Threshold(base_model(state.model), mark, None, None,
                                                _percent_reason(state, mark) or reason)
                                for mark in marks},
                         model_id=state.model)
    values, reason = _inputs(state, table)
    model = values.get("model")
    found: dict[str, Threshold] = {}
    for mark in marks:
        share = _percent_reason(state, mark)
        if share is not None:
            found[mark] = Threshold(model, mark, None, None, share)
        elif multiple(mark) is None:
            found[mark] = Threshold(model, mark, None, None, f"{mark!r} is not a mark")
        elif reason is not None:
            found[mark] = Threshold(model, mark, None, None, reason)
        else:
            exact = mark_exact(values["s"], values["p"], values["g"], values["w"],
                               values["r"], mark)
            found[mark] = Threshold(model, mark, None, math.ceil(exact), None, exact)
    return Point(**values, marks=found, reason=reason, model_id=state.model)


def _percent_reason(state: Fold, mark: Any) -> str | None:
    """Why `point` leaves a percent mark unavailable; None for any other mark."""
    if window_percent(mark) is None:
        return None
    if state.calls == 0:
        return NO_CONTEXT
    return f"{mark} is a share of the context window, not of the restart point"


def floor_of(found: Threshold, state: Fold) -> int | None:
    """The mark's threshold worked out at a quarter of the fold's g, halfway from S to
    the mark, in whole tokens rounded down; None when the mark is unavailable. A percent
    mark can sit below S, where halfway is above it: its floor is the lower of halfway and
    its threshold."""
    if found.exact is None:
        return None
    halfway = math.floor(state.s + (found.exact - state.s) / 2.0)
    if window_percent(found.mark) is not None and found.tokens is not None:
        return min(halfway, found.tokens)
    return halfway


# --- model ids --------------------------------------------------------------------------

def base_model(model: Any) -> str | None:
    """The id a reader's model is priced and named by: `claude-opus-5-5[1m]` and
    `claude-opus-5-5-20260101` are `claude-opus-5-5`. None for no model."""
    if not isinstance(model, str) or not model:
        return None
    base = model
    if base.endswith("]") and "[" in base:
        cut = base.rindex("[")
        if cut > 0:
            base = base[:cut]
    tail = base.rsplit("-", 1)
    if len(tail) == 2 and tail[0] and len(tail[1]) == 8 and tail[1].isdigit():
        base = tail[0]
    else:
        parts = base.rsplit("-", 3)
        if (len(parts) == 4 and parts[0] and len(parts[1]) == 4 and len(parts[2]) == 2
                and len(parts[3]) == 2 and (parts[1] + parts[2] + parts[3]).isdigit()):
            base = parts[0]
    return base


# --- the model table ----------------------------------------------------------------------

def _stat(path: Any) -> tuple | None:
    try:
        st = os.stat(path)
    except OSError:
        return None
    return (st.st_size, st.st_mtime_ns, st.st_ino)


def _paths(env: Mapping[str, str] | None) -> tuple:
    from moxi.paths import Layout

    from .models import SHIPPED, SNAPSHOT_FILE

    layout = Layout("usage")
    return (layout.data_dir(env) / SNAPSHOT_FILE, layout.config_file(env), SHIPPED)


def stamp(env: Mapping[str, str] | None = None) -> tuple:
    """What the thresholds' prices rest on, as `stat` facts: the model table's snapshot
    layer, usage's config (its `[[model]]` rows) and the shipped table. Two equal stamps
    mean every price is as it was; the cost is three `stat` calls."""
    return tuple((str(path), _stat(path)) for path in _paths(env))


def unpriced(facts: Any) -> bool:
    """Whether a model-table answer `facts` leaves its model one the table can't price:
    it is unknown, or its row has no input price or no cache-read price of its own. An
    input price of 0 is a price, whatever else the row lacks."""
    from moxi_sessions.api import UNKNOWN

    base = facts.input
    if not facts.known or base is UNKNOWN:
        return True
    if not base > 0:
        return False
    return facts.cache_read is UNKNOWN or "cache_read" in facts.provenance.filled


def read_multiplier(model: Any, *, table: Any = None,
                    env: Mapping[str, str] | None = None) -> tuple[float | None, str | None]:
    """r, the model's cache-read price over its input price, from the model table in
    effect (or `table`), and None; or None and why there is none. Only the row's own
    cache-read price counts: one the lookup filled from the provider's default
    (`provenance.filled`) is no price of the row's, so it gives no `r`."""
    from moxi_sessions.api import UNKNOWN

    if table is None:
        from .models import table as current

        table = current(env)
    facts = table.lookup(model)
    if not facts.known:
        return None, f"the model table does not know {model}"
    read, base = facts.cache_read, facts.input
    if "cache_read" in facts.provenance.filled:
        read = UNKNOWN
    if read is UNKNOWN or base is UNKNOWN:
        missing = " and ".join(name for name, value in (("input", base),
                                                        ("cache-read", read))
                               if value is UNKNOWN)
        return None, f"the model table has no {missing} price for {model}"
    if not base > 0:
        return None, f"the model table's input price for {model} is not above 0"
    return float(read) / float(base), None


# --- interface 1 ------------------------------------------------------------------------

def threshold(model: Any, mark: str, population: str = "main", *, table: Any = None,
              env: Mapping[str, str] | None = None) -> Threshold:
    """Interface 1's threshold for `model` at `mark` in `population`, which answered
    from the measure of past sessions: unavailable, since that measure is retired
    (`RETIRED`); a `mark` that is not one says so."""
    base = base_model(model)
    if multiple(mark) is None:
        return Threshold(base, mark, population, None, f"{mark!r} is not a mark")
    return Threshold(base, mark, population, None, RETIRED)


__all__ = ["ASSUMED_WINDOW_TOKENS", "ESTIMATED_READ_RATIO", "ESTIMATED_WRITE_RATIO",
           "Estimate", "STARTING_GROWTH_TOKENS", "STARTING_WEIGHT_CALLS", "PREFIX_SHARE",
           "WARM_READ_SHARE", "CYCLE_RATIO", "SETTLE_CALL", "NO_CONTEXT", "NO_MODEL",
           "NO_READS", "NO_POINT", "RETIRED", "Call", "call_of", "Fold", "fold", "Point",
           "point", "floor_of", "MARK_MULTIPLES", "MARKS", "OFF", "MULTIPLE_PLACES",
           "PERCENT_MAX", "PERCENT_MIN", "cost_multiple", "is_mark", "multiple",
           "window_percent", "Threshold", "RestartPoint", "restart_point",
           "write_multiplier", "restart_cost", "optimum_calls", "mark_exact", "base_model",
           "stamp", "read_multiplier", "threshold", "unpriced"]
