"""Usage points: each usage account's plan windows, what a job costs on them, burn, fill
and recent work profiles, all in points of one window.

A usage point is one percent of one usage account's window, so every window of every
account holds 100. A window's used points are the provider's used percent and its left
points are 100 less that, never below 0, both from a fresh reading only (state `fresh`,
no older than `limits.max_age_s`). They need no rate: they are `measured`, and their
three bounds are equal.

What a job costs on a window is its weighted size times that window's percent per size.
The weighted size of a group of requests is what the cost tracker prices it at
(`moxi_usage.cost`, over the model table in effect): fresh input, cache reads, 5-minute
and 1-hour cache writes and output at the exact model's own prices, tiers included. It
is worked out at each read and never stored, so a price update or a `[[model]]` row
reweighs old and new requests alike, and is never shown.

**The rate.** Per usage account, plan epoch and window, each climb of the provider's
percent (`spend.climb_pairs`) is set against the account's whole indexed flow over the
same half-open interval (`moxi_usage.reports.account_sums`). Only a complete interval
enters the fit: no request with a token count left out, and every group priced. The rate
is one nonnegative percent per size: typical is the pooled one, all complete movement
over all complete size; conservative is the highest (the largest cost and burn, the
earliest fill) and optimistic the lowest, each widened by the reading's quantum. A first
rate needs `MIN_INTERVALS` complete intervals and `MIN_QUANTA` percentage points of
movement; percentages never cross a plan epoch. A climb with no local flow shows that
something elsewhere spent the plan: it counts only through the pooled rate. When the
newest three complete intervals don't overlap the active ones, the rate is `changed`
and every cost, burn and fill of that window is unknown.

**Unknown is never 0.** A size with tokens of a model the table can't price is unknown,
and that model is named. A group whose request left a token class out is partial: its
reported classes are weighed and the result is an `estimate` naming the absent classes.
Where a provider rule stands in for an unknown cache-write count, the tracker's pricing
and the rule's name are kept and the rows are not partial. An account whose harness has
no usage reader has no used or left points; Antigravity's windows each count a group of
its models it does not name, so they have used and left points and no rate.

**Labels.** Every derived number carries `configured` (a price row of usage's config
priced one of its requests), `estimate` (fitted, partial or projected), `local-only`
(what this machine's index sees of an account or a label), or `measured` alone when
none of those applies.

**Work profiles.** `work_profiles` holds the one rule for what a profile is: the ended
runs of one work label as one harness ran them, on any of its accounts, in the last
`PROFILE_DAYS` days. A run whose `outcome` says it started no turn (`NO_TURN_OUTCOMES`)
is no job unless a model's tokens were recorded for it. A run with no end recorded is
counted beside the profile and not in it. The profile's typical, low and high sizes stand
only when every job has a size.

**Groups.** `group_usage_points` sums the runs of one opening of a group
(`moxi_usage.groups`) by part and as a whole. A run is counted when it has ended and
every token class of its recorded requests is known and priced. An ended run with no
recorded tokens, with a class left out or on a model with no price, and a run with no
end recorded, is not counted: a class left out still adds what it reported, the others
add nothing, and each makes its part's and the whole's figure a lower bound. A run
that started no turn, by the profiles' rule, spent nothing and is neither. The opening
is complete only when it closed as finished, at least one run is counted, none is not
counted or expired from usage history, and its closer named no run usage has no record
of. Expiry makes the remaining figures lower bounds.

The planner reads the account-aware token index and the readings store as they stand.
It changes neither job observations nor provider readings.
"""

from __future__ import annotations

import math
import sqlite3
import statistics
import time
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any

from moxi import times

from . import accounts, claude_limits, cost, groups, harnesses, readings, spend
from . import windows as window_names

PROVENANCE_LABELS = frozenset({"configured", "estimate", "local-only", "measured"})
MIN_INTERVALS = 5
MIN_QUANTA = 3.0
#: How far back a work profile looks, in days.
PROFILE_DAYS = 30
#: How many days of readings a window's current rate is fitted from.
RATE_DAYS = 2
#: The run outcomes that say a run started no turn.
NO_TURN_OUTCOMES = ("launch-failed", "synthetic-error")
NO_READER = "no usage reader"
NO_SUCH_WINDOW = "no such window"
NO_WINDOW_YET = "no reading and no plan window"
NO_INDEX = "there is no token index"
NO_TOKENS = "no tokens were recorded"
#: A run's states beside `NO_TOKENS`: it has no end, it started no turn, its tokens are
#: of a model with no price, a request of it left a token class out, or it has a size.
NO_END, NO_TURN = "no end recorded", "started no turn"
UNPRICED, PARTIAL, COMPLETE = "unpriced", "partial", "complete"
#: Why a group has no figure when none of its runs has a size.
NO_COUNTED_RUN = "no run was counted"
#: The harnesses whose windows each count a group of the account's models that the
#: source doesn't name, and why such a window has no rate.
UNNAMED_GROUPS: Mapping[str, str] = {
    harnesses.ANTIGRAVITY: "Antigravity names no models for the group",
}
#: The fix for a model with no price.
PRICE_FIX = ("add its published price to the model table (`moxi usage prices update`, "
             "or a `[[model]]` row in usage's config)")

#: The clock every read without a `now` takes.
_clock = time.time


def _as_labels(values: Iterable[str]) -> tuple[str, ...]:
    labels = tuple(sorted(set(values)))
    if not labels or any(label not in PROVENANCE_LABELS for label in labels):
        raise ValueError("provenance_labels must use measured, configured, estimate or local-only")
    if "measured" in labels and len(labels) != 1:
        raise ValueError("measured is exclusive")
    return labels


@dataclass(frozen=True, kw_only=True, slots=True)
class ProvenancedNumber:
    """One derived number and the evidence boundary that qualifies it. `absent_classes`
    names the token classes (`cost.TOKEN_CLASSES`) it was worked out without;
    `uncertainty` names what else qualifies it, such as a provider rule that stood in
    for a count."""

    value: float | None
    provenance_labels: tuple[str, ...]
    uncertainty: tuple[str, ...] = ()
    absent_classes: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "provenance_labels", _as_labels(self.provenance_labels))
        object.__setattr__(self, "uncertainty", tuple(sorted(set(self.uncertainty))))
        absent = tuple(sorted(set(self.absent_classes)))
        if any(name not in cost.TOKEN_CLASSES for name in absent):
            raise ValueError("absent_classes contains an unknown token class")
        object.__setattr__(self, "absent_classes", absent)
        if self.value is not None and not math.isfinite(float(self.value)):
            raise ValueError("value must be finite or None")

    def as_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "provenance_labels": list(self.provenance_labels),
            "uncertainty": list(self.uncertainty),
            "absent_classes": list(self.absent_classes),
        }
        if self.value is None:
            out["unknown"] = ["value"]
        else:
            out["value"] = self.value
        return out


@dataclass(frozen=True, kw_only=True, slots=True)
class PointBounds:
    """One figure in a window's points: typical, conservative and optimistic."""

    typical: ProvenancedNumber
    conservative: ProvenancedNumber
    optimistic: ProvenancedNumber

    def as_dict(self) -> dict[str, Any]:
        return {"typical": self.typical.as_dict(),
                "conservative": self.conservative.as_dict(),
                "optimistic": self.optimistic.as_dict()}


@dataclass(frozen=True, kw_only=True, slots=True)
class WindowCost:
    """One job's cost on one window of one account. `limit_id`, `window` and
    `window_minutes` are None for an account with no window to count it on; `reason`
    says why the cost is unknown, or is None."""

    usage_account: str
    account_name: str
    limit_id: str | None
    window: str | None
    window_minutes: int | None
    points: PointBounds
    reason: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {"usage_account": self.usage_account, "account_name": self.account_name,
                "limit_id": self.limit_id,
                "window": self.window, "window_minutes": self.window_minutes,
                "points": self.points.as_dict(), "reason": self.reason}


@dataclass(frozen=True, kw_only=True, slots=True)
class JobUsagePoints:
    """One job's cost on every window asked for. `unpriced_models` names the models of
    its requests the table can't price; any makes every cost unknown."""

    costs: tuple[WindowCost, ...]
    rows: int
    unpriced_models: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {"costs": [item.as_dict() for item in self.costs], "rows": self.rows,
                "unpriced_models": list(self.unpriced_models)}


@dataclass(frozen=True, kw_only=True, slots=True)
class ProfileCost:
    """A work profile's typical, low and high job on one window of one account."""

    usage_account: str
    account_name: str
    limit_id: str | None
    window: str | None
    window_minutes: int | None
    typical: PointBounds
    low: PointBounds
    high: PointBounds
    reason: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {"usage_account": self.usage_account, "account_name": self.account_name,
                "limit_id": self.limit_id,
                "window": self.window, "window_minutes": self.window_minutes,
                "typical": self.typical.as_dict(), "low": self.low.as_dict(),
                "high": self.high.as_dict(), "reason": self.reason}


