"""Restart-point marks in tokens, per model and population: the equations and nothing guessed.

The model is Wilson's economic order quantity. Restarting a session costs a cache write of
its settled context; carrying on costs a cache read of the whole context on every call,
and the context grows each call. All costs are in units of the base input price, so no
dollar figure enters anywhere. For one population's measured parameters `s` (the settled
context), `p` (the prefix a fresh session reads from cache), `g` (the growth per
call), the model's write multiplier `w` (its own cache-write price over its input price,
weighed by the row's measured 1-hour share of writes) and its read multiplier `r` (its
cache-read price over its input price), both from the model table:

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

The exact coefficients are used, not the rounded ones. A mark's threshold is the smallest
whole token count at or above the exact C (`ceil`), so `tokens >= threshold.tokens` on an
integer count is the same comparison as `tokens >= C` on the real number.

**Unavailable is an answer, not a fallback.** A mark needs a measured row for the model
and population (`moxi_usage.measure` writes them; a subagent population with no row of
its own carries the same model's `main` row, marked `fallback: main`), a read multiplier
from the model table, and parameters that give a restart point. Without all three the
answer is `unavailable` with the reason, and no mark is computed.

**A borrowed row.** A model named in `BORROWED_ROW` that has no measured row of its own
for a population uses the named model's row for that population. Only `s`, `p` and `g`
come from that row: `r` is the model's own, and `w` is worked out from the model's own
prices at the borrowed row's 1-hour share of writes. The model's own row wins as soon as
the measure writes one, and the answer names the lender in `borrowed_from`.

For a caller on a hook path (the warn-at listener): this module imports only `math` and
`os`, and reads the measure and the model table at the first call that needs them.
`threshold(model, mark, population)` answers from the measure and table in effect;
`stamp()` is a few `stat` calls that change whenever either does, so a caller that keeps
thresholds per (model, mark) compares stamps and asks again only on a change.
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
#: The most decimal places the k of a multiple `<k>x` may have.
MULTIPLE_PLACES = 2

#: The populations a measure has rows for: a main session, and a subagent (a workflow's
#: agents included).
MAIN = "main"
SUBAGENT = "subagent"
POPULATIONS = (MAIN, SUBAGENT)
#: The `fallback` a subagent row carries when it is the same model's main row.
FALLBACK_MAIN = MAIN

#: The measure's file, under usage's state directory.
PARAMS_FILE = "restart-point.json"
#: The schema of the measure's file this code reads and writes.
PARAMS_SCHEMA = 1

MEASURE_FIX = "run `moxi usage restart-point --measure`"

#: A model with no measured row of its own uses the named model's row until it has one
#: (the measure needs 20 files of a population in its window). Drop an entry once the
#: model is measured.
BORROWED_ROW = {
    "claude-fable-5-2": "claude-opus-5-5",
}


class ParamsError(Exception):
    """The measure's file is there and is not something the equations can read."""


class Threshold:
    """One mark for one model and population, or why there is none.

    `model` is the base model the row is keyed by (a bracket suffix and a date suffix
    taken off), `mark` one of `MARKS` or a multiple `<k>x`, `population` `main` or
    `subagent`. `tokens` is the threshold, None exactly when the mark is unavailable, and
    then `reason` says why.
    `exact` is C as a real number. `fallback` is `main` when a subagent's mark comes from
    a main row. `borrowed_from` names the model whose row the mark was worked out from,
    None unless the row was borrowed (`BORROWED_ROW`)."""

    __slots__ = ("model", "mark", "population", "tokens", "reason", "exact", "fallback",
                 "borrowed_from")

    def __init__(self, model: str | None, mark: str, population: str, tokens: int | None,
                 reason: str | None = None, exact: float | None = None,
                 fallback: str | None = None, borrowed_from: str | None = None):
        self.model = model
        self.mark = mark
        self.population = population
        self.tokens = tokens
        self.reason = reason
        self.exact = exact
        self.fallback = fallback
        self.borrowed_from = borrowed_from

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
        if self.fallback is not None:
            out["fallback"] = self.fallback
        if self.borrowed_from is not None:
            out["borrowed_from"] = self.borrowed_from
        return out

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Threshold):
            return NotImplemented
        return all(getattr(self, name) == getattr(other, name) for name in self.__slots__)

    def __repr__(self) -> str:
        what = self.tokens if self.tokens is not None else f"unavailable: {self.reason}"
        return f"Threshold({self.model!r}, {self.mark!r}, {self.population!r}, {what})"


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


def measured_write_multiplier(model: Any, row: Mapping[str, Any], *, table: Any
                              ) -> tuple[float | None, str | None]:
    """w for a measured row of `model`, from the model table `table`, and None; or None
    and why there is none. The measure stores each row's 1-hour share of cache writes
    (`write_share_1h`, null when no request stated it), and `w` is worked out from it
    with the table given, so a price change moves `w` as it moves `r`. A row from before
    the share was stored has only its `w`, and that is used as it is."""
    if "write_share_1h" not in row:
        w = _number(row.get("w"))
        return (w, None) if w is not None else (None, None)
    return write_multiplier(table.lookup(model), _number(row.get("write_share_1h")))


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


