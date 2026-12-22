"""Comparable usage points, account calibration, burn, and recent job profiles.

One usage point is bundle v1: 1,000 fresh-input tokens, 10,000 cache-read
tokens, 800 cache-write tokens, and 200 output tokens.  Each reported class is
one quarter of a point at its bundle quantity.  Missing classes stay missing;
they are never replaced by zero.

The planner reads the account-aware token index and limits store as they stand.
It changes neither job observations nor provider readings.
"""

from __future__ import annotations

import hashlib
import json
import math
import sqlite3
import statistics
import time
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any, ClassVar

from . import accounts, readings, spend

BUNDLE_VERSION = 1
BUNDLE_QUANTITIES: Mapping[str, int] = {
    "cache_read": 10_000,
    "cache_write": 800,
    "fresh_input": 1_000,
    "output": 200,
}
TOKEN_CLASSES = ("fresh_input", "cache_read", "cache_write", "output")
_BUNDLE_DOCUMENT = {
    "quantities": {name: BUNDLE_QUANTITIES[name] for name in TOKEN_CLASSES},
    "version": BUNDLE_VERSION,
}
BUNDLE_FINGERPRINT = hashlib.sha256(
    json.dumps(_BUNDLE_DOCUMENT, sort_keys=True, separators=(",", ":")).encode()
).hexdigest()

PROVENANCE_LABELS = frozenset({"configured", "estimate", "local-only", "measured"})
MIN_INTERVALS = 5
MIN_QUANTA = 3.0
MODEL_BLIND = "model-blind"
#: Provider counters with a documented unit and period. No current harness exposes one.
_PROVIDER_COUNTER_PERIODS: Mapping[tuple[str, str], str] = {}


def _as_labels(values: Iterable[str]) -> tuple[str, ...]:
    labels = tuple(sorted(set(values)))
    if not labels or any(label not in PROVENANCE_LABELS for label in labels):
        raise ValueError("provenance_labels must use measured, configured, estimate or local-only")
    if "measured" in labels and len(labels) != 1:
        raise ValueError("measured is exclusive")
    return labels


@dataclass(frozen=True, kw_only=True, slots=True)
class ProvenancedNumber:
    """One derived number and the evidence boundary that qualifies it."""

    value: float | None
    provenance_labels: tuple[str, ...]
    uncertainty: tuple[str, ...] = ()
    absent_classes: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "provenance_labels", _as_labels(self.provenance_labels))
        object.__setattr__(self, "uncertainty", tuple(sorted(set(self.uncertainty))))
        absent = tuple(sorted(set(self.absent_classes)))
        if any(name not in TOKEN_CLASSES for name in absent):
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
class NormalizedTokenVector:
    """The four conversion classes, with ``None`` for a class not reported."""

    fresh_input: int | None = None
    cache_read: int | None = None
    cache_write: int | None = None
    output: int | None = None
    contract_errors: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        for name in TOKEN_CLASSES:
            value = getattr(self, name)
            if value is not None and (isinstance(value, bool) or not isinstance(value, int)
                                      or value < 0):
                raise ValueError(f"{name} must be a nonnegative whole number or None")
        object.__setattr__(self, "contract_errors",
                           tuple(sorted(set(self.contract_errors))))

    @classmethod
    def from_request(cls, request: Any, harness: str) -> NormalizedTokenVector:
        """Normalize one sessions request by the reader identities in the module doc."""
        inclusive = _known_int(_field(request, "input_tokens", "input", "inclusive_input"))
        cache_read = _known_int(_field(request, "cache_read_input_tokens", "cache_read"))
        cache_write = _known_int(
            _field(request, "cache_creation_input_tokens", "cache_write"))
        output = _known_int(_field(request, "output_tokens", "output"))
        errors: list[str] = []
        fresh: int | None = None
        if harness == "antigravity":
            if inclusive is not None:
                fresh = inclusive if cache_read is None else inclusive - cache_read
        elif inclusive is not None and cache_read is not None and cache_write is not None:
            fresh = inclusive - cache_read - cache_write
        if fresh is not None and fresh < 0:
            errors.append("contract-error")
            fresh = None
        return cls(fresh_input=fresh, cache_read=cache_read, cache_write=cache_write,
                   output=output, contract_errors=tuple(errors))

    @property
    def absent_classes(self) -> tuple[str, ...]:
        return tuple(name for name in TOKEN_CLASSES if getattr(self, name) is None)

    def as_dict(self) -> dict[str, Any]:
        out = {name: getattr(self, name) for name in TOKEN_CLASSES
               if getattr(self, name) is not None}
        if self.absent_classes:
            out["unknown"] = list(self.absent_classes)
        if self.contract_errors:
            out["contract_errors"] = list(self.contract_errors)
        return out