@dataclass(frozen=True, kw_only=True, slots=True)
class UsagePointProfile:
    """One work label as one harness ran it: the costs of its typical, low and high jobs
    on every window of every account, and what keeps them unknown.

    `jobs` counts the jobs in the profile; `unpriced_jobs` those with tokens of a model
    the table can't price (`unpriced_models`); `no_token_jobs` those with no recorded
    tokens, the last of which leaves the profile at `no_tokens_clear_at`; `no_end_runs`
    the runs with no end recorded; `left_out_runs` the runs that started no turn. `reason`
    says why the costs are unknown, or is None."""

    work: str
    harness: str
    jobs: int
    costs: tuple[ProfileCost, ...]
    unpriced_jobs: int = 0
    unpriced_models: tuple[str, ...] = ()
    no_token_jobs: int = 0
    no_tokens_clear_at: float | None = None
    no_end_runs: int = 0
    left_out_runs: int = 0
    reason: str | None = None

    def as_dict(self) -> dict[str, Any]:
        out = {"work": self.work, "harness": self.harness, "jobs": self.jobs,
               "costs": [item.as_dict() for item in self.costs],
               "unpriced_jobs": self.unpriced_jobs,
               "unpriced_models": list(self.unpriced_models),
               "no_token_jobs": self.no_token_jobs,
               "no_tokens_clear_at": self.no_tokens_clear_at,
               "no_end_runs": self.no_end_runs, "left_out_runs": self.left_out_runs,
               "reason": self.reason}
        if self.no_tokens_clear_at is None:
            del out["no_tokens_clear_at"]
            out["unknown"] = ["no_tokens_clear_at"]
        return out


@dataclass(frozen=True, kw_only=True, slots=True)
class UsagePointJobs:
    """Recent work profiles, one per work label and harness, with every run they read
    as an audit log (`observations`): its token rows by class and exact model."""

    since: float
    profiles: tuple[UsagePointProfile, ...]
    observations: tuple[Mapping[str, Any], ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {"since": self.since, "profiles": [item.as_dict() for item in self.profiles],
                "observations": list(self.observations)}


@dataclass(frozen=True, kw_only=True, slots=True)
class Calibration:
    """The evidence behind one account window's rate: its state (`ready`, `collecting`,
    `changed`, `incomplete-plan`, `plan-mismatch`, `models-unnamed` or `no-window`), the
    complete and left-out interval counts, the movement seen in percentage points
    (`quanta`), the span the complete intervals cover, the reasons, and the models of the
    left-out intervals the table can't price."""

    state: str
    intervals: int = 0
    partial_intervals: int = 0
    quanta: float = 0.0
    span_s: float | None = None
    reasons: tuple[str, ...] = ()
    unpriced_models: tuple[str, ...] = ()

    @property
    def reason(self) -> str:
        """Why the window has no rate: its first reason, else its state."""
        return self.reasons[0] if self.reasons else self.state

    def as_dict(self) -> dict[str, Any]:
        return {"state": self.state, "intervals": self.intervals,
                "partial_intervals": self.partial_intervals, "quanta": self.quanta,
                "span_s": self.span_s, "reasons": list(self.reasons),
                "unpriced_models": list(self.unpriced_models)}


@dataclass(frozen=True, kw_only=True, slots=True)
class UsageWindowPoints:
    """One plan window: the provider's percentage evidence, used and left points, burn,
    fill time and the rate's evidence."""

    limit_id: str
    name: str
    window_minutes: int
    used_percent: float | None
    resets_at: float | None
    reading_age_s: float | None
    provider_percent_per_hour: ProvenancedNumber
    usage_points_used: ProvenancedNumber
    usage_points_left: ProvenancedNumber
    usage_points_left_conservative: ProvenancedNumber
    usage_points_left_optimistic: ProvenancedNumber
    burn_per_hour: ProvenancedNumber
    burn_per_hour_conservative: ProvenancedNumber
    burn_per_hour_optimistic: ProvenancedNumber
    fills_at: ProvenancedNumber
    fill_reason: str
    calibration: Calibration

    def as_dict(self) -> dict[str, Any]:
        out = {
            "limit_id": self.limit_id, "name": self.name,
            "window_minutes": self.window_minutes,
            "used_percent": self.used_percent, "resets_at": self.resets_at,
            "reading_age_s": self.reading_age_s,
            "provider_percent_per_hour": self.provider_percent_per_hour.as_dict(),
            "usage_points_used": self.usage_points_used.as_dict(),
            "usage_points_left": self.usage_points_left.as_dict(),
            "usage_points_left_conservative": self.usage_points_left_conservative.as_dict(),
            "usage_points_left_optimistic": self.usage_points_left_optimistic.as_dict(),
            "burn_per_hour": self.burn_per_hour.as_dict(),
            "burn_per_hour_conservative": self.burn_per_hour_conservative.as_dict(),
            "burn_per_hour_optimistic": self.burn_per_hour_optimistic.as_dict(),
            "fills_at": self.fills_at.as_dict(), "fill_reason": self.fill_reason,
            "calibration": self.calibration.as_dict(),
        }
        unknown = [name for name in ("used_percent", "resets_at", "reading_age_s")
                   if out[name] is None]
        for name in unknown:
            del out[name]
        if unknown:
            out["unknown"] = unknown
        return out


@dataclass(frozen=True, kw_only=True, slots=True)
class UsageAccountPoints:
    """Every window of one usage account and its one figure: the least conservative
    left points of its applicable windows (`deciding_window` names that window).
    `reason` says why the account has no windows to show, or is None."""

    id: str
    name: str
    harness: str
    plan: Mapping[str, Any] | None
    plan_epoch_id: int | None
    windows: tuple[UsageWindowPoints, ...]
    usage_points_left: ProvenancedNumber
    deciding_window: str | None
    reason: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {"id": self.id, "name": self.name, "harness": self.harness,
                "plan": self.plan, "plan_epoch_id": self.plan_epoch_id,
                "windows": [window.as_dict() for window in self.windows],
                "usage_points_left": self.usage_points_left.as_dict(),
                "deciding_window": self.deciding_window, "reason": self.reason}


@dataclass(frozen=True, kw_only=True, slots=True)
class UsagePoints:
    """Every selected usage account's windows. `unpriced_models` names each model with
    no price that a shown burn or rate met."""

    now: float
    accounts: tuple[UsageAccountPoints, ...]
    notes: tuple[str, ...] = ()
    unpriced_models: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {"now": self.now, "accounts": [item.as_dict() for item in self.accounts],
                "notes": list(self.notes), "unpriced_models": list(self.unpriced_models)}


@dataclass(frozen=True, kw_only=True, slots=True)
class GroupRun:
    """One run of a group's opening: its facts, its `state` (`complete`, `partial`,
    `unpriced`, `no tokens were recorded`, `no end recorded` or `started no turn`) and
    whether it is counted. A run that started no turn is not counted and not missed."""

    run_id: str
    part: str
    harness: str
    usage_account: str
    started_at: float
    ended_at: float | None
    state: str
    is_counted: bool
    unpriced_models: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "run_id": self.run_id, "part": self.part, "harness": self.harness,
            "usage_account": self.usage_account, "started_at": self.started_at,
            "ended_at": self.ended_at, "state": self.state,
            "is_counted": self.is_counted,
            "unpriced_models": list(self.unpriced_models)}
        if self.ended_at is None:
            del out["ended_at"]
            out["unknown"] = ["ended_at"]
        return out


@dataclass(frozen=True, kw_only=True, slots=True)
class GroupPartPoints:
    """One part of a group's opening, or the whole of it (`part` is then None): how many
    of its runs are counted, not counted and started no turn, and their cost on every
    window of every account. With `is_lower_bound` the costs are at least that much,
    since a run of it is not counted. `share` is the part's fraction of the whole, None
    for the whole itself and while any figure of the opening is a lower bound."""

    part: str | None
    counted_runs: int
    uncounted_runs: int
    no_turn_runs: int
    is_lower_bound: bool
    share: float | None
    costs: tuple[WindowCost, ...]

    def as_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "part": self.part, "counted_runs": self.counted_runs,
            "uncounted_runs": self.uncounted_runs, "no_turn_runs": self.no_turn_runs,
            "is_lower_bound": self.is_lower_bound, "share": self.share,
            "costs": [item.as_dict() for item in self.costs]}
        unknown = [name for name in ("part", "share") if out[name] is None]
        for name in unknown:
            del out[name]
        if unknown:
            out["unknown"] = unknown
        return out


@dataclass(frozen=True, kw_only=True, slots=True)
class GroupUsagePoints:
    """What one opening of a group used: the whole, each part, every run read, and
    whether it is complete. `reasons` says why it is not; `missing_runs` is the number
    of runs its closer named that usage has no record of; `unpriced_models` names the
    models of its runs the table can't price."""

    opening: groups.GroupOpening
    whole: GroupPartPoints
    parts: tuple[GroupPartPoints, ...]
    runs: tuple[GroupRun, ...]
    is_complete: bool
    reasons: tuple[str, ...] = ()
    unpriced_models: tuple[str, ...] = ()

    @property
    def missing_runs(self) -> int:
        return self.opening.missing_runs

    def as_dict(self) -> dict[str, Any]:
        return {"opening": self.opening.as_dict(), "whole": self.whole.as_dict(),
                "parts": [item.as_dict() for item in self.parts],
                "runs": [item.as_dict() for item in self.runs],
                "is_complete": self.is_complete, "reasons": list(self.reasons),
                "unpriced_models": list(self.unpriced_models)}


# --- sizes ----------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class _Size:
    """A group of requests' weighted size, never shown: the tracker's price of them, or
    None with `reason` (and `unpriced_models` for a model with no price)."""

    value: float | None
    partial: bool = False
    configured: bool = False
    absent: tuple[str, ...] = ()
    rules: tuple[str, ...] = ()
    unpriced_models: tuple[str, ...] = ()
    reason: str | None = None

    @property
    def complete(self) -> bool:
        return self.value is not None and not self.partial

    def labels(self, *, local: bool) -> set[str]:
        found = set()
        if self.configured:
            found.add("configured")
        if self.partial:
            found.add("estimate")
        if local:
            found.add("local-only")
        return found or {"measured"}


def _model_label(model: Any) -> str:
    return model if isinstance(model, str) and model else "(no model)"