class Point:
    """A reader's restart point: its inputs and each mark's `Threshold`.

    `reason` is None when the inputs give marks; otherwise every mark is unavailable with
    it, and the inputs that could not be had are None. `context` is the newest call's,
    `calls` the calls folded, `cycle` the cycle's number from 1 and `cycle_calls` its
    calls so far; `s`, `p` and `g` in tokens, `g_calls` the differences g counts besides
    the starting growth, `w` and `r` the multipliers, `n_star` the restart interval in
    calls."""

    __slots__ = ("model", "context", "calls", "cycle", "cycle_calls", "s", "p", "g",
                 "g_calls", "w", "r", "n_star", "marks", "reason")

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
    """The restart point a fold gives: each of `marks` (named marks or multiples `<k>x`)
    as a `Threshold`, or unavailable with the reason. `table` is the model table; left
    out, the table in effect."""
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
                                                reason) for mark in marks})
    values, reason = _inputs(state, table)
    model = values.get("model")
    found: dict[str, Threshold] = {}
    for mark in marks:
        if multiple(mark) is None:
            found[mark] = Threshold(model, mark, None, None, f"{mark!r} is not a mark")
        elif reason is not None:
            found[mark] = Threshold(model, mark, None, None, reason)
        else:
            exact = mark_exact(values["s"], values["p"], values["g"], values["w"],
                               values["r"], mark)
            found[mark] = Threshold(model, mark, None, math.ceil(exact), None, exact)
    return Point(**values, marks=found, reason=reason)


def floor_of(found: Threshold, state: Fold) -> int | None:
    """The mark's threshold worked out at a quarter of the fold's g, halfway from S to
    the mark, in whole tokens rounded down; None when the mark is unavailable."""
    if found.exact is None:
        return None
    return math.floor(state.s + (found.exact - state.s) / 2.0)


# --- model ids --------------------------------------------------------------------------