@dataclass(frozen=True, kw_only=True, slots=True)
class JobUsagePoints:
    """One row or closed job sum in the common unit."""

    points: ProvenancedNumber
    bundle_version: int = BUNDLE_VERSION
    bundle_fingerprint: str = BUNDLE_FINGERPRINT
    rows: int = 1

    def as_dict(self) -> dict[str, Any]:
        return {"usage_points": self.points.as_dict(), "rows": self.rows,
                "bundle_version": self.bundle_version,
                "bundle_fingerprint": self.bundle_fingerprint}


def job_usage_points(*, tokens: NormalizedTokenVector,
                     env: Mapping[str, str] | None = None) -> JobUsagePoints:
    """Convert one normalized token row to bundle-v1 usage points."""
    del env
    if not isinstance(tokens, NormalizedTokenVector):
        raise TypeError("tokens must be a NormalizedTokenVector")
    known = [name for name in TOKEN_CLASSES if getattr(tokens, name) is not None]
    absent = tokens.absent_classes
    value = None if not known else sum(
        getattr(tokens, name) / BUNDLE_QUANTITIES[name] / 4 for name in known)
    return JobUsagePoints(points=ProvenancedNumber(
        value=value,
        provenance_labels=("estimate",) if absent else ("measured",),
        absent_classes=absent,
        uncertainty=tokens.contract_errors,
    ))


@dataclass(frozen=True, kw_only=True, slots=True)
class UsagePointProfile:
    """Recent past job costs for one work label."""

    work: str
    typical: ProvenancedNumber
    low: ProvenancedNumber
    high: ProvenancedNumber
    jobs: int

    def as_dict(self) -> dict[str, Any]:
        return {"work": self.work, "typical": self.typical.as_dict(),
                "low": self.low.as_dict(), "high": self.high.as_dict(),
                "jobs": self.jobs}


@dataclass(frozen=True, kw_only=True, slots=True)
class UsagePointJobs:
    """Recent job-cost profiles under one immutable bundle."""

    since: float
    profiles: tuple[UsagePointProfile, ...]
    observations: tuple[Mapping[str, Any], ...] = ()
    bundle_version: int = BUNDLE_VERSION
    bundle_fingerprint: str = BUNDLE_FINGERPRINT

    def as_dict(self) -> dict[str, Any]:
        return {"since": self.since, "profiles": [item.as_dict() for item in self.profiles],
                "observations": list(self.observations),
                "bundle_version": self.bundle_version,
                "bundle_fingerprint": self.bundle_fingerprint}


@dataclass(frozen=True, kw_only=True, slots=True)
class Calibration:
    """The evidence and fitted point capacity of one account window."""

    state: str
    method: str | None
    intervals: int
    partial_intervals: int
    percent_delta: float
    span_s: float | None
    usage_points_per_percent: ProvenancedNumber
    conservative: ProvenancedNumber
    optimistic: ProvenancedNumber
    class_percent_per_token: Mapping[str, ProvenancedNumber] = field(default_factory=dict)
    class_tokens_per_percent: Mapping[str, ProvenancedNumber] = field(default_factory=dict)
    reasons: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {
            "state": self.state, "method": self.method, "intervals": self.intervals,
            "partial_intervals": self.partial_intervals,
            "percent_delta": self.percent_delta, "span_s": self.span_s,
            "usage_points_per_percent": self.usage_points_per_percent.as_dict(),
            "conservative": self.conservative.as_dict(),
            "optimistic": self.optimistic.as_dict(),
            "class_percent_per_token": {
                name: value.as_dict() for name, value in self.class_percent_per_token.items()
            },
            "class_tokens_per_percent": {
                name: value.as_dict() for name, value in self.class_tokens_per_percent.items()
            },
            "reasons": list(self.reasons),
        }