def _configured(facts: Any) -> bool:
    """Whether a price row of usage's config priced these facts."""
    from .models import OVERRIDE_LAYER
    from .settings import PRICE_FIELDS

    provenance = getattr(facts, "provenance", None)
    return (provenance is not None and provenance.layer == OVERRIDE_LAYER
            and any(name in PRICE_FIELDS for name in provenance.overridden))


def _holds(group: cost.RecordGroup) -> bool:
    sums = group.sums
    return bool(sums.input or sums.cache_read or sums.cache_write or sums.cache_write_1h
                or sums.output or sums.unknown_any)


def _groups_size(groups: Sequence[cost.RecordGroup]) -> _Size:
    """The size of priced record groups (`cost.price_records`). Unknown with no group, and
    with a group of an unpriced model that holds tokens or unknown counts."""
    if not groups:
        return _Size(None, reason=NO_TOKENS)
    unpriced = sorted({_model_label(group.model) for group in groups
                       if not group.priced.priced and _holds(group)})
    if unpriced:
        return _Size(None, unpriced_models=tuple(unpriced),
                     reason=_no_price(unpriced))
    priced = [group for group in groups if group.priced.priced]
    absent = {name for group in groups for name in group.absent}
    return _Size(
        float(sum(group.priced.cost for group in priced)),
        partial=any(group.priced.unknown_rows for group in groups),
        configured=any(_configured(group.facts) for group in priced),
        absent=tuple(name for name in cost.TOKEN_CLASSES if name in absent),
        rules=tuple(sorted({group.priced.rule for group in groups if group.priced.rule})))


def _span_size(span: Mapping[str, Any] | None) -> _Size:
    """The size of one span of `reports.account_sums`: unknown with no index, and when an
    unpriced group holds tokens or unknown counts."""
    from .models import OVERRIDE_LAYER
    from .settings import PRICE_FIELDS

    if span is None:
        return _Size(None, reason=NO_INDEX)
    if span["unpriced_tokens"] or span["unpriced_unknown_rows"]:
        models = tuple(span["unpriced_models"])
        return _Size(None, unpriced_models=models, reason=_no_price(models))
    configured = any(item.get("layer") == OVERRIDE_LAYER
                     and any(name in PRICE_FIELDS for name in item.get("overridden", ()))
                     for item in span.get("provenance", ()))
    return _Size(float(span.get("cost", 0.0)), partial=bool(span["unknown_rows"]),
                 configured=configured, absent=tuple(span["absent_classes"]),
                 rules=tuple(span["rules"]))


def _no_price(models: Iterable[str]) -> str:
    names = sorted(models)
    return (f"{_and(names)} {'has' if len(names) == 1 else 'have'} no price")


def _and(names: Sequence[str]) -> str:
    if len(names) <= 1:
        return "".join(names)
    return ", ".join(names[:-1]) + " and " + names[-1]


def _sum_sizes(sizes: Sequence[_Size]) -> _Size:
    """Several known sizes as one, for the labels of a profile."""
    absent = {name for size in sizes for name in size.absent}
    return _Size(None, partial=any(size.partial for size in sizes),
                 configured=any(size.configured for size in sizes),
                 absent=tuple(name for name in cost.TOKEN_CLASSES if name in absent),
                 rules=tuple(sorted({rule for size in sizes for rule in size.rules})))


# --- rates and conversion -------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class _Rate:
    """One window's percent per size, never shown."""

    typical: float
    conservative: float
    optimistic: float
    labels: tuple[str, ...]
    rules: tuple[str, ...] = ()


def _convert(size: _Size, rate: _Rate | None, *, local: bool,
             scale: float = 1.0) -> PointBounds:
    """A size in a window's points: the size times the rate, each bound, labelled with the
    union of the size's and the rate's labels, less `measured`."""
    labels = (size.labels(local=local) | set(() if rate is None else rate.labels)
              | {"estimate"}) - {"measured"}
    if rate is None:
        labels.add("local-only")
    uncertainty = tuple(size.rules) + (() if rate is None else rate.rules)

    def one(per: float | None) -> ProvenancedNumber:
        value = (None if size.value is None or per is None
                 else size.value * scale * per)
        return ProvenancedNumber(value=value, provenance_labels=tuple(labels),
                                  uncertainty=uncertainty, absent_classes=size.absent)

    if rate is None:
        return PointBounds(typical=one(None), conservative=one(None), optimistic=one(None))
    return PointBounds(typical=one(rate.typical), conservative=one(rate.conservative),
                       optimistic=one(rate.optimistic))


def _measured(value: float | None) -> ProvenancedNumber:
    return ProvenancedNumber(value=value, provenance_labels=("measured",))


# --- the windows of each account ------------------------------------------------------

@dataclass(frozen=True, slots=True)
class _Window:
    plan_window: accounts.PlanWindow
    calibration: Calibration
    rate: _Rate | None


@dataclass(frozen=True, slots=True)
class _Frame:
    """One account's plan, epoch and windows, each with its rate."""

    account: accounts.UsageAccount
    plan: accounts.Plan | None
    epoch_id: int | None
    windows: tuple[_Window, ...]
    reason: str | None = None
    #: Windows made up from the harness's reader for an account with none to show.
    stand_ins: bool = False


@dataclass(frozen=True, slots=True)
class _Interval:
    start: float
    end: float
    percent_delta: float
    percent_quantum: float
    size: _Size


def _frames(selected: Sequence[accounts.UsageAccount], readings_conn: sqlite3.Connection,
            now: float, env: Mapping[str, str] | None, table: Any,
            known_windows: Mapping[str, Sequence[tuple[str, int]]]) -> list[_Frame]:
    """Each account's windows with their rates, worked out once. `known_windows` gives
    each account's read windows, `(limit id, minutes)`, for an account whose plan has
    none."""
    out = []
    for account in selected:
        if account.harness not in harnesses.LIMITS:
            out.append(_Frame(account, account.plan, None, (), NO_READER))
            continue
        epoch = readings_conn.execute(
            "SELECT * FROM account_plan_epochs WHERE usage_account_id = ? "
            "AND ended_at IS NULL ORDER BY started_at DESC LIMIT 1",
            (account.id,)).fetchone()
        epoch_id = None if epoch is None else int(epoch["id"])
        plan = account.plan
        if ((plan is None or not plan.complete) and epoch is not None
                and not bool(epoch["mismatch"])):
            stored_plan = _epoch_plan(epoch)
            if stored_plan is not None:
                plan = stored_plan
        plan_windows = () if plan is None else plan.windows
        stand_ins = False
        if not plan_windows:
            plan_windows = tuple(
                accounts.PlanWindow(limit_id, _window_name(minutes), minutes)
                for limit_id, minutes in sorted(known_windows.get(account.id, ()),
                                                key=lambda key: (key[1], key[0])))
        if not plan_windows:
            stand_ins = True
            plan_windows = tuple(
                accounts.PlanWindow(window_names.MAIN_LIMIT[account.harness], name,
                                    _READER_MINUTES[name])
                for name in window_names.READERS.get(account.harness, ()))
        found = []
        for plan_window in plan_windows:
            if stand_ins:
                calibration, rate = Calibration(state="no-window",
                                                reasons=(NO_WINDOW_YET,)), None
            elif account.harness in UNNAMED_GROUPS:
                calibration, rate = Calibration(
                    state="models-unnamed", reasons=(UNNAMED_GROUPS[account.harness],)), None
            else:
                calibration, rate = _calibrate(account, plan, plan_window, readings_conn,
                                               epoch_id, epoch, now, env, table)
            found.append(_Window(plan_window, calibration, rate))
        out.append(_Frame(account, plan, epoch_id, tuple(found), stand_ins=stand_ins))
    return out


_READER_MINUTES = {"5h": window_names.FIVE_HOUR, "7d": window_names.SEVEN_DAY}


def _stored_windows(readings_conn: sqlite3.Connection, selected: Sequence[Any],
                    now: float, days: float) -> dict[str, list[tuple[str, int]]]:
    """Each account's windows with a length in the readings store's recent history."""
    out: dict[str, list[tuple[str, int]]] = {}
    for account in selected:
        rows = readings_conn.execute(
            "SELECT DISTINCT limit_id, window_minutes FROM readings "
            "WHERE usage_account_id = ? AND harness = ? AND window_minutes IS NOT NULL "
            "AND observed_at >= ?",
            (account.id, account.harness, now - days * readings.DAY)).fetchall()
        out[account.id] = [(str(row[0]), int(row[1])) for row in rows]
    return out


def _calibrate(account: accounts.UsageAccount, plan: accounts.Plan | None,
               window: accounts.PlanWindow, readings_conn: sqlite3.Connection,
               epoch_id: int | None, epoch: Any, now: float,
               env: Mapping[str, str] | None, table: Any,
               ) -> tuple[Calibration, _Rate | None]:
    """A window's rate from the last `RATE_DAYS` days of readings, with its evidence."""
    refused = _plan_refusal(plan, epoch)
    if refused is not None:
        return refused, None
    return _judge(_intervals(account, window, readings_conn, epoch_id,
                             since=now - RATE_DAYS * readings.DAY, env=env, table=table))


def _plan_refusal(plan: accounts.Plan | None, epoch: Any) -> Calibration | None:
    """Why a plan gives no window a rate, or None when it can."""
    if plan is None or not plan.complete:
        return Calibration(state="incomplete-plan", reasons=("plan is incomplete",))
    if epoch is not None and bool(epoch["mismatch"]):
        return Calibration(state="plan-mismatch",
                           reasons=("configured and detected plans disagree",))
    return None