def base_model(model: Any) -> str | None:
    """The id a measured row is keyed by: `claude-opus-5-5[1m]` and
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


def population_of(kind: Any) -> str:
    """The population a file's `kind` samples with: `main`, else `subagent` (a workflow's
    agents are marked as agents)."""
    return MAIN if kind == MAIN else SUBAGENT


# --- the measure's file -----------------------------------------------------------------

def params_path(env: Mapping[str, str] | None = None) -> Any:
    """`STATE/usage/restart-point.json`."""
    from moxi.paths import Layout

    return Layout("usage").state_dir(env) / PARAMS_FILE


def load_params(path: Any) -> dict | None:
    """The measure's document, or None when the file does not exist. A file that is
    there and does not read as one raises `ParamsError`."""
    import json

    try:
        with open(path, encoding="utf-8") as fh:
            raw = fh.read()
    except FileNotFoundError:
        return None
    except (OSError, UnicodeDecodeError) as exc:
        raise ParamsError(f"the restart-point measure {path} cannot be read: {exc}") from exc
    try:
        doc = json.loads(raw)
    except ValueError as exc:
        raise ParamsError(f"the restart-point measure {path} is not JSON: {exc}") from exc
    if not isinstance(doc, dict):
        raise ParamsError(f"the restart-point measure {path} is not a JSON object")
    schema = doc.get("schema")
    if schema != PARAMS_SCHEMA:
        raise ParamsError(f"the restart-point measure {path} has schema {schema!r}; this "
                          f"usage reads {PARAMS_SCHEMA}")
    return doc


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
    return (layout.state_dir(env) / PARAMS_FILE, layout.data_dir(env) / SNAPSHOT_FILE,
            layout.config_file(env), SHIPPED)


def stamp(env: Mapping[str, str] | None = None) -> tuple:
    """What the thresholds rest on, as `stat` facts: the measure's file, the model
    table's snapshot layer, usage's config (its `[[model]]` rows) and the shipped table.
    Two equal stamps mean every threshold is as it was; the cost is four `stat` calls."""
    return tuple((str(path), _stat(path)) for path in _paths(env))


_params_cached: tuple[tuple, Any] | None = None


def params(env: Mapping[str, str] | None = None) -> dict | None:
    """The measure in effect, read again only when its file changed. Raises
    `ParamsError` as `load_params` does."""
    global _params_cached
    path = params_path(env)
    key = (str(path), _stat(path))
    if _params_cached is None or _params_cached[0] != key:
        try:
            value: Any = load_params(path)
        except ParamsError as exc:
            value = exc
        _params_cached = (key, value)
    value = _params_cached[1]
    if isinstance(value, ParamsError):
        raise value
    return value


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


# --- the thresholds ---------------------------------------------------------------------

def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if not math.isfinite(value):
        return None
    return float(value)


_UNSET: Any = object()


def threshold(model: Any, mark: str, population: str = MAIN, *, doc: Any = _UNSET,
              table: Any = None, env: Mapping[str, str] | None = None) -> Threshold:
    """The token threshold for `model` at `mark` (a named mark or a multiple `<k>x`) in
    `population` (`main` or `subagent`), or `unavailable` with its reason.

    `doc` is the measure's document (None for no measure); left out, it is the measure
    in effect (`params`). `table` is the model table; left out, the table in effect.
    Both `r` and `w` come from that table (`w` with the row's measured 1-hour share).
    A model in `BORROWED_ROW` with no row of its own for `population` uses the lender's
    row for it, and the answer's `borrowed_from` names the lender. A config or model
    table that cannot be read gives `unavailable` with why."""
    if multiple(mark) is None:
        return Threshold(None, mark, population, None, f"{mark!r} is not a mark")
    if population not in POPULATIONS:
        return Threshold(None, mark, population, None,
                         f"{population!r} is not a population ({', '.join(POPULATIONS)})")
    base = base_model(model)
    if base is None:
        return Threshold(None, mark, population, None, "no model is known for the session")
    if doc is _UNSET:
        try:
            doc = params(env)
        except ParamsError as exc:
            return Threshold(base, mark, population, None, str(exc))
    if doc is None:
        return Threshold(base, mark, population, None,
                         f"the restart point has not been measured; {MEASURE_FIX}")
    row = measured_row(doc, base, population)
    lender = None
    if row is None and base in BORROWED_ROW:
        lender = BORROWED_ROW[base]
        row = measured_row(doc, lender, population)
        if row is None:
            return Threshold(base, mark, population, None,
                             f"the restart-point measure has no {population} row for "
                             f"{base}, nor for {lender}, whose row it borrows")
    if row is None:
        return Threshold(base, mark, population, None,
                         f"the restart-point measure has no {population} row for {base}")
    whose = f"{base} (row borrowed from {lender})" if lender else base
    fallback = row.get("fallback") if row.get("fallback") == FALLBACK_MAIN else None
    try:
        if table is None:
            from .models import table as current

            table = current(env)
        r, why = read_multiplier(base, table=table)
    except Exception as exc:                 # a config or table that cannot be read
        from moxi.config import ConfigError

        if not isinstance(exc, ConfigError):
            raise
        return Threshold(base, mark, population, None,
                         f"the model table cannot be read: {exc}", fallback=fallback)
    if r is None:
        return Threshold(base, mark, population, None, why, fallback=fallback)
    w, why = measured_write_multiplier(base, row, table=table)
    if why is not None:
        return Threshold(base, mark, population, None, why, fallback=fallback)
    s, p, g = _number(row.get("S")), _number(row.get("P")), _number(row.get("g"))
    if s is None or p is None or g is None or w is None:
        return Threshold(base, mark, population, None,
                         f"the measured {population} row for {whose} is incomplete",
                         fallback=fallback)
    if g <= 0 or r <= 0 or restart_cost(s, p, w, r) <= 0:
        return Threshold(base, mark, population, None,
                         f"the measured {population} row for {whose} gives no restart "
                         "point", fallback=fallback)
    exact = mark_exact(s, p, g, w, r, mark)
    return Threshold(base, mark, population, math.ceil(exact), None, exact, fallback,
                     lender)


def measured_row(doc: Mapping[str, Any], model: str, population: str
                 ) -> Mapping[str, Any] | None:
    """The measure's own row for `model` in `population` in `doc`, or None; never a
    borrowed one."""
    models = doc.get("models")
    rows = models.get(model) if isinstance(models, Mapping) else None
    row = rows.get(population) if isinstance(rows, Mapping) else None
    return row if isinstance(row, Mapping) else None


def all_marks(model: Any, population: str = MAIN, *, doc: Any = _UNSET, table: Any = None,
              env: Mapping[str, str] | None = None) -> dict[str, Threshold]:
    """Every mark's `Threshold` for `model` in `population`."""
    if doc is _UNSET:
        try:
            doc = params(env)
        except ParamsError:
            doc = _UNSET                     # each threshold names the error
    return {mark: threshold(model, mark, population, doc=doc, table=table, env=env)
            for mark in MARKS}


__all__ = ["STARTING_GROWTH_TOKENS", "STARTING_WEIGHT_CALLS", "PREFIX_SHARE",
           "WARM_READ_SHARE", "CYCLE_RATIO", "SETTLE_CALL", "NO_CONTEXT", "NO_MODEL",
           "NO_READS", "NO_POINT", "Call", "call_of", "Fold", "fold", "Point", "point",
           "floor_of", "MARK_MULTIPLES", "MARKS", "OFF", "MULTIPLE_PLACES", "cost_multiple", "multiple",
           "MAIN", "SUBAGENT", "POPULATIONS",
           "FALLBACK_MAIN", "PARAMS_FILE", "BORROWED_ROW", "measured_row",
           "PARAMS_SCHEMA", "ParamsError", "Threshold", "write_multiplier",
           "measured_write_multiplier", "restart_cost",
           "optimum_calls", "mark_exact", "base_model", "population_of", "params_path",
           "load_params", "stamp", "params", "read_multiplier", "threshold", "all_marks"]