@dataclass(frozen=True, kw_only=True, slots=True)
class UsageWindowPoints:
    """One plan window's provider evidence and common-unit planner values."""

    limit_id: str
    name: str
    window_minutes: int
    used_percent: float | None
    resets_at: float | None
    reading_age_s: float | None
    provider_percent_per_hour: ProvenancedNumber
    calibration: Calibration
    capacity: ProvenancedNumber
    capacity_conservative: ProvenancedNumber
    capacity_optimistic: ProvenancedNumber
    usage_points_left: ProvenancedNumber
    usage_points_left_conservative: ProvenancedNumber
    usage_points_left_optimistic: ProvenancedNumber
    burn_per_hour: ProvenancedNumber
    fills_at: ProvenancedNumber
    fill_reason: str

    def as_dict(self) -> dict[str, Any]:
        out = {
            "limit_id": self.limit_id, "name": self.name,
            "window_minutes": self.window_minutes,
            "used_percent": self.used_percent, "resets_at": self.resets_at,
            "reading_age_s": self.reading_age_s,
            "provider_percent_per_hour": self.provider_percent_per_hour.as_dict(),
            "calibration": self.calibration.as_dict(), "capacity": self.capacity.as_dict(),
            "capacity_conservative": self.capacity_conservative.as_dict(),
            "capacity_optimistic": self.capacity_optimistic.as_dict(),
            "usage_points_left": self.usage_points_left.as_dict(),
            "usage_points_left_conservative": self.usage_points_left_conservative.as_dict(),
            "usage_points_left_optimistic": self.usage_points_left_optimistic.as_dict(),
            "burn_per_hour": self.burn_per_hour.as_dict(),
            "fills_at": self.fills_at.as_dict(), "fill_reason": self.fill_reason,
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
    """Every common-unit window and the binding scalar of one usage account."""

    id: str
    name: str
    harness: str
    plan: Mapping[str, Any] | None
    plan_epoch_id: int | None
    windows: tuple[UsageWindowPoints, ...]
    usage_points_left: ProvenancedNumber
    deciding_window: str | None

    def as_dict(self) -> dict[str, Any]:
        return {"id": self.id, "name": self.name, "harness": self.harness,
                "plan": self.plan, "plan_epoch_id": self.plan_epoch_id,
                "windows": [window.as_dict() for window in self.windows],
                "usage_points_left": self.usage_points_left.as_dict(),
                "deciding_window": self.deciding_window}


@dataclass(frozen=True, kw_only=True, slots=True)
class UsagePoints:
    """The planner tables for every selected usage account."""

    now: float
    accounts: tuple[UsageAccountPoints, ...]
    bundle_version: int = BUNDLE_VERSION
    bundle_fingerprint: str = BUNDLE_FINGERPRINT
    notes: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {"now": self.now, "accounts": [item.as_dict() for item in self.accounts],
                "bundle_version": self.bundle_version,
                "bundle_fingerprint": self.bundle_fingerprint,
                "notes": list(self.notes)}


@dataclass(frozen=True, slots=True)
class _Sum:
    value: float | None
    absent: tuple[str, ...]
    vectors: int
    classes: Mapping[str, int]


@dataclass(frozen=True, slots=True)
class _Interval:
    start: float
    end: float
    percent_delta: float
    percent_quantum: float
    total: _Sum
    consistent: bool


def usage_point_jobs(*, work: str | None = None, since: float | None = None,
                     env: Mapping[str, str] | None = None) -> UsagePointJobs:
    """Profile completed queued jobs by work label, without an index pass."""
    cutoff = time.time() - 30 * readings.DAY if since is None else float(since)
    conn = readings.open_store(env)
    try:
        args: list[Any] = [cutoff]
        where = "j.kind = 'run' AND j.ended_at IS NOT NULL AND j.ended_at >= ?"
        if work is not None:
            where += " AND j.work = ?"
            args.append(work)
        rows = conn.execute(
            "SELECT j.run_id, j.work, j.harness, t.inclusive_input, t.fresh_input, "
            "t.cache_read, t.cache_write, t.output, j.usage_account_id, j.model, "
            "j.started_at, j.ended_at, t.source_request_key, t.source_generation, "
            "t.requested_at, t.model, t.service_tier, t.speed FROM usage_jobs j "
            "LEFT JOIN usage_job_tokens t ON t.run_id = j.run_id WHERE " + where +
            " ORDER BY j.work, j.run_id, t.requested_at, t.source_request_key", args
        ).fetchall()
    finally:
        conn.close()
    grouped: dict[tuple[str, str, str], list[NormalizedTokenVector]] = {}
    job_facts: dict[tuple[str, str, str], tuple[Any, ...]] = {}
    sources: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    for row in rows:
        key = (row[0], row[1] or "unknown", row[2])
        job_facts[key] = row[8:12]
        if row[3] is not None or any(value is not None for value in row[4:8]):
            vector = _stored_vector(row, 2)
            grouped.setdefault(key, []).append(vector)
            sources.setdefault(key, []).append({
                "source_request_key": row[12],
                "source_generation": row[13],
                "requested_at": row[14],
                "model": row[15],
                "service_tier": row[16],
                "speed": row[17],
                "tokens": vector.as_dict(),
                "usage_points": job_usage_points(tokens=vector).points.as_dict(),
            })
        else:
            grouped.setdefault(key, [])
            sources.setdefault(key, [])
    by_work: dict[str, list[_Sum]] = {}
    observations = []
    for key, vectors in grouped.items():
        run_id, label, harness = key
        summed = _sum_vectors(vectors, closed=True)
        labels = ("estimate",) if summed.absent else ("measured",)
        job_points = ProvenancedNumber(
            value=summed.value, provenance_labels=labels, absent_classes=summed.absent)
        usage_account_id, job_model, started_at, ended_at = job_facts[key]
        observations.append({
            "run_id": run_id,
            "work": label,
            "usage_account_id": usage_account_id,
            "harness": harness,
            "model": job_model,
            "started_at": started_at,
            "ended_at": ended_at,
            "usage_points": job_points.as_dict(),
            "source_observations": sources[key],
            "bundle_version": BUNDLE_VERSION,
            "bundle_fingerprint": BUNDLE_FINGERPRINT,
        })
        if summed.value is not None:
            by_work.setdefault(label, []).append(summed)
    profiles = []
    for label, sums in sorted(by_work.items()):
        known = sorted(item.value for item in sums if item.value is not None)
        absent = tuple(sorted({name for item in sums for name in item.absent}))
        labels = ("estimate", "local-only") if absent else ("local-only",)
        typical = statistics.median(known) if known else None
        profiles.append(UsagePointProfile(
            work=label,
            typical=ProvenancedNumber(value=typical, provenance_labels=labels,
                                       absent_classes=absent),
            low=ProvenancedNumber(value=known[0] if known else None,
                                   provenance_labels=labels, absent_classes=absent),
            high=ProvenancedNumber(value=known[-1] if known else None,
                                    provenance_labels=labels, absent_classes=absent),
            jobs=len(sums),
        ))
    return UsagePointJobs(since=cutoff, profiles=tuple(profiles),
                          observations=tuple(observations))


def usage_points(*, usage_account: str | None = None, harness: str | None = None,
                 window: str | None = None, fresh: bool = True, pull: bool = True,
                 now: float | None = None,
                 env: Mapping[str, str] | None = None) -> UsagePoints:
    """Read comparable account capacities, headroom, burn, and calibration evidence."""
    at = time.time() if now is None else float(now)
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
            elif (account.harness in limits.CHOSEN_LENGTH
                  and _known_number(row.used_percent) is not None):
                lengthless.add(account.id)
        if account.id in lengthless:
            notes.append(f"{account.name}: a window was read with no length, so it can't be "
                         "valued and what the account has left is unknown")
    index_conn = _index_conn(env)
    readings_conn = readings.open_store(env)
    readings_conn.row_factory = sqlite3.Row
    try:
        out = tuple(_account_points(account, limit_rows, index_conn, readings_conn,
                                    settings, at, window, env,
                                    lengthless=account.id in lengthless)
                    for account in selected)
    finally:
        if index_conn is not None:
            index_conn.close()
        readings_conn.close()
    return UsagePoints(now=at, accounts=out, notes=tuple(dict.fromkeys(notes)))


def _account_points(account: accounts.UsageAccount, limit_rows: Mapping[tuple[str, str, int], Any],
                    index_conn: sqlite3.Connection | None,
                    readings_conn: sqlite3.Connection,
                    settings: Any, now: float, wanted_window: str | None,
                    env: Mapping[str, str] | None, *, lengthless: bool = False,
                    ) -> UsageAccountPoints:
    epoch = readings_conn.execute(
        "SELECT * FROM account_plan_epochs WHERE usage_account_id = ? AND ended_at IS NULL "
        "ORDER BY started_at DESC LIMIT 1", (account.id,)).fetchone()
    epoch_id = None if epoch is None else int(epoch["id"])
    plan = account.plan
    if (plan is None or not plan.complete) and epoch is not None and not bool(epoch["mismatch"]):
        stored_plan = _epoch_plan(epoch)
        if stored_plan is not None:
            plan = stored_plan
    effective_account = account if plan is account.plan else replace(account, plan=plan)
    plan_windows = () if plan is None else plan.windows
    if not plan_windows:
        keys = sorted((key for key in limit_rows if key[0] == account.id),
                      key=lambda key: (key[2], key[1]))
        plan_windows = tuple(accounts.PlanWindow(limit_id, _window_name(minutes), minutes)
                             for _, limit_id, minutes in keys)
    burn = _burn(effective_account, index_conn, now, float(settings["points.burn_hours"]))
    windows: list[UsageWindowPoints] = []
    for plan_window in plan_windows:
        row = limit_rows.get((account.id, plan_window.id, plan_window.minutes))
        calibration = _calibrate(effective_account, plan_window, index_conn, readings_conn,
                                 epoch_id, epoch, now)
        counter_key = (account.harness, plan_window.unit or "")
        if (plan_window.allowance is not None
                and plan_window.unit != "usage_point"
                and counter_key not in _PROVIDER_COUNTER_PERIODS
                and row is None
                and calibration.state != "ready"):
            calibration = replace(
                calibration, state="unsupported-counter",
                reasons=(f"no documented {account.harness} provider counter for "
                         f"unit {plan_window.unit!r}",))
        age_s = _known_number(None if row is None else row.age_s)
        row_is_fresh = (row is not None and row.state == "fresh" and age_s is not None
                        and age_s <= float(settings["limits.max_age_s"]))
        used = _known_number(row.used_percent) if row_is_fresh else None
        reset = _known_number(row.resets_at) if row_is_fresh else None
        if reset is None and plan_window.unit == "usage_point":
            reset = _allowance_reset(plan_window, now)
        provider_pace = _provider_pace(
            effective_account, plan_window, row_is_fresh=row_is_fresh, now=now, env=env)
        headroom = None if used is None else max(0.0, 100.0 - used)
        capacity = _scaled(calibration.usage_points_per_percent, 100.0,
                           uncertainty=(MODEL_BLIND,))
        capacity_conservative = _scaled(calibration.conservative, 100.0,
                                        uncertainty=(MODEL_BLIND,))
        capacity_optimistic = _scaled(calibration.optimistic, 100.0,
                                      uncertainty=(MODEL_BLIND,))
        left = _scaled(calibration.usage_points_per_percent, headroom,
                       uncertainty=(MODEL_BLIND,))
        left_conservative = _scaled(calibration.conservative, headroom,
                                    uncertainty=(MODEL_BLIND,))
        left_optimistic = _scaled(calibration.optimistic, headroom,
                                  uncertainty=(MODEL_BLIND,))
        if (left.value is None and plan_window.allowance is not None
                and plan_window.unit == "usage_point"):
            allowance = ProvenancedNumber(value=plan_window.allowance,
                                           provenance_labels=("configured",),
                                           uncertainty=(MODEL_BLIND,))
            capacity = capacity_conservative = capacity_optimistic = allowance
            used_points = _flow_since_reset(effective_account, plan_window, index_conn, now)
            if used_points.value is not None:
                labels = tuple(sorted(set(allowance.provenance_labels)
                                      | set(used_points.provenance_labels)))
                left = ProvenancedNumber(
                    value=max(0.0, allowance.value - used_points.value),
                    provenance_labels=labels, uncertainty=(MODEL_BLIND,),
                    absent_classes=used_points.absent_classes)
                left_conservative = left_optimistic = left
        fill, fill_reason = _fill(left, burn, reset, now)
        windows.append(UsageWindowPoints(
            limit_id=plan_window.id, name=plan_window.name,
            window_minutes=plan_window.minutes, used_percent=used, resets_at=reset,
            reading_age_s=age_s, provider_percent_per_hour=provider_pace,
            calibration=calibration, capacity=capacity,
            capacity_conservative=capacity_conservative,
            capacity_optimistic=capacity_optimistic,
            usage_points_left=left,
            usage_points_left_conservative=left_conservative,
            usage_points_left_optimistic=left_optimistic,
            burn_per_hour=burn, fills_at=fill, fill_reason=fill_reason,
        ))
    known_left = [(item.usage_points_left_conservative.value, item)
                  for item in windows if item.usage_points_left_conservative.value is not None]
    applicable_unknown = any(item.usage_points_left_conservative.value is None
                             for item in windows)
    if not windows or applicable_unknown or lengthless:
        scalar = ProvenancedNumber(value=None, provenance_labels=("estimate", "local-only"),
                                    uncertainty=(MODEL_BLIND,),
                                    absent_classes=tuple(sorted({name for item in windows
                                                                 for name in item.usage_points_left_conservative.absent_classes})))
        deciding = None
    else:
        _, chosen = min(known_left, key=lambda pair: pair[0])
        scalar = chosen.usage_points_left_conservative
        deciding = chosen.name
    shown_windows = tuple(
        item for item in windows
        if wanted_window is None or wanted_window in (item.name, f"{item.window_minutes}m"))
    return UsageAccountPoints(
        id=account.id, name=account.name, harness=account.harness,
        plan=None if plan is None else plan.as_dict(), plan_epoch_id=epoch_id,
        windows=shown_windows, usage_points_left=scalar, deciding_window=deciding)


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


def _allowance_reset(window: accounts.PlanWindow, now: float) -> float | None:
    if window.reset_anchor is None:
        return None
    duration_s = window.minutes * 60.0
    cycles = math.floor((now - float(window.reset_anchor)) / duration_s)
    start = float(window.reset_anchor) + cycles * duration_s
    return start + duration_s


def _fill(left: ProvenancedNumber, burn: ProvenancedNumber,
          resets_at: float | None, now: float) -> tuple[ProvenancedNumber, str]:
    labels = set(left.provenance_labels) | set(burn.provenance_labels) | {
        "estimate", "local-only"}
    labels.discard("measured")
    absent = tuple(sorted(set(left.absent_classes) | set(burn.absent_classes)))
    common = {"provenance_labels": tuple(sorted(labels)),
              "uncertainty": (MODEL_BLIND,), "absent_classes": absent}
    if left.value is None:
        return ProvenancedNumber(value=None, **common), "usage points left are unknown"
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


def _epoch_plan(epoch: Any) -> accounts.Plan | None:
    """The effective plan facts stored with an active plan epoch."""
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
        windows.append(accounts.PlanWindow(
            limit_id, name, minutes, _known_number(raw.get("allowance")), raw.get("unit"),
            raw.get("period"), _known_number(raw.get("reset_anchor"))))
    tier = epoch["tier"]
    provider_plan_id = epoch["provider_plan_id"]
    source = epoch["source"]
    return accounts.Plan(
        tier if isinstance(tier, str) else None, tuple(windows),
        provider_plan_id if isinstance(provider_plan_id, str) else None,
        source if isinstance(source, str) else "detected",
        _known_number(epoch["observed_at"]))


def _calibrate(account: accounts.UsageAccount, window: accounts.PlanWindow,
               index_conn: sqlite3.Connection | None, readings_conn: sqlite3.Connection,
               epoch_id: int | None, epoch: Any, now: float) -> Calibration:
    labels = ("estimate", "local-only")
    unknown = ProvenancedNumber(value=None, provenance_labels=labels,
                                uncertainty=(MODEL_BLIND,))
    if account.plan is None or not account.plan.complete:
        return Calibration(state="incomplete-plan", method=None, intervals=0,
                           partial_intervals=0, percent_delta=0, span_s=None,
                           usage_points_per_percent=unknown, conservative=unknown,
                           optimistic=unknown, reasons=("plan is incomplete",))
    if epoch is not None and bool(epoch["mismatch"]):
        return Calibration(state="plan-mismatch", method=None, intervals=0,
                           partial_intervals=0, percent_delta=0, span_s=None,
                           usage_points_per_percent=unknown, conservative=unknown,
                           optimistic=unknown, reasons=("configured and detected plans disagree",))
    stored = readings_conn.execute(
        "SELECT * FROM readings WHERE usage_account_id = ? AND harness = ? "
        "AND limit_id = ? AND window_minutes = ? AND used_percent IS NOT NULL "
        "AND observed_at >= ? "
        "ORDER BY observed_at, id",
        (account.id, account.harness, window.id, window.minutes,
         now - 2 * readings.DAY)).fetchall()
    intervals: list[_Interval] = []
    for start, end in _calibration_pairs(stored, window.minutes):
        if epoch_id is not None and end["plan_epoch_id"] != epoch_id:
            continue
        total, consistent = _index_sum(index_conn, account, float(start["observed_at"]),
                                       float(end["observed_at"]))
        intervals.append(_Interval(float(start["observed_at"]), float(end["observed_at"]),
                                   float(end["used_percent"] - start["used_percent"]),
                                   _pair_quantum(start, end), total, consistent))
    complete = [item for item in intervals if item.consistent and item.total.value is not None]
    partial = len(intervals) - len(complete)
    movement = sum(item.percent_delta for item in complete)
    absent = tuple(sorted({name for item in complete for name in item.total.absent}))
    unknown = ProvenancedNumber(value=None, provenance_labels=labels,
                                uncertainty=(MODEL_BLIND,), absent_classes=absent)
    span = None if not complete else max(item.end for item in complete) - min(
        item.start for item in complete)
    enough = len(complete) >= MIN_INTERVALS and movement >= MIN_QUANTA
    if not enough or not any(item.total.value for item in complete):
        reasons = ("no climb holds a request this index has read",) if enough else (
            f"needs {MIN_INTERVALS} class-consistent intervals and "
            f"{MIN_QUANTA:g} percentage points of movement",)
        return Calibration(state="collecting", method=None, intervals=len(complete),
                           partial_intervals=partial, percent_delta=movement, span_s=span,
                           usage_points_per_percent=unknown, conservative=unknown,
                           optimistic=unknown, reasons=reasons)
    if _rate_changed(complete):
        return Calibration(
            state="changed", method=None, intervals=len(complete),
            partial_intervals=partial, percent_delta=movement, span_s=span,
            usage_points_per_percent=unknown, conservative=unknown,
            optimistic=unknown,
            reasons=("the newest three intervals do not overlap the active rate",))
    method, typical, class_coefficients = _fit_intervals(complete)
    # A climb with no local flow shows that something else spent the plan, not that a
    # point costs nothing. It lowers the pooled rate and gives no ratio of its own.
    pooled = (sum(item.total.value for item in complete)
              / (movement + sum(item.percent_quantum for item in complete)))
    conservative_ratios = [pooled, *(
        item.total.value / (item.percent_delta + item.percent_quantum)
        for item in complete
        if item.total.value and item.percent_delta > 0
    )]
    optimistic_ratios = [
        item.total.value / max(item.percent_quantum,
                               item.percent_delta - item.percent_quantum)
        for item in complete
        if item.total.value is not None and item.percent_delta > 0
    ]
    common = {"provenance_labels": labels, "uncertainty": (MODEL_BLIND,),
              "absent_classes": absent}
    class_percent_per_token = {
        name: ProvenancedNumber(value=value, **common)
        for name, value in class_coefficients.items()
    }
    class_tokens_per_percent = {
        name: ProvenancedNumber(value=None if value <= 0 else 1.0 / value, **common)
        for name, value in class_coefficients.items()
    }
    return Calibration(
        state="ready", method=method, intervals=len(complete), partial_intervals=partial,
        percent_delta=movement, span_s=span,
        usage_points_per_percent=ProvenancedNumber(value=typical, **common),
        conservative=ProvenancedNumber(value=min(conservative_ratios), **common),
        optimistic=ProvenancedNumber(value=max(optimistic_ratios), **common),
        class_percent_per_token=class_percent_per_token,
        class_tokens_per_percent=class_tokens_per_percent,
        reasons=())


def _rate_changed(intervals: Sequence[_Interval]) -> bool:
    """Whether three new complete intervals sit outside the prior usable rate bounds."""
    if len(intervals) < MIN_INTERVALS + 3:
        return False
    active = intervals[:-3]
    newest = intervals[-3:]
    if len(active) < MIN_INTERVALS or sum(item.percent_delta for item in active) < MIN_QUANTA:
        return False
    active_ratios = [item.total.value / item.percent_delta for item in active
                     if item.total.value is not None and item.percent_delta > 0]
    newest_ratios = [item.total.value / item.percent_delta for item in newest
                     if item.total.value is not None and item.percent_delta > 0]
    if len(active_ratios) != len(active) or len(newest_ratios) != len(newest):
        return False
    return (max(newest_ratios) < min(active_ratios)
            or min(newest_ratios) > max(active_ratios))


def _fit_intervals(intervals: Sequence[_Interval]) -> tuple[str, float, Mapping[str, float]]:
    present = [name for name in TOKEN_CLASSES
               if any(item.total.classes.get(name, 0) for item in intervals)]
    matrix = [[float(item.total.classes.get(name, 0)) for name in present]
              for item in intervals]
    target = [item.percent_delta for item in intervals]
    coefficients = _least_squares(matrix, target)
    if coefficients is not None and all(value >= 0 for value in coefficients):
        totals = {name: sum(item.total.classes.get(name, 0) for item in intervals)
                  for name in present}
        token_total = sum(totals.values())
        if token_total > 0:
            points_per_token = sum(
                totals[name] / token_total / BUNDLE_QUANTITIES[name] / 4
                for name in present)
            percent_per_token = sum(
                coefficients[pos] * totals[name] / token_total
                for pos, name in enumerate(present))
            if percent_per_token > 0:
                return ("class-fit", points_per_token / percent_per_token,
                        dict(zip(present, coefficients, strict=True)))
    points = [float(item.total.value) for item in intervals if item.total.value is not None]
    movement = sum(target)
    if movement <= 0:
        typical = statistics.median(
            item.total.value / item.percent_delta for item in intervals
            if item.total.value is not None and item.percent_delta > 0)
    else:
        typical = sum(points) / movement
    return "single-rate", typical, {}


def _least_squares(matrix: Sequence[Sequence[float]], target: Sequence[float],
                   ) -> list[float] | None:
    if not matrix or not matrix[0]:
        return None
    width = len(matrix[0])
    norms = [math.sqrt(sum(row[col] * row[col] for row in matrix))
             for col in range(width)]
    if any(norm <= 0 for norm in norms):
        return None
    scaled = [[row[col] / norms[col] for col in range(width)] for row in matrix]
    normal = [[sum(row[i] * row[j] for row in scaled) for j in range(width)]
              for i in range(width)]
    values = [sum(row[i] * target[pos] for pos, row in enumerate(scaled))
              for i in range(width)]
    for col in range(width):
        pivot = max(range(col, width), key=lambda row: abs(normal[row][col]))
        if abs(normal[pivot][col]) <= 1e-10:
            return None
        normal[col], normal[pivot] = normal[pivot], normal[col]
        values[col], values[pivot] = values[pivot], values[col]
        scale = normal[col][col]
        normal[col] = [value / scale for value in normal[col]]
        values[col] /= scale
        for row in range(width):
            if row == col:
                continue
            factor = normal[row][col]
            normal[row] = [normal[row][j] - factor * normal[col][j]
                           for j in range(width)]
            values[row] -= factor * values[col]
    return [value / norms[pos] for pos, value in enumerate(values)]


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


def _index_sum(conn: sqlite3.Connection | None, account: accounts.UsageAccount,
               start: float, end: float) -> tuple[_Sum, bool]:
    if conn is None:
        return _Sum(None, tuple(sorted(TOKEN_CLASSES)), 0,
                    dict.fromkeys(TOKEN_CLASSES, 0)), False
    rows = conn.execute(
        "SELECT c.harness, c.input, c.cache_read, c.cache_write, c.output "
        "FROM claimed c WHERE c.usage_account_id = ? AND c.ts >= ? AND c.ts < ? "
        "ORDER BY c.ts, c.file_id, c.key", (account.id, start, end)).fetchall()
    vectors = [_index_vector(row) for row in rows]
    total = _sum_vectors(vectors, closed=False)
    consistent = all(
        all(getattr(vector, name) is not None for vector in vectors)
        or all(getattr(vector, name) is None for vector in vectors)
        for name in TOKEN_CLASSES)
    return total, consistent


def _burn(account: accounts.UsageAccount, conn: sqlite3.Connection | None, now: float,
          hours: float) -> ProvenancedNumber:
    total, _ = _index_sum(conn, account, now - hours * 3600, now)
    labels = ("estimate", "local-only") if total.absent else ("local-only",)
    return ProvenancedNumber(value=None if total.value is None else total.value / hours,
                              provenance_labels=labels,
                              absent_classes=total.absent)


def _flow_since_reset(account: accounts.UsageAccount, window: accounts.PlanWindow,
                      conn: sqlite3.Connection | None, now: float) -> ProvenancedNumber:
    labels = ("configured", "estimate", "local-only")
    if window.reset_anchor is None:
        return ProvenancedNumber(value=None, provenance_labels=labels,
                                  uncertainty=(MODEL_BLIND,))
    duration = window.minutes * 60
    cycles = math.floor((now - float(window.reset_anchor)) / duration)
    start = float(window.reset_anchor) + cycles * duration
    total, _ = _index_sum(conn, account, start, now)
    flow_labels = ("estimate", "local-only") if total.absent else ("local-only",)
    return ProvenancedNumber(value=total.value, provenance_labels=flow_labels,
                              absent_classes=total.absent)


def _sum_vectors(vectors: Sequence[NormalizedTokenVector], *, closed: bool) -> _Sum:
    classes = {name: sum(getattr(vector, name) or 0 for vector in vectors
                         if getattr(vector, name) is not None)
               for name in TOKEN_CLASSES}
    absent = (tuple(sorted(TOKEN_CLASSES)) if closed and not vectors else
              tuple(sorted({name for vector in vectors for name in vector.absent_classes})))
    values = [job_usage_points(tokens=vector).points.value for vector in vectors]
    known = [value for value in values if value is not None]
    value = sum(known) if known else (0.0 if not closed and not vectors else None)
    return _Sum(value, absent, len(vectors), classes)


def _stored_vector(row: Any, harness_position: int) -> NormalizedTokenVector:
    harness = row[harness_position]
    start = harness_position + 1
    inclusive, fresh, cache_read, cache_write, output = row[start:start + 5]
    if harness == "antigravity":
        fresh = inclusive if cache_read is None else (
            None if inclusive is None else inclusive - cache_read)
    elif fresh is None and all(value is not None
                               for value in (inclusive, cache_read, cache_write)):
        fresh = inclusive - cache_read - cache_write
    errors = ()
    if fresh is not None and fresh < 0:
        fresh, errors = None, ("contract-error",)
    return NormalizedTokenVector(fresh_input=fresh, cache_read=cache_read,
                                 cache_write=cache_write, output=output,
                                 contract_errors=errors)


def _index_vector(row: Any) -> NormalizedTokenVector:
    return NormalizedTokenVector.from_request(
        {"input": row[1], "cache_read": row[2], "cache_write": row[3],
         "output": row[4]}, row[0])


def _scaled(source: ProvenancedNumber, factor: float | None, *,
            uncertainty: tuple[str, ...] = ()) -> ProvenancedNumber:
    value = None if source.value is None or factor is None else source.value * factor
    return ProvenancedNumber(value=value, provenance_labels=source.provenance_labels,
                              uncertainty=tuple(set(source.uncertainty) | set(uncertainty)),
                              absent_classes=source.absent_classes)


def _field(value: Any, *names: str) -> Any:
    for name in names:
        if isinstance(value, Mapping) and name in value:
            return value[name]
        if hasattr(value, name):
            return getattr(value, name)
    return None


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
    if minutes == 300:
        return "5h"
    if minutes == 10_080:
        return "7d"
    return f"{minutes}m"


def _settings(env: Mapping[str, str] | None) -> Any:
    from .settings import current

    return current(env)


def _index_conn(env: Mapping[str, str] | None) -> sqlite3.Connection | None:
    from . import store

    path = store.index_path(env)
    if path.exists():
        conn = store.connect(env=env, create=False)
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        if version != store.INDEX_VERSION:
            conn.close()
            import moxi.store

            if version > store.INDEX_VERSION:
                raise moxi.store.StoreTooNew(str(path), version, store.INDEX_VERSION)
            from . import access

            raise ValueError(f"the token index is at version {version}; " + access.wording(
                "moxi usage index", env=env,
                run=f"run `moxi usage index` to bring it to {store.INDEX_VERSION}",
                person=f"the user brings it to {store.INDEX_VERSION} with moxi usage "
                       "index at their own terminal"))
        return conn
    return None


__all__ = [
    "BUNDLE_FINGERPRINT",
    "BUNDLE_QUANTITIES",
    "BUNDLE_VERSION",
    "Calibration",
    "JobUsagePoints",
    "NormalizedTokenVector",
    "ProvenancedNumber",
    "TOKEN_CLASSES",
    "UsageAccountPoints",
    "UsagePointJobs",
    "UsagePointProfile",
    "UsagePoints",
    "UsageWindowPoints",
    "job_usage_points",
    "usage_point_jobs",
    "usage_points",
]