def _intervals(account: accounts.UsageAccount, window: accounts.PlanWindow,
               readings_conn: sqlite3.Connection, epoch_id: int | None, *, since: float,
               env: Mapping[str, str] | None, table: Any) -> list[_Interval]:
    """The window's climbs from `since` on, inside the plan epoch, each with the account's
    whole indexed flow over it."""
    from . import reports

    stored = readings_conn.execute(
        "SELECT * FROM readings WHERE usage_account_id = ? AND harness = ? "
        "AND limit_id = ? AND window_minutes = ? AND used_percent IS NOT NULL "
        "AND observed_at >= ? "
        "ORDER BY observed_at, id",
        (account.id, account.harness, window.id, window.minutes, since)).fetchall()
    pairs = [(start, end) for start, end in _calibration_pairs(stored, window.minutes)
             if epoch_id is None or end["plan_epoch_id"] == epoch_id]
    spans = [(float(start["observed_at"]), float(end["observed_at"]))
             for start, end in pairs]
    sums: Sequence[Mapping[str, Any] | None] = []
    if spans:
        found = reports.account_sums(account.id, spans, env=env, table=table)
        sums = [None] * len(spans) if found is None else found
    return [
        _Interval(span[0], span[1], float(end["used_percent"] - start["used_percent"]),
                  _pair_quantum(start, end), _span_size(total))
        for (start, end), span, total in zip(pairs, spans, sums, strict=True)]


def _judge(intervals: Sequence[_Interval]) -> tuple[Calibration, _Rate | None]:
    """The calibration a set of intervals gives, and the rate when it is ready."""
    complete = [item for item in intervals if item.size.complete]
    left_out = [item for item in intervals if not item.size.complete]
    unpriced = tuple(sorted({model for item in left_out
                             for model in item.size.unpriced_models}))
    movement = sum(item.percent_delta for item in complete)
    span_s = None if not complete else max(item.end for item in complete) - min(
        item.start for item in complete)
    common = {"intervals": len(complete), "partial_intervals": len(left_out),
              "quanta": movement, "span_s": span_s, "unpriced_models": unpriced}
    enough = len(complete) >= MIN_INTERVALS and movement >= MIN_QUANTA
    if not enough:
        reasons = [f"needs {MIN_INTERVALS} complete intervals and {MIN_QUANTA:g} "
                   "percentage points of movement"]
        if left_out and any(item.size.reason == NO_INDEX for item in left_out):
            reasons.append(NO_INDEX)
        return Calibration(state="collecting", reasons=tuple(reasons), **common), None
    if not any(item.size.value for item in complete):
        return Calibration(state="collecting",
                           reasons=("no climb holds a request this index has read",),
                           **common), None
    if _rate_changed(complete):
        return Calibration(
            state="changed",
            reasons=("the newest three intervals do not overlap the active rate",),
            **common), None
    return Calibration(state="ready", **common), _fit(complete)


def _last_known_rate(account: accounts.UsageAccount, window: accounts.PlanWindow,
                     readings_conn: sqlite3.Connection, epoch_id: int | None, *,
                     now: float, days: float, env: Mapping[str, str] | None,
                     table: Any) -> tuple[_Rate | None, float | None]:
    """The newest rate the kept readings gave, and how many seconds old it is.

    The readings of the last `days` days inside the plan epoch are read once. For each
    interval end, newest first, the intervals of the `RATE_DAYS` days up to that end are
    judged as `_calibrate` judges the current ones; the first that is ready is the rate,
    its age `now` less that end. `(None, None)` when none is."""
    intervals = _intervals(account, window, readings_conn, epoch_id,
                           since=now - days * readings.DAY, env=env, table=table)
    for end in sorted({item.end for item in intervals}, reverse=True):
        start = end - RATE_DAYS * readings.DAY
        _, rate = _judge([item for item in intervals
                          if item.start >= start and item.end <= end])
        if rate is not None:
            return rate, max(0.0, now - end)
    return None, None


def _fit(intervals: Sequence[_Interval]) -> _Rate:
    """One nonnegative percent per size and its bounds, from complete intervals.

    Typical is all movement over all size. Conservative is the highest of the pooled rate
    with each interval's quantum added and each flowing interval's own rate so widened;
    optimistic the lowest of each flowing, moving interval's rate narrowed by its
    quantum. A climb with no local flow counts only through the pooled rates."""
    size = sum(item.size.value or 0.0 for item in intervals)
    movement = sum(item.percent_delta for item in intervals)
    quanta = sum(item.percent_quantum for item in intervals)
    typical = max(0.0, movement) / size
    conservative = max([(movement + quanta) / size, *(
        (item.percent_delta + item.percent_quantum) / item.size.value
        for item in intervals if item.size.value and item.percent_delta > 0)])
    optimistic = min([
        max(0.0, item.percent_delta - item.percent_quantum) / item.size.value
        for item in intervals if item.size.value and item.percent_delta > 0
    ], default=typical)
    labels = {"estimate", "local-only"}
    if any(item.size.configured for item in intervals):
        labels.add("configured")
    return _Rate(typical=typical, conservative=max(conservative, typical),
                 optimistic=min(optimistic, typical), labels=tuple(sorted(labels)),
                 rules=tuple(sorted({rule for item in intervals
                                     for rule in item.size.rules})))


def _rate_changed(intervals: Sequence[_Interval]) -> bool:
    """Whether the newest three complete intervals all sit on one side of the earlier
    ones' rates: the pooled one and each flowing interval's own, as `_fit` counts them. A
    newest interval with no local flow moved the percent for no size, so it sits above."""
    if len(intervals) < MIN_INTERVALS + 3:
        return False
    active = intervals[:-3]
    newest = intervals[-3:]
    if len(active) < MIN_INTERVALS or sum(item.percent_delta for item in active) < MIN_QUANTA:
        return False

    size = sum(item.size.value or 0.0 for item in active)
    if not size:
        return False
    active_rates = [sum(item.percent_delta for item in active) / size,
                    *(item.percent_delta / item.size.value for item in active
                      if item.size.value)]
    newest_rates = [item.percent_delta / item.size.value if item.size.value else math.inf
                    for item in newest]
    return (max(newest_rates) < min(active_rates)
            or min(newest_rates) > max(active_rates))


def _calibration_pairs(stored: Sequence[Any], window_minutes: int,
                       ) -> list[tuple[Any, Any]]:
    """Three-point climbs inside one approximate reset and plan epoch.

    Provider reset timestamps can move by a few seconds as a source refreshes. A change
    larger than half the window separates periods. A late reading with a lower percent
    remains evidence from the same period and cannot become a new climb start.
    """
    groups: list[list[Any]] = []
    tolerance_s = window_minutes * 30.0
    for reading in stored:
        reset = reading["resets_at"]
        epoch_id = reading["plan_epoch_id"]
        if reset is None:
            continue
        if not groups:
            groups.append([reading])
            continue
        previous = groups[-1][-1]
        previous_reset = previous["resets_at"]
        same_period = (previous_reset is not None
                       and abs(float(reset) - float(previous_reset)) <= tolerance_s)
        if previous["plan_epoch_id"] != epoch_id or not same_period:
            groups.append([reading])
        else:
            groups[-1].append(reading)
    return [pair for group in groups for pair in spend.climb_pairs(group)]


def _pair_quantum(start: Any, end: Any) -> float:
    first = _percent_precision(start["used_percent"])
    second = _percent_precision(end["used_percent"])
    return (first + second) / 2


def _percent_precision(value: Any) -> float:
    text = format(float(value), ".12f").rstrip("0").rstrip(".")
    return 1.0 if "." not in text else 10.0 ** -len(text.rsplit(".", 1)[1])


def _epoch_plan(epoch: Any) -> accounts.Plan | None:
    """The effective plan facts stored with an active plan epoch. A window's stored
    allowance is read and left out: no window is valued from one."""
    import json

    try:
        raw_windows = json.loads(epoch["windows"])
    except (TypeError, ValueError):
        return None
    if not isinstance(raw_windows, list):
        return None
    windows = []
    for raw in raw_windows:
        if not isinstance(raw, Mapping):
            return None
        minutes = _known_int(raw.get("minutes"))
        limit_id = raw.get("id")
        name = raw.get("name")
        if minutes is None or not isinstance(limit_id, str) or not isinstance(name, str):
            return None
        windows.append(accounts.PlanWindow(limit_id, name, minutes))
    tier = epoch["tier"]
    provider_plan_id = epoch["provider_plan_id"]
    source = epoch["source"]
    return accounts.Plan(
        tier if isinstance(tier, str) else None, tuple(windows),
        provider_plan_id if isinstance(provider_plan_id, str) else None,
        source if isinstance(source, str) else "detected",
        _known_number(epoch["observed_at"]))


# --- usage_points ---------------------------------------------------------------------

def usage_points(*, usage_account: str | None = None, harness: str | None = None,
                 window: str | None = None, fresh: bool = True, pull: bool = True,
                 now: float | None = None,
                 env: Mapping[str, str] | None = None) -> UsagePoints:
    """Every selected account's windows: used and left points, burn, fill time, the
    provider's evidence and the rate's. `window` narrows the windows shown, never the
    account's figure."""
    at = _clock() if now is None else float(now)
    if fresh:
        from . import index

        index.pass_(env=env, now=at)
    settings = _settings(env)
    selected = accounts.all_accounts(settings, env=env)
    if usage_account is not None:
        selected = [account for account in selected if account.id == usage_account]
        if not selected:
            raise ValueError(f"unknown usage account {usage_account!r}")
    if harness is not None:
        selected = [account for account in selected if account.harness == harness]
    limit_rows: dict[tuple[str, str, int], Any] = {}
    known: dict[str, list[tuple[str, int]]] = {}
    lengthless: set[str] = set()
    notes: list[str] = []
    from . import limits

    for account in selected:
        if account.harness not in limits.HARNESSES:
            continue
        try:
            result = limits.limits(harness=account.harness, usage_account=account.id,
                                   now=at, pull=pull, env=env)
        except ValueError as exc:
            notes.append(str(exc))
            continue
        notes.extend(result.notes)
        for row in result.rows:
            minutes = _known_int(row.window_minutes)
            if minutes is not None:
                limit_rows[(account.id, row.limit_id, minutes)] = row
                if _known_number(row.observed_at) is not None:
                    known.setdefault(account.id, []).append((row.limit_id, minutes))
            elif (account.harness in limits.CHOSEN_LENGTH
                  and _known_number(row.used_percent) is not None):
                lengthless.add(account.id)
        if account.id in lengthless:
            notes.append(f"{account.name}: a window was read with no length, so it can't be "
                         "valued and what the account has left is unknown")
    table = _table(env)
    _check_index(env)
    readings_conn = readings.open_store(env)
    readings_conn.row_factory = sqlite3.Row
    try:
        frames = _frames(selected, readings_conn, at, env, table, known)
    finally:
        readings_conn.close()
    burn_hours = float(settings["points.burn_hours"])
    out = []
    unpriced: set[str] = set()
    for frame in frames:
        burn = _burn(frame, at, burn_hours, env, table)
        account_points = _account_points(frame, limit_rows, burn, settings, at, window, env,
                                         lengthless=frame.account.id in lengthless)
        out.append(account_points)
        if frame.reason is None:
            unpriced.update(burn.unpriced_models)
            for item in frame.windows:
                unpriced.update(item.calibration.unpriced_models)
    return UsagePoints(now=at, accounts=tuple(out), notes=tuple(dict.fromkeys(notes)),
                       unpriced_models=tuple(sorted(unpriced)))


def _burn(frame: _Frame, now: float, hours: float, env: Mapping[str, str] | None,
          table: Any) -> _Size:
    """The account's whole indexed flow over the last `hours` hours."""
    from . import reports

    if frame.reason is not None:
        return _Size(None, reason=frame.reason)
    found = reports.account_sums(frame.account.id, [(now - hours * 3600, now)],
                                 env=env, table=table)
    return _span_size(None if found is None else found[0])


def _account_points(frame: _Frame, limit_rows: Mapping[tuple[str, str, int], Any],
                    burn: _Size, settings: Any, now: float, wanted_window: str | None,
                    env: Mapping[str, str] | None, *, lengthless: bool = False,
                    ) -> UsageAccountPoints:
    account = frame.account
    hours = float(settings["points.burn_hours"])
    windows: list[UsageWindowPoints] = []
    for item in frame.windows:
        plan_window = item.plan_window
        row = limit_rows.get((account.id, plan_window.id, plan_window.minutes))
        age_s = _known_number(None if row is None else row.age_s)
        row_is_fresh = (row is not None and row.state == "fresh" and age_s is not None
                        and age_s <= float(settings["limits.max_age_s"]))
        used = _known_number(row.used_percent) if row_is_fresh else None
        reset = _known_number(row.resets_at) if row_is_fresh else None
        left = None if used is None else max(0.0, 100.0 - used)
        burn_points = _convert(burn, item.rate, local=True, scale=1.0 / hours)
        fill, fill_reason = _fill(_measured(left), burn_points.typical, reset, now,
                                  None if item.rate is not None else item.calibration)
        windows.append(UsageWindowPoints(
            limit_id=plan_window.id, name=plan_window.name,
            window_minutes=plan_window.minutes, used_percent=used, resets_at=reset,
            reading_age_s=age_s,
            provider_percent_per_hour=_provider_pace(
                account, plan_window, row_is_fresh=row_is_fresh, now=now, env=env),
            usage_points_used=_measured(used),
            usage_points_left=_measured(left),
            usage_points_left_conservative=_measured(left),
            usage_points_left_optimistic=_measured(left),
            burn_per_hour=burn_points.typical,
            burn_per_hour_conservative=burn_points.conservative,
            burn_per_hour_optimistic=burn_points.optimistic,
            fills_at=fill, fill_reason=fill_reason, calibration=item.calibration))
    deciding = None
    if (frame.reason is not None or not windows or lengthless
            or any(item.usage_points_left_conservative.value is None for item in windows)):
        scalar = _measured(None)
    else:
        chosen = min(windows, key=lambda item: item.usage_points_left_conservative.value)
        scalar = chosen.usage_points_left_conservative
        deciding = chosen.name
    shown = tuple(
        item for item in windows
        if wanted_window is None or wanted_window in (item.name, f"{item.window_minutes}m"))
    plan = frame.plan
    return UsageAccountPoints(
        id=account.id, name=account.name, harness=account.harness,
        plan=None if plan is None else plan.as_dict(), plan_epoch_id=frame.epoch_id,
        windows=shown, usage_points_left=scalar, deciding_window=deciding,
        reason=frame.reason)


def _provider_pace(account: accounts.UsageAccount, window: accounts.PlanWindow, *,
                   row_is_fresh: bool, now: float,
                   env: Mapping[str, str] | None) -> ProvenancedNumber:
    value = None
    if row_is_fresh:
        from . import limits

        try:
            found = limits.readings(
                account.harness, window.id, window.minutes, now=now, env=env,
                usage_account=account.id)
        except ValueError:
            found = None
        if found is not None and found.paces:
            value = _known_number(found.paces[0].per_hour)
    return ProvenancedNumber(value=value, provenance_labels=("measured",))


def _fill(left: ProvenancedNumber, burn: ProvenancedNumber, resets_at: float | None,
          now: float, calibration: Calibration | None) -> tuple[ProvenancedNumber, str]:
    """When the left points run out at the typical burn, capped at the reset."""
    labels = (set(left.provenance_labels) | set(burn.provenance_labels)
              | {"estimate"}) - {"measured"}
    common = {"provenance_labels": tuple(labels), "uncertainty": burn.uncertainty,
              "absent_classes": burn.absent_classes}
    if left.value is None:
        return ProvenancedNumber(value=None, **common), "usage points left are unknown"
    if calibration is not None:
        return (ProvenancedNumber(value=None, **common),
                f"burn is unknown: {calibration.reason}")
    if burn.value is None:
        return ProvenancedNumber(value=None, **common), "burn is unknown"
    if burn.value <= 0:
        return ProvenancedNumber(value=None, **common), "burn is not positive"
    projected = now + left.value / burn.value * 3600
    if resets_at is None:
        return ProvenancedNumber(value=projected, **common), "provider reset is unknown"
    if resets_at <= projected:
        return ProvenancedNumber(value=resets_at, **common), "resets first"
    return ProvenancedNumber(value=projected, **common), "projected exhaustion"


# --- job costs ------------------------------------------------------------------------

def job_usage_points(*, rows: Iterable[Mapping[str, Any]], usage_account: str | None = None,
                     now: float | None = None,
                     env: Mapping[str, str] | None = None) -> JobUsagePoints:
    """What one job costs on every window of every account, or of `usage_account`.

    `rows` are the job's requests, each mapping its token classes by the index's names
    (`input`, the whole prompt; `cache_read`; `cache_write`; `cache_write_1h`;
    `output`), None where not reported, and its exact `model`, `provider`,
    `service_tier`, `speed` and `requested_at` (epoch seconds; now when absent). Reads
    the index and the readings store as they stand."""
    at = _clock() if now is None else float(now)
    records = list(rows)
    table = _table(env)
    size = _groups_size(cost.price_records(records, table)
                        if cost.reports_tokens(records) else [])
    frames = _rate_frames(usage_account, at, env, table)
    return JobUsagePoints(costs=_window_costs(frames, size, local=False),
                          rows=len(records), unpriced_models=size.unpriced_models)


def _window_costs(frames: Sequence[_Frame], size: _Size, *,
                  local: bool) -> tuple[WindowCost, ...]:
    """One size's cost on every window of every frame's account."""
    costs = []
    for frame in frames:
        for found in _frame_costs(frame, [size], local=local):
            account_id, limit_id, name, minutes, (points,), reason = found
            costs.append(WindowCost(usage_account=account_id,
                                    account_name=frame.account.name, limit_id=limit_id,
                                    window=name, window_minutes=minutes, points=points,
                                    reason=reason))
    return tuple(costs)


def _rate_frames(usage_account: str | None, now: float, env: Mapping[str, str] | None,
                 table: Any) -> list[_Frame]:
    """Every account's (or one's) windows and rates from the stores as they stand."""
    _check_index(env)
    settings = _settings(env)
    selected = accounts.all_accounts(settings, env=env)
    if usage_account is not None:
        selected = [account for account in selected if account.id == usage_account]
        if not selected:
            raise ValueError(f"unknown usage account {usage_account!r}")
    readings_conn = readings.open_store(env)
    readings_conn.row_factory = sqlite3.Row
    try:
        known = _stored_windows(readings_conn, selected, now,
                                float(settings["limits.history_days"]))
        return _frames(selected, readings_conn, now, env, table, known)
    finally:
        readings_conn.close()


def _frame_costs(frame: _Frame, sizes: Sequence[_Size], *, local: bool,
                 ) -> list[tuple[str, str | None, str | None, int | None,
                                 tuple[PointBounds, ...], str | None]]:
    """Each size's cost on each window of one account, with the reason it is unknown."""
    account = frame.account.id
    if frame.reason is not None:
        unknown = _convert(_Size(None), None, local=local)
        return [(account, None, None, None, tuple(unknown for _ in sizes), frame.reason)]
    out = []
    for item in frame.windows:
        reason = None
        if item.rate is None:
            reason = item.calibration.reason
        else:
            reason = next((size.reason for size in sizes if size.value is None), None)
        out.append((account, item.plan_window.id, item.plan_window.name,
                    item.plan_window.minutes,
                    tuple(_convert(size, item.rate, local=local) for size in sizes),
                    reason))
    return out


# --- work profiles --------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class WorkProfile:
    """What `work_profiles` decides one work label and harness hold, in sizes.

    `sizes` holds a size per job in the profile; `typical`, `low` and `high` are the
    median, least and greatest of them when every job has one, else None. The counts and
    `unpriced_models` say what keeps them unknown; `clear_at` is when the last job with
    no recorded tokens leaves the profile."""

    work: str
    harness: str
    sizes: tuple[_Size, ...]
    typical: _Size | None
    low: _Size | None
    high: _Size | None
    unpriced_jobs: int
    unpriced_models: tuple[str, ...]
    no_token_jobs: int
    clear_at: float | None
    no_end_runs: int
    left_out_runs: int
    reason: str | None


def work_profiles(conn: sqlite3.Connection, *, now: float, since: float | None = None,
                  work: str | None = None, table: Any = None,
                  ) -> tuple[list[WorkProfile], list[dict[str, Any]]]:
    """Every work profile, one per work label and harness, and the runs they read.

    This is the one place that decides what a profile holds. A profile is the ended runs
    of one work label as one harness ran them, on any of its accounts, that ended in the
    look-back: the last `PROFILE_DAYS` days, or from `since` to `now`. A run that ended
    `launch-failed` or `synthetic-error` started no turn and is no job, unless a model's
    tokens were recorded for it (rows of the harness's stand-in model, `<synthetic>`,
    are no model's). Any other ended run is a job, one with no recorded tokens included:
    one with no rows, or whose rows report no token class at all.
    A run with no end recorded that started in the look-back is counted beside the
    profile. The typical, low and high sizes stand only when every job has a size. The
    runs come back too, as JSON-ready audit records with no size."""
    if table is None:
        table = _table(None)
    look_back = PROFILE_DAYS * readings.DAY if since is None else max(0.0, now - since)
    cutoff = now - look_back
    where = ("j.kind = 'run' AND ((j.ended_at IS NOT NULL AND j.ended_at >= ?) "
             "OR (j.ended_at IS NULL AND j.started_at >= ?))")
    args: list[Any] = [cutoff, cutoff]
    if work is not None:
        where += " AND j.work = ?"
        args.append(work)
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}
    records: list[dict[str, Any]] = []
    for head, tokens in _stored_runs(conn, where, args, "j.work, j.harness, "):
        label = head["work"] or "unknown"
        state, size = _run_state(head, tokens, table)
        grouped.setdefault((label, head["harness"]), []).append(
            {"head": head, "size": size, "state": state})
        records.append(_observation(head, label, tokens, size, state))
    profiles = [_profile(label, harness, runs_of, look_back)
                for (label, harness), runs_of in sorted(grouped.items())]
    return profiles, records


def _stored_runs(conn: sqlite3.Connection, where: str, args: Sequence[Any],
                 order: str = "") -> list[tuple[Any, list[Any]]]:
    """The job rows `where` keeps, each with its token rows, by `order`, then start."""
    previous = conn.row_factory
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            "SELECT j.run_id, j.work, j.harness, j.usage_account_id, j.model AS job_model, "
            "j.started_at, j.ended_at, j.outcome, j.telemetry_state, j.label_part, "
            "t.source_request_key, t.source_generation, t.requested_at, t.model, "
            "t.service_tier, t.speed, t.inclusive_input AS input, t.cache_read, "
            "t.cache_write, t.cache_write_1h, t.output, t.completeness "
            "FROM usage_jobs j LEFT JOIN usage_job_tokens t ON t.run_id = j.run_id "
            "WHERE " + where + " ORDER BY " + order + "j.started_at, j.run_id, "
            "t.requested_at, t.source_request_key", list(args)).fetchall()
    finally:
        conn.row_factory = previous
    runs: dict[str, tuple[Any, list[Any]]] = {}
    for row in rows:
        run = runs.get(row["run_id"])
        if run is None:
            run = runs[row["run_id"]] = (row, [])
        if row["source_request_key"] is not None:
            run[1].append(row)
    return list(runs.values())


def _recorded_tokens(tokens: Sequence[Any]) -> list[Any]:
    from .models import SYNTHETIC

    recorded = [row for row in tokens if row["model"] != SYNTHETIC]
    return recorded if cost.reports_tokens(recorded) else []


def _started_no_turn(outcome: str | None, recorded: Sequence[Any]) -> bool:
    return outcome in NO_TURN_OUTCOMES and not any(row["model"] for row in recorded)


def _run_state(head: Any, tokens: Sequence[Any], table: Any) -> tuple[str, _Size | None]:
    """One stored run's state and size, by the rule `work_profiles` gives: no size for
    a run with no end or that started no turn, an unknown one for a run with no
    recorded tokens or an unpriced model."""
    if head["ended_at"] is None:
        return NO_END, None
    recorded = _recorded_tokens(tokens)
    if _started_no_turn(head["outcome"], recorded):
        return NO_TURN, None
    if not recorded:
        return NO_TOKENS, _Size(None, reason=NO_TOKENS)
    size = _groups_size(cost.price_records(recorded, table))
    return (UNPRICED if size.value is None else PARTIAL if size.partial else COMPLETE), size


def _profile(label: str, harness: str, runs: Sequence[Mapping[str, Any]],
             look_back: float) -> WorkProfile:
    jobs = [run for run in runs if run["size"] is not None]
    sizes = tuple(run["size"] for run in jobs)
    unpriced = [size for size in sizes if size.unpriced_models]
    no_tokens = [run for run in jobs if run["state"] == NO_TOKENS]
    clear_at = (max(float(run["head"]["ended_at"]) for run in no_tokens) + look_back
                if no_tokens else None)
    no_end = sum(run["state"] == NO_END for run in runs)
    left_out = sum(run["state"] == NO_TURN for run in runs)
    typical = low = high = None
    reason = None
    if not jobs:
        reason = "no job ended in the look-back"
        if left_out:
            reason = (f"no job: {left_out} {_plural(left_out, 'run')} started no turn")
    elif unpriced or no_tokens:
        reasons = []
        if unpriced:
            models = sorted({model for size in unpriced for model in size.unpriced_models})
            reasons.append(f"{len(unpriced)} {_plural(len(unpriced), 'job')} used "
                           f"{_and(models)}, which {'has' if len(models) == 1 else 'have'} "
                           "no price")
        if no_tokens:
            reasons.append(f"{len(no_tokens)} {_plural(len(no_tokens), 'job')} "
                           f"{'has' if len(no_tokens) == 1 else 'have'} no recorded tokens")
        reason = "; ".join(reasons)
    else:
        values = sorted(size.value or 0.0 for size in sizes)
        labels = _sum_sizes(sizes)
        typical = replace(labels, value=float(statistics.median(values)))
        low = replace(labels, value=values[0])
        high = replace(labels, value=values[-1])
    return WorkProfile(
        work=label, harness=harness, sizes=sizes, typical=typical, low=low, high=high,
        unpriced_jobs=len(unpriced),
        unpriced_models=tuple(sorted({model for size in unpriced
                                      for model in size.unpriced_models})),
        no_token_jobs=len(no_tokens), clear_at=clear_at, no_end_runs=no_end,
        left_out_runs=left_out, reason=reason)


def _plural(count: int, word: str) -> str:
    return word if count == 1 else word + "s"


def _observation(head: Any, label: str, tokens: Sequence[Any], size: _Size | None,
                 state: str) -> dict[str, Any]:
    """One run as the audit log keeps it: its facts and its token rows, with no size."""
    sources = []
    for row in tokens:
        classes = {name: row[name] for name in cost.TOKEN_CLASSES}
        shown: dict[str, Any] = {name: value for name, value in classes.items()
                                 if value is not None}
        missing = [name for name, value in classes.items() if value is None]
        if missing:
            shown["unknown"] = missing
        sources.append({
            "source_request_key": row["source_request_key"],
            "source_generation": row["source_generation"],
            "requested_at": row["requested_at"], "model": row["model"],
            "service_tier": row["service_tier"], "speed": row["speed"],
            "tokens": shown, "completeness": row["completeness"]})
    return {
        "run_id": head["run_id"], "work": label, "harness": head["harness"],
        "usage_account_id": head["usage_account_id"], "model": head["job_model"],
        "started_at": head["started_at"], "ended_at": head["ended_at"],
        "outcome": head["outcome"], "telemetry_state": head["telemetry_state"],
        "in_profile": size is not None, "state": state,
        "unpriced_models": [] if size is None else list(size.unpriced_models),
        "absent_classes": [] if size is None else list(size.absent),
        "source_observations": sources,
    }


def usage_point_jobs(*, work: str | None = None, since: float | None = None,
                     env: Mapping[str, str] | None = None) -> UsagePointJobs:
    """Every work profile (`work_profiles`) in every window's points of every account:
    the typical, low and high job's cost on each, from the stores as they stand."""
    now = _clock()
    table = _table(env)
    conn = readings.open_store(env)
    try:
        found, records = work_profiles(conn, now=now, since=since, work=work, table=table)
    finally:
        conn.close()
    frames = _rate_frames(None, now, env, table)
    profiles = []
    for item in found:
        sizes = ((item.typical, item.low, item.high) if item.typical is not None
                 else (_Size(None),) * 3)
        costs = []
        for frame in frames:
            for found_cost in _frame_costs(frame, sizes, local=True):
                account_id, limit_id, name, minutes, (typical, low, high), reason = found_cost
                if item.typical is None:
                    reason = item.reason
                costs.append(ProfileCost(usage_account=account_id,
                                         account_name=frame.account.name,
                                         limit_id=limit_id,
                                         window=name, window_minutes=minutes,
                                         typical=typical, low=low, high=high,
                                         reason=reason))
        profiles.append(UsagePointProfile(
            work=item.work, harness=item.harness, jobs=len(item.sizes),
            costs=tuple(costs), unpriced_jobs=item.unpriced_jobs,
            unpriced_models=item.unpriced_models, no_token_jobs=item.no_token_jobs,
            no_tokens_clear_at=item.clear_at, no_end_runs=item.no_end_runs,
            left_out_runs=item.left_out_runs, reason=item.reason))
    look_back = PROFILE_DAYS * readings.DAY if since is None else max(0.0, now - since)
    return UsagePointJobs(since=now - look_back, profiles=tuple(profiles),
                          observations=tuple(records))


# --- groups ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class _PartSum:
    """One part's runs, or the whole opening's: the sum of the sizes its runs have, and
    how many are counted, not counted and started no turn."""

    part: str | None
    size: _Size
    counted: int
    uncounted: int
    no_turn: int


@dataclass(frozen=True, slots=True)
class GroupSums:
    """What `group_sums` decides one opening holds, in sizes: the whole, each part by
    name, every run read, and why it is not complete (nothing when it is)."""

    opening: groups.GroupOpening
    whole: _PartSum
    parts: tuple[_PartSum, ...]
    runs: tuple[GroupRun, ...]
    reasons: tuple[str, ...]
    expired_runs: int = 0

    @property
    def is_complete(self) -> bool:
        return not self.reasons


def _expiring_group_runs(conn: sqlite3.Connection, group: str, opened_at: float,
                         closed_at: float, cutoff: float) -> int:
    """Count the opening's runs that expiry removes, excluding runs with no turn."""
    runs = _stored_runs(conn, "j.label_group = ? AND j.started_at >= ? "
                        "AND j.started_at < ? AND j.ended_at < ?",
                        (group, opened_at, closed_at, cutoff))
    return sum(not _started_no_turn(head["outcome"], _recorded_tokens(tokens))
               for head, tokens in runs)


def group_sums(conn: sqlite3.Connection, opening: groups.GroupOpening, *,
               table: Any = None) -> GroupSums:
    """The sums of one opening's runs: the labelled runs of its group that started in
    it, from `opened_at` up to and not at `closed_at`. This is the one place that
    decides what an opening holds and whether it is complete (the module doc gives the
    rule)."""
    if table is None:
        table = _table(None)
    where = "j.label_group = ? AND j.started_at >= ?"
    args = [opening.group, opening.opened_at]
    if opening.closed_at is not None:
        where += " AND j.started_at < ?"
        args.append(opening.closed_at)
    runs: list[GroupRun] = []
    sizes: dict[str, list[_Size | None]] = {}
    for head, tokens in _stored_runs(conn, where, args):
        state, size = _run_state(head, tokens, table)
        part = head["label_part"] or ""
        sizes.setdefault(part, []).append(size)
        runs.append(GroupRun(
            run_id=head["run_id"], part=part, harness=head["harness"],
            usage_account=head["usage_account_id"], started_at=head["started_at"],
            ended_at=head["ended_at"], state=state, is_counted=state == COMPLETE,
            unpriced_models=() if size is None else size.unpriced_models))
    by_part = {part: [run for run in runs if run.part == part] for part in sizes}
    parts = tuple(_part_sum(part, by_part[part], sizes[part]) for part in sorted(sizes))
    whole = _part_sum(None, runs, [size for found in sizes.values() for size in found])
    reasons = []
    if opening.is_open:
        reasons.append("the group is open")
    elif opening.outcome != groups.FINISHED:
        reasons.append(f"the group was {opening.outcome}")
    if not whole.counted:
        reasons.append(NO_COUNTED_RUN)
    if whole.uncounted:
        reasons.append(f"{whole.uncounted} {_plural(whole.uncounted, 'run')} not counted")
    if opening.missing_runs:
        reasons.append(f"{opening.missing_runs} {_plural(opening.missing_runs, 'run')} "
                       "with no usage record")
    expired = conn.execute("SELECT value FROM meta WHERE key = ?",
                           (groups._expired_runs_key(opening.group, opening.opened_at),)
                           ).fetchone()
    expired_runs = 0 if expired is None else int(expired[0])
    if expired_runs:
        reasons.append(f"{expired_runs} {_plural(expired_runs, 'run')} "
                       "expired from usage history")
    return GroupSums(opening=opening, whole=whole, parts=parts, runs=tuple(runs),
                     reasons=tuple(reasons), expired_runs=expired_runs)


def _part_sum(part: str | None, runs: Sequence[GroupRun],
              sizes: Sequence[_Size | None]) -> _PartSum:
    known = [size for size in sizes if size is not None and size.value is not None]
    if known:
        total = replace(_sum_sizes(known), value=float(sum(size.value or 0.0
                                                           for size in known)))
    else:
        models = sorted({model for size in sizes if size is not None
                         for model in size.unpriced_models})
        total = _Size(None, unpriced_models=tuple(models), reason=NO_COUNTED_RUN)
    no_turn = sum(run.state == NO_TURN for run in runs)
    counted = sum(run.is_counted for run in runs)
    return _PartSum(part=part, size=total, counted=counted,
                    uncounted=len(runs) - counted - no_turn, no_turn=no_turn)


def group_usage_points(group: str, *, opened_at: float | None = None,
                       now: float | None = None,
                       env: Mapping[str, str] | None = None) -> GroupUsagePoints | None:
    """What one opening of `group` used, by part and as a whole, on every window of
    every account (`group_sums`, in points): the opening at `opened_at`, or the newest
    one. None when the group has no such opening. Reads the stores as they stand."""
    results = _group_usage_results(group, latest_only=True, opened_at=opened_at,
                                   now=now, env=env)
    return results[0] if results else None


def _group_usage_results(group: str, *, latest_only: bool = False,
                         opened_at: float | None = None, now: float | None = None,
                         env: Mapping[str, str] | None = None) -> tuple[GroupUsagePoints, ...]:
    """Read the selected openings and their runs in a single readings-store snapshot."""
    at = _clock() if now is None else float(now)
    table = _table(env)
    conn = readings.open_store(env)
    try:
        conn.execute("BEGIN")
        found = groups.openings_of(conn, group.strip())
        if opened_at is not None:
            found = tuple(item for item in found if item.opened_at == float(opened_at))
        if not found:
            return ()
        sums = tuple(group_sums(conn, item, table=table)
                     for item in (found[-1:] if latest_only else found))
    finally:
        conn.close()
    frames = _rate_frames(None, at, env, table)
    return tuple(_shown_group(item, frames) for item in sums)


def _shown_group(sums: GroupSums, frames: Sequence[_Frame]) -> GroupUsagePoints:
    frames = steady_frames(frames)
    bounded = bool(sums.whole.uncounted or sums.opening.missing_runs or sums.expired_runs)

    def shown(item: _PartSum) -> GroupPartPoints:
        share = None
        if (item.part is not None and not bounded and item.size.value is not None
                and sums.whole.size.value):
            share = item.size.value / sums.whole.size.value
        return GroupPartPoints(
            part=item.part, counted_runs=item.counted, uncounted_runs=item.uncounted,
            no_turn_runs=item.no_turn,
            is_lower_bound=bool(item.uncounted or sums.expired_runs)
            or (item.part is None and bounded),
            share=share, costs=_window_costs(frames, item.size, local=True))

    return GroupUsagePoints(
        opening=sums.opening, whole=shown(sums.whole),
        parts=tuple(shown(item) for item in sums.parts), runs=sums.runs,
        is_complete=sums.is_complete, reasons=sums.reasons,
        unpriced_models=tuple(sorted({model for run in sums.runs
                                      for model in run.unpriced_models})))


# --- steady rates --------------------------------------------------------------------

#: An account window whose conservative rate is more than this many times its
#: optimistic one has no steady rate, and a figure on it is not shown.
STEADY_SPREAD = 3.0
NOT_STEADY = "rate not steady yet"


def is_steady(rate: _Rate) -> bool:
    """Whether a window's conservative rate is at most `STEADY_SPREAD` times its
    optimistic one."""
    return rate.conservative <= STEADY_SPREAD * rate.optimistic


def steady_frames(frames: Sequence[_Frame]) -> list[_Frame]:
    """`frames` with each window whose rate is not steady given no rate, and
    `NOT_STEADY` as the reason, so no figure on it is shown."""
    out = []
    for frame in frames:
        windows = tuple(
            item if item.rate is None or is_steady(item.rate)
            else replace(item, rate=None, calibration=replace(
                item.calibration, reasons=(NOT_STEADY, *item.calibration.reasons)))
            for item in frame.windows)
        out.append(replace(frame, windows=windows))
    return out


@dataclass(frozen=True, slots=True)
class WeekRate:
    """One account's weekly window and its typical rate, never shown, or None with the
    reason (`NOT_STEADY` where it is not steady)."""

    usage_account: str
    account_name: str
    typical: float | None
    reason: str | None = None


def week_rates(*, now: float | None = None,
               env: Mapping[str, str] | None = None) -> dict[str, WeekRate]:
    """Each account whose weekly window has a rate, by id: its typical rate when it is
    steady, else none and `NOT_STEADY`. An account whose weekly window has no rate yet
    is left out. Reads the stores as they stand."""
    at = _clock() if now is None else float(now)
    found: dict[str, WeekRate] = {}
    for frame in _rate_frames(None, at, env, _table(env)):
        for item in frame.windows:
            if (item.plan_window.minutes != window_names.SEVEN_DAY or item.rate is None
                    or frame.account.id in found):
                continue
            steady = is_steady(item.rate)
            found[frame.account.id] = WeekRate(
                usage_account=frame.account.id, account_name=frame.account.name,
                typical=item.rate.typical if steady else None,
                reason=None if steady else NOT_STEADY)
    return found


# --- a floor of usage points left ----------------------------------------------------

#: A window's states under a floor: the job leaves the floor or more, leaves less, can't
#: be told, or has no rate the readings ever gave, so the floor doesn't apply.
FITS, SHORT, POINTS_UNKNOWN, NO_RATE = "fits", "short", "unknown", "no-rate"
_RATE_STATES = frozenset({"collecting", "changed"})


@dataclass(frozen=True, kw_only=True, slots=True)
class FloorWindow:
    """One plan window of an account under a floor of usage points left after a job.

    `state` is `fits`, `short`, `unknown` or `no-rate`. `usage_points_left` is measured,
    from a current reading, with 100 left when Claude reports no window. `predicted` is
    the job's predicted share: the high size of the work label's profile for the entry
    harness at the window's conservative rate, an estimate and local-only.
    `after` is `usage_points_left` less `predicted`. Each value
    is None where it can't be told. `rate_age_s` is how old the rate is when it is the
    window's last known one, None for the current rate. `reason` explains an absent
    Claude window, an unknown result or a missing rate. `clears` names what clears an
    unknown window, and `unpriced_models` names the profile's models with no price."""

    window: str
    limit_id: str
    window_minutes: int
    state: str
    floor: float
    usage_points_left: ProvenancedNumber
    predicted: ProvenancedNumber
    after: ProvenancedNumber
    rate_age_s: float | None = None
    reason: str | None = None
    clears: str | None = None
    unpriced_models: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {"window": self.window, "limit_id": self.limit_id,
                "window_minutes": self.window_minutes, "state": self.state,
                "floor": self.floor,
                "usage_points_left": self.usage_points_left.as_dict(),
                "predicted": self.predicted.as_dict(), "after": self.after.as_dict(),
                "rate_age_s": self.rate_age_s, "reason": self.reason,
                "clears": self.clears, "unpriced_models": list(self.unpriced_models)}


def floor_windows(usage_account: str, *, harness: str, work: str | None, floor: float,
                  rows: Sequence[Any], now: float, max_age_s: float,
                  env: Mapping[str, str] | None = None,
                  ) -> tuple[list[FloorWindow], str | None]:
    """Each plan window of `usage_account` under `floor`, for one job of `work` run by
    `harness`, and why the floor applies to none of them (None when it may).

    `rows` are the account's limits rows as `limits()` gives them. The order per window
    decides: no rate ever known (the current one, else the last known one inside the
    plan epoch from the kept readings) is `no-rate`, and neither the reading nor the
    profile is asked. A current answer where Claude names no window counts as 0% used.
    Otherwise a reading that is not fresh is `unknown`. A profile that is missing,
    holds a job on a model with no price or a job with no recorded tokens is `unknown`;
    else `short` when what is left less the predicted share is under `floor`, and `fits`
    otherwise. Only the profile of `harness` is read, never another harness's."""
    settings = _settings(env)
    table = _table(env)
    _check_index(env)
    account = accounts.by_id(usage_account, settings, env=env)
    days = float(settings["limits.history_days"])
    readings_conn = readings.open_store(env)
    readings_conn.row_factory = sqlite3.Row
    try:
        known = _stored_windows(readings_conn, [account], now, days)
        frame = _frames([account], readings_conn, now, env, table, known)[0]
        if frame.reason is not None:
            return [], f"{account.harness} has {frame.reason}, so no rate was ever known"
        rates = {}
        for item in frame.windows:
            rate, age = item.rate, None
            if rate is None and item.calibration.state in _RATE_STATES:
                rate, age = _last_known_rate(account, item.plan_window, readings_conn,
                                             frame.epoch_id, now=now, days=days, env=env,
                                             table=table)
            rates[item.plan_window] = (rate, age)
        profile = None
        if work is not None and any(rate is not None for rate, _ in rates.values()):
            found, _ = work_profiles(readings_conn, now=now, work=work, table=table)
            profile = next((item for item in found if item.harness == harness), None)
    finally:
        readings_conn.close()
    by_window = {(row.limit_id, _known_int(row.window_minutes)): row for row in rows}
    out = []
    for item in frame.windows:
        plan_window = item.plan_window
        rate, age = rates[plan_window]
        row = by_window.get((plan_window.id, plan_window.minutes))
        out.append(_floor_window(
            plan_window, item.calibration, rate, age, row, profile, account=account,
            harness=harness, work=work, floor=floor, max_age_s=max_age_s))
    return out, None


def _floor_window(plan_window: accounts.PlanWindow, calibration: Calibration,
                  rate: _Rate | None, age: float | None, row: Any,
                  profile: WorkProfile | None, *, account: accounts.UsageAccount,
                  harness: str, work: str | None, floor: float,
                  max_age_s: float) -> FloorWindow:
    unknown = _measured(None)
    common = {"window": plan_window.name, "limit_id": plan_window.id,
              "window_minutes": plan_window.minutes, "floor": floor}
    if rate is None:
        return FloorWindow(state=NO_RATE, usage_points_left=unknown, predicted=unknown,
                           after=unknown, reason=f"no rate was ever known "
                           f"({calibration.reason})", **common)
    age_s = _known_number(None if row is None else row.age_s)
    recent = row is not None and age_s is not None and age_s <= max_age_s
    absent = recent and row.state == "reset" and row.reason == claude_limits.NO_WINDOW
    used = _known_number(row.used_percent) if recent and row.state == "fresh" else None
    if absent:
        used = 0.0
    left = _measured(None if used is None else max(0.0, 100.0 - used))
    common.update(usage_points_left=left, rate_age_s=age)
    if used is None:
        return FloorWindow(state=POINTS_UNKNOWN, predicted=unknown, after=unknown,
                           reason="the reading is stale or missing",
                           clears="a reading that names this window clears it",
                           **common)
    if profile is None or (profile.high is None and not profile.unpriced_models
                           and not profile.no_token_jobs):
        label = "a job with no work label" if work is None else work
        return FloorWindow(
            state=POINTS_UNKNOWN, predicted=unknown, after=unknown,
            reason=f"{harness} has no profile for {label}: it ended no such job in the "
                   f"last {PROFILE_DAYS} days",
            clears="one ended job clears it, from an entry with no floor or with "
                   "when_usage_points_unknown = go", **common)
    if profile.unpriced_models:
        return FloorWindow(
            state=POINTS_UNKNOWN, predicted=unknown, after=unknown,
            reason=f"{harness}'s {profile.work} profile: {profile.reason}",
            clears=f"to clear it, {PRICE_FIX}", unpriced_models=profile.unpriced_models,
            **common)
    if profile.high is None:
        clears = None if profile.clear_at is None else (
            f"it clears on {times.day(profile.clear_at)}, when the last such job leaves "
            "the profile")
        return FloorWindow(
            state=POINTS_UNKNOWN, predicted=unknown, after=unknown,
            reason=f"{harness}'s {profile.work} profile: {profile.reason}",
            clears=clears, **common)
    predicted = _convert(profile.high, rate, local=True).conservative
    after_value = None if predicted.value is None or left.value is None else (
        left.value - predicted.value)
    after = ProvenancedNumber(value=after_value,
                              provenance_labels=predicted.provenance_labels,
                              uncertainty=predicted.uncertainty,
                              absent_classes=predicted.absent_classes)
    state = SHORT if after_value is not None and after_value < floor else FITS
    return FloorWindow(state=state, predicted=predicted, after=after,
                       reason=claude_limits.NO_WINDOW if absent else None, **common)


def shown_points(value: float) -> str:
    """Usage points in text: one decimal, and `under 0.1` for a value above zero that
    rounds to 0.0, so that it isn't read as nothing."""
    text = f"{value:.1f}"
    return "under 0.1" if value > 0 and text == "0.0" else text


# --- small helpers --------------------------------------------------------------------

def _known_int(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number >= 0 else None


def _known_number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _window_name(minutes: int) -> str:
    return window_names.LABELS.get(minutes, f"{minutes}m")


def _settings(env: Mapping[str, str] | None) -> Any:
    from .settings import current

    return current(env)


def _check_index(env: Mapping[str, str] | None) -> None:
    """Refuse an index at another version than this usage's, naming the fix; no index
    is no refusal."""
    from . import store

    path = store.index_path(env)
    if not path.exists():
        return
    conn = store.connect(env=env, create=False)
    try:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
    finally:
        conn.close()
    if version == store.INDEX_VERSION:
        return
    import moxi.store

    if version > store.INDEX_VERSION:
        raise moxi.store.StoreTooNew(str(path), version, store.INDEX_VERSION)
    from . import access

    raise ValueError(f"the token index is at version {version}; " + access.wording(
        "moxi usage index", env=env,
        run=f"run `moxi usage index` to bring it to {store.INDEX_VERSION}",
        person=f"the user brings it to {store.INDEX_VERSION} with moxi usage "
               "index at their own terminal"))


def _table(env: Mapping[str, str] | None) -> Any:
    from . import models

    return models.table(env)


__all__ = [
    "Calibration",
    "FloorWindow",
    "GroupPartPoints",
    "GroupRun",
    "GroupSums",
    "GroupUsagePoints",
    "JobUsagePoints",
    "NOT_STEADY",
    "PointBounds",
    "ProfileCost",
    "ProvenancedNumber",
    "UsageAccountPoints",
    "UsagePointJobs",
    "UsagePointProfile",
    "UsagePoints",
    "UsageWindowPoints",
    "WeekRate",
    "WindowCost",
    "WorkProfile",
    "floor_windows",
    "group_sums",
    "group_usage_points",
    "is_steady",
    "job_usage_points",
    "shown_points",
    "steady_frames",
    "usage_point_jobs",
    "usage_points",
    "week_rates",
    "work_profiles",
]
