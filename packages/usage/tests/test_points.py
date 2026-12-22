"""Usage points: a point is one percent of one account's window, and a job's cost is the
cost tracker's price of its requests times the window's percent per price.

Every account, label, model and figure here is made up. The model table is the small one
below (`priced`), so no test leans on a real model's price."""

from __future__ import annotations

import json
import statistics
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from conftest import doc, write_config
from moxi import modules
from moxi import times
from moxi.config import ConfigError
from moxi_usage import (accounts, api, cli, cost, models, module, points, readings,
                        reports, spend, store)
from moxi_usage import windows as window_names
from moxi_usage.settings import Override

#: 2027-01-15 08:00 UTC: every time below is written out from it.
T = 1_800_000_000.0
DAY = 86_400.0
MODELS = {
    "example-model-a": {"input": 1.0, "output": 5.0, "cache_read": 0.1,
                        "cache_write_5m": 1.25, "cache_write_1h": 2.0,
                        "provider": "exampleco"},
    "example-model-b": {"input": 3.0, "output": 15.0, "cache_read": 0.3,
                        "cache_write_5m": 3.75, "cache_write_1h": 6.0,
                        "provider": "exampleco"},
    "example-model-w": {"input": 2.0, "output": 8.0, "cache_read": 0.2,
                        "provider": "writesco"},
}
#: A provider whose cache writes bill as input.
DEFAULTS = {"writesco": {"cache_write_5m": 1.0, "cache_write_1h": 1.0}}
UNPRICED = "example-model-unpriced"
#: One request of example-model-a: 1,000 fresh input, 10,000 cache reads, 800 5-minute
#: writes and 200 output tokens, $0.001 each, so $0.004 in all.
UNIT = {"input": 11_800, "cache_read": 10_000, "cache_write": 800, "cache_write_1h": 0,
        "output": 200}
UNIT_PRICE = 0.004
#: What no key of points' JSON may hold or be: a weighted size, a rate, the old bundle,
#: a dollar figure, a price or a capacity.
FORBIDDEN_PARTS = ("size", "rate", "bundle", "dollar", "capacity", "per_percent",
                   "per_token", "weight")
FORBIDDEN_KEYS = {"cost", "price", "prices", "terms"}


def forbidden(key):
    return key in FORBIDDEN_KEYS or any(part in key for part in FORBIDDEN_PARTS)


def table(*overrides) -> models.Table:
    return models.Table(doc(MODELS, defaults=DEFAULTS), overrides=overrides)


@pytest.fixture(autouse=True)
def priced(monkeypatch):
    """The model table points reads: the made-up one above, which a test may swap."""
    current = {"table": table()}
    monkeypatch.setattr(points, "_table", lambda env=None: current["table"])
    return current


@pytest.fixture
def clock(monkeypatch):
    """The time a read with no `now` takes, which a test sets."""
    found = {"now": T}
    monkeypatch.setattr(points, "_clock", lambda: found["now"])
    return found


def account_row(ident, harness, *, name=None, home="default", windows=(("5h", 300),),
                limit_id=None, tier="Team"):
    limit_id = limit_id or window_names.MAIN_LIMIT.get(harness, "plan")
    shown = ", ".join(f'{{ id = "{limit_id}", name = "{label}", minutes = {minutes} }}'
                      for label, minutes in windows)
    plan = f'plan = {{ tier = "{tier}", windows = [{shown}] }}\n' if windows else ""
    return (f'[[usage_account]]\nid = "{ident}"\nname = "{name or ident.title()}"\n'
            f'harness = "{harness}"\nhome = "{home}"\n{plan}')


def config(*rows):
    write_config("".join(rows))


def epoch_of(ident):
    account = accounts.by_id(ident)
    conn = readings.open_store()
    try:
        epoch_id, mismatch = readings.sync_plan_epoch(conn, account, observed_at=T - DAY)
        conn.commit()
    finally:
        conn.close()
    assert epoch_id is not None and not mismatch
    return epoch_id


def seed_readings(ident, percents, *, start, step=100.0, limit_id=None, minutes=300,
                  reset=None, source="rollout", epoch_id=None):
    """One reading per percent, `step` seconds apart from `start`, all of one period."""
    account = accounts.by_id(ident)
    limit_id = limit_id or window_names.MAIN_LIMIT[account.harness]
    epoch_id = epoch_of(ident) if epoch_id is None else epoch_id
    conn = readings.open_store()
    try:
        for position, percent in enumerate(percents):
            conn.execute(
                "INSERT INTO readings (harness, limit_id, window_minutes, slot, "
                "used_percent, resets_at, observed_at, source, source_root, "
                "usage_account_id, plan_epoch_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (account.harness, limit_id, minutes, "primary", percent,
                 T + 4 * 3600 if reset is None else reset, start + position * step, source,
                 account.source_root, account.id, epoch_id))
        conn.commit()
    finally:
        conn.close()
    return [start + position * step for position in range(len(percents))]


_FILES = {"count": 0}


def seed_flow(ident, requests):
    """Index rows of one account, in a file of their own: each request a mapping of `ts`,
    `model`, the token columns (None where unknown), and `provider`, `service_tier` and
    `speed` where given."""
    account = accounts.by_id(ident)
    _FILES["count"] += 1
    conn = store.open_index()
    try:
        file_id = conn.execute(
            "INSERT INTO files (lane, harness, path, part, rank, kind, first_ts, size, "
            "read_at, source_root, usage_account_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (account.harness, account.harness, f"flow-{_FILES['count']}", "", 0, "main",
             T, 1, T, account.source_root, account.id)).lastrowid
        for position, request in enumerate(requests, start=1):
            counts = {name: request.get(name) for name in cost.TOKEN_CLASSES}
            unknown = ",".join(name for name, value in counts.items() if value is None)
            conn.execute(
                "INSERT INTO requests (file_id, key, seq, ts, model, provider, input, "
                "cache_read, cache_write, cache_write_1h, output, service_tier, speed, "
                "sidechain, synthetic, unknown, won) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, ?, 1)",
                (file_id, _FILES["count"] * 10_000 + position, position, request["ts"],
                 request.get("model", "example-model-a"), request.get("provider"),
                 counts["input"], counts["cache_read"], counts["cache_write"],
                 counts["cache_write_1h"], counts["output"], request.get("service_tier"),
                 request.get("speed"), unknown or None))
        conn.commit()
    finally:
        conn.close()


def unit(ts, *, scale=1, model="example-model-a", **changes):
    return {"ts": ts, "model": model, **{k: v * scale for k, v in UNIT.items()}, **changes}


def ready_account(ident="work", harness="codex", *, deltas=(3,) * 5, flow=(1,) * 5,
                  start=None, rows=None, windows=(("5h", 300),), reset=None, extra=(),
                  model="example-model-a"):
    """An account with climbs of `deltas` points and `flow` units of example-model-a in
    each; returns the time just after its last reading."""
    config(account_row(ident, harness, windows=windows), *extra)
    start = T - 3_600 if start is None else start
    percents = [0.0]
    for delta in deltas:
        percents.append(percents[-1] + delta)
    times_read = seed_readings(ident, percents, start=start, reset=reset,
                               minutes=windows[0][1])
    requests = []
    for position, amount in enumerate(flow):
        if amount:
            requests.append(unit(times_read[position] + 50, scale=amount, model=model))
    seed_flow(ident, rows if rows is not None else requests)
    return times_read[-1] + 50


def window_of(result, ident="work", name="5h"):
    account = next(item for item in result.accounts if item.id == ident)
    return next(item for item in account.windows if item.name == name)


def job_rows(*requests):
    return [{"requested_at": request.get("ts", T), "model": request.get("model"),
             "provider": request.get("provider"), "service_tier": request.get("service_tier"),
             "speed": request.get("speed"),
             **{name: request.get(name) for name in cost.TOKEN_CLASSES}}
            for request in requests]


def cost_on(result, ident="work", name="5h"):
    return next(item for item in result.costs
                if item.usage_account == ident and item.window == name)


def walk_keys(value, path=""):
    if isinstance(value, dict):
        for key, item in value.items():
            yield f"{path}.{key}", key
            yield from walk_keys(item, f"{path}.{key}")
    elif isinstance(value, list):
        for item in value:
            yield from walk_keys(item, path)


def add_run(run_id, *, work="check", harness="codex", account="work", started=None,
            ended=None, outcome="done", telemetry="complete", tokens=(), model="m"):
    """One queued run and its stored token rows, each a mapping of the stored columns."""
    started = T - 2 * 3600 if started is None else started
    conn = readings.open_store()
    try:
        conn.execute(
            "INSERT INTO usage_jobs (run_id, kind, usage_account_id, harness, "
            "source_root_key, started_at, ended_at, outcome, work, model, session_state, "
            "telemetry_state) VALUES (?, 'run', ?, ?, 'root', ?, ?, ?, ?, ?, 'matched', ?)",
            (run_id, account, harness, started, ended, outcome, work, model, telemetry))
        for position, row in enumerate(tokens):
            conn.execute(
                "INSERT INTO usage_job_tokens (run_id, source_request_key, "
                "source_generation, requested_at, model, service_tier, speed, "
                "inclusive_input, fresh_input, cache_read, cache_write, cache_write_1h, "
                "output, completeness, provenance) "
                "VALUES (?, ?, 'g', ?, ?, ?, ?, ?, NULL, ?, ?, ?, ?, ?, '{}')",
                (run_id, f"k{position}", row.get("ts", started + 1), row.get("model"),
                 row.get("service_tier"), row.get("speed"), row.get("input"),
                 row.get("cache_read"), row.get("cache_write"), row.get("cache_write_1h"),
                 row.get("output"), row.get("completeness", "complete")))
        conn.commit()
    finally:
        conn.close()


def stored(scale=1, model="example-model-a", **changes):
    return {"model": model, **{k: v * scale for k, v in UNIT.items()}, **changes}


# --- the ruler ------------------------------------------------------------------------

def test_a_jobs_an_intervals_a_burns_and_a_profiles_figure_are_the_trackers_price_times_the_rate(
        clock):
    now = ready_account()
    clock["now"] = now
    # five climbs of 3 points over five units of $0.004: 15 / 0.02 percent per dollar
    per_price = 15 / (5 * UNIT_PRICE)
    rows = job_rows(unit(now - 10), unit(now - 5, scale=2))
    priced = sum(group.priced.cost for group in cost.price_records(rows, table()))
    assert priced == pytest.approx(3 * UNIT_PRICE)
    job = points.job_usage_points(rows=rows, now=now)
    assert cost_on(job).points.typical.value == pytest.approx(priced * per_price)
    result = points.usage_points(fresh=False, pull=False, now=now)
    window = window_of(result)
    assert window.calibration.state == "ready"
    burn_hours = 24
    flow = reports.account_sums("work", [(now - burn_hours * 3600, now)], table=table())
    assert window.burn_per_hour.value == pytest.approx(
        flow[0]["cost"] / burn_hours * per_price)
    add_run("one", ended=now - 100, tokens=[stored(), stored(scale=2)])
    profile = points.usage_point_jobs().profiles[0]
    one = next(item for item in profile.costs if item.window == "5h")
    assert one.typical.typical.value == pytest.approx(priced * per_price)


def test_two_models_with_one_token_vector_cost_differently():
    now = ready_account()
    same = dict(UNIT)
    a = points.job_usage_points(rows=job_rows({"model": "example-model-a", **same}), now=now)
    b = points.job_usage_points(rows=job_rows({"model": "example-model-b", **same}), now=now)
    assert cost_on(b).points.typical.value == pytest.approx(
        3 * cost_on(a).points.typical.value)


def test_one_jobs_rows_cost_differently_on_two_accounts():
    config(account_row("work", "codex", home="~/acct/work"),
           account_row("home", "codex", home="~/acct/home"))
    for ident, delta in (("work", 3), ("home", 6)):
        percents = [delta * step for step in range(6)]
        times_read = seed_readings(ident, percents, start=T - 3_600)
        seed_flow(ident, [unit(at + 50) for at in times_read[:-1]])
    job = points.job_usage_points(rows=job_rows(unit(T)), now=T - 3_600 + 550)
    assert cost_on(job, "home").points.typical.value == pytest.approx(
        2 * cost_on(job, "work").points.typical.value)
    assert cost_on(job, "work").points.typical.value == pytest.approx(3.0)


# --- used and left --------------------------------------------------------------------

def test_a_fresh_window_shows_used_and_left_while_the_rate_collects_and_a_stale_one_does_not():
    config(account_row("work", "codex"))
    seed_readings("work", [0, 3, 12.5], start=T - 300)
    result = points.usage_points(fresh=False, pull=False, now=T)
    window = window_of(result)
    assert window.calibration.state == "collecting"
    assert window.usage_points_used.value == 12.5
    assert window.usage_points_used.provenance_labels == ("measured",)
    for bound in (window.usage_points_left, window.usage_points_left_conservative,
                  window.usage_points_left_optimistic):
        assert bound.value == 87.5 and bound.provenance_labels == ("measured",)
    assert window.burn_per_hour.value is None and window.fills_at.value is None
    stale = window_of(points.usage_points(fresh=False, pull=False, now=T + 5_000))
    assert stale.usage_points_used.value is None and stale.usage_points_left.value is None


def test_left_is_never_below_zero():
    config(account_row("work", "codex"))
    seed_readings("work", [99, 104], start=T - 200)
    window = window_of(points.usage_points(fresh=False, pull=False, now=T))
    assert window.usage_points_used.value == 104
    assert window.usage_points_left.value == 0


# --- the fit --------------------------------------------------------------------------

def test_concurrent_jobs_are_counted_once_through_the_accounts_flow(clock):
    config(account_row("work", "codex"))
    times_read = seed_readings("work", [3 * step for step in range(6)], start=T - 3_600)
    # two jobs at once in every climb, each in its own session file
    seed_flow("work", [unit(at + 50) for at in times_read[:-1]])
    seed_flow("work", [unit(at + 60) for at in times_read[:-1]])
    now = times_read[-1] + 50
    job = points.job_usage_points(rows=job_rows(unit(now)), now=now)
    # each climb of 3 points held two equal jobs: one of them is 1.5 points
    assert cost_on(job).points.typical.value == pytest.approx(1.5)


def test_a_partial_and_an_unpriced_interval_are_counted_and_left_out():
    config(account_row("work", "codex"))
    times_read = seed_readings("work", [3 * step for step in range(8)], start=T - 3_600)
    flow = [unit(at + 50) for at in times_read[:5]]
    flow.append(unit(times_read[5] + 50, output=None))
    flow.append(unit(times_read[6] + 50, model=UNPRICED))
    seed_flow("work", flow)
    now = times_read[-1] + 50
    calibration = window_of(points.usage_points(fresh=False, pull=False, now=now)).calibration
    assert calibration.state == "ready"
    assert (calibration.intervals, calibration.partial_intervals) == (5, 2)
    assert calibration.unpriced_models == (UNPRICED,)
    job = points.job_usage_points(rows=job_rows(unit(now)), now=now)
    assert cost_on(job).points.typical.value == pytest.approx(3.0)


def test_five_intervals_are_needed_and_one_short_collects():
    now = ready_account(deltas=(3,) * 4, flow=(1,) * 4)
    calibration = window_of(points.usage_points(fresh=False, pull=False, now=now)).calibration
    assert (calibration.state, calibration.intervals) == ("collecting", 4)
    assert "5 complete intervals" in calibration.reasons[0]
    now = ready_account("other", deltas=(3,) * 5)
    assert window_of(points.usage_points(
        fresh=False, pull=False, now=now), "other").calibration.state == "ready"


@pytest.mark.parametrize(("step", "state"), [(0.625, "ready"), (0.5, "collecting")])
def test_three_points_of_movement_are_needed(monkeypatch, step, state):
    # Climbs are 3 points or more today, so the movement test is reached with climbs of
    # one reading each.
    monkeypatch.setattr(spend, "climb_pairs",
                        lambda group: list(zip(group, group[1:], strict=False)))
    config(account_row("work", "codex"))
    times_read = seed_readings("work", [step * n for n in range(6)], start=T - 3_600)
    seed_flow("work", [unit(at + 50) for at in times_read[:-1]])
    calibration = window_of(points.usage_points(
        fresh=False, pull=False, now=times_read[-1] + 50)).calibration
    assert calibration.state == state
    assert calibration.quanta == pytest.approx(5 * step)


def test_the_bounds_and_their_order():
    now = ready_account()
    job = cost_on(points.job_usage_points(rows=job_rows(unit(now)), now=now)).points
    # typical 15 points over 5 units; conservative (15 + 5 quanta) / 5 and each climb's
    # (3 + 1) / 1; optimistic each climb's (3 - 1) / 1
    assert job.typical.value == pytest.approx(3.0)
    assert job.conservative.value == pytest.approx(4.0)
    assert job.optimistic.value == pytest.approx(2.0)


def test_a_climb_from_elsewhere_counts_only_through_the_pooled_rate():
    now = ready_account(deltas=(3,) * 6, flow=(1,) * 5 + (0,))
    job = cost_on(points.job_usage_points(rows=job_rows(unit(now)), now=now)).points
    assert job.typical.value == pytest.approx(18 / 5)
    assert job.conservative.value == pytest.approx(24 / 5)
    assert job.optimistic.value == pytest.approx(2.0)
    assert job.conservative.value >= job.typical.value >= job.optimistic.value


def test_climbs_from_elsewhere_alone_give_no_rate():
    now = ready_account(deltas=(3,) * 6, flow=(0,) * 6)
    window = window_of(points.usage_points(fresh=False, pull=False, now=now))
    assert (window.calibration.state, window.calibration.intervals) == ("collecting", 6)
    assert window.calibration.reasons == ("no climb holds a request this index has read",)
    assert window.burn_per_hour.value is None
    assert window.usage_points_left.value is not None


def test_three_new_climbs_that_dont_overlap_make_the_window_changed():
    now = ready_account(deltas=(3,) * 8, flow=(1, 1, 1, 1, 1, 10, 10, 10))
    window = window_of(points.usage_points(fresh=False, pull=False, now=now))
    assert window.calibration.state == "changed"
    assert window.burn_per_hour.value is None and window.fills_at.value is None
    assert window.usage_points_used.value == 24 and window.usage_points_left.value == 76
    job = cost_on(points.job_usage_points(rows=job_rows(unit(now)), now=now))
    assert job.points.typical.value is None and "newest three" in job.reason


def test_a_new_plan_epoch_starts_the_rate_again():
    now = ready_account()
    old_epoch = epoch_of("work")
    assert window_of(points.usage_points(
        fresh=False, pull=False, now=now)).calibration.state == "ready"
    config(account_row("work", "codex", tier="Bigger"))
    new_epoch = epoch_of("work")
    assert new_epoch != old_epoch
    seed_readings("work", [20, 23], start=now + 10, epoch_id=new_epoch)
    window = window_of(points.usage_points(fresh=False, pull=False, now=now + 200))
    assert window.calibration.state == "collecting"
    assert window.calibration.intervals == 1


def test_a_changed_model_table_refits_with_no_new_epoch(priced):
    now = ready_account()
    epoch = epoch_of("work")
    rows = job_rows(unit(now, model="example-model-b"))
    before = cost_on(points.job_usage_points(rows=rows, now=now)).points.typical
    # example-model-a, the account's flow, now costs twice as much: the rate halves, and
    # a job on example-model-b costs half as many points
    priced["table"] = table(Override(id="example-model-a", number=1, prices={
        "input": 2.0, "output": 10.0, "cache_read": 0.2, "cache_write_5m": 2.5,
        "cache_write_1h": 4.0}))
    after = cost_on(points.job_usage_points(rows=rows, now=now)).points.typical
    assert after.value == pytest.approx(before.value / 2)
    assert epoch_of("work") == epoch
    assert "configured" in after.provenance_labels
    assert "configured" not in before.provenance_labels


@pytest.mark.parametrize(("deltas", "flow", "state"), [
    ((3,) * 8, (1, 1, 1, 1, 1, 0, .1, .1), "changed"),     # one of the newest from elsewhere
    ((3,) * 8, (1, 1, 1, 1, 1, 0, 0, 0), "changed"),       # all three from elsewhere
    ((3,) * 8, (1, 1, 1, 1, 1, 0, 1, .1), "ready"),        # one still at the earlier rate
    ((3,) * 8, (1, 1, 1, 1, 1, 0, 10, 10), "ready"),       # on both sides
    ((3,) * 9, (1, 1, 0, 1, 1, 1, 10, 10, 10), "changed"),  # an earlier one from elsewhere
    ((3,) * 9, (1, 1, 0, 1, 1, 1, .85, .85, .85), "ready"),  # inside the pooled rate
    ((3,) * 8, (0,) * 5 + (1,) * 3, "ready"),              # no earlier rate to compare
])
def test_a_climb_from_elsewhere_doesnt_turn_the_changed_check_off(deltas, flow, state):
    flow = tuple(round(amount * 20) for amount in flow)    # whole tokens in every class
    now = ready_account(deltas=deltas, flow=flow)
    window = window_of(points.usage_points(fresh=False, pull=False, now=now))
    assert window.calibration.state == state
    assert window.usage_points_used.value == sum(deltas)


# --- a model with no price ------------------------------------------------------------

def test_a_job_on_an_unpriced_model_has_no_cost_until_a_price_is_added(priced):
    now = ready_account()
    rows = job_rows(unit(now), unit(now, model=UNPRICED))
    job = points.job_usage_points(rows=rows, now=now)
    assert job.unpriced_models == (UNPRICED,)
    assert all(item.points.typical.value is None and item.points.conservative.value is None
               for item in job.costs)
    assert UNPRICED in cost_on(job).reason
    priced["table"] = table(Override(id=UNPRICED, number=1,
                                     prices={"input": 1.0, "output": 5.0,
                                             "cache_read": 0.1, "cache_write_5m": 1.25}))
    known = points.job_usage_points(rows=rows, now=now)
    assert known.unpriced_models == ()
    assert cost_on(known).points.typical.value == pytest.approx(6.0)


def test_an_unpriced_group_with_no_tokens_changes_nothing():
    now = ready_account()
    rows = job_rows(unit(now), {"model": UNPRICED, "input": 0, "cache_read": 0,
                                "cache_write": 0, "cache_write_1h": 0, "output": 0})
    assert cost_on(points.job_usage_points(rows=rows, now=now)).points.typical.value == (
        pytest.approx(3.0))


def test_a_profile_with_an_unpriced_job_is_unknown_on_every_window_until_a_price(
        clock, priced):
    now = ready_account()
    clock["now"] = now
    add_run("one", ended=now - 100, tokens=[stored()])
    add_run("two", ended=now - 90, tokens=[stored(model=UNPRICED)])
    profile = points.usage_point_jobs().profiles[0]
    assert profile.jobs == 2 and profile.unpriced_jobs == 1
    assert profile.unpriced_models == (UNPRICED,)
    assert all(item.typical.typical.value is None and item.low.typical.value is None
               for item in profile.costs)
    assert profile.reason == f"1 job used {UNPRICED}, which has no price"
    notes = [line for line in cli.point_job_lines(points.usage_point_jobs())
             if line.startswith("note: ")]
    assert notes == [f"note: {UNPRICED} has no price, so a figure it meant is unknown; "
                     f"{points.PRICE_FIX}"]
    priced["table"] = table(Override(id=UNPRICED, number=1, prices={
        "input": 1.0, "output": 5.0, "cache_read": 0.1, "cache_write_5m": 1.25}))
    known = points.usage_point_jobs().profiles[0]
    one = next(item for item in known.costs if item.window == "5h")
    assert one.typical.typical.value == pytest.approx(3.0) and known.reason is None


def test_burn_with_unpriced_tokens_is_unknown_and_the_text_names_the_model_once(priced):
    now = ready_account()
    seed_flow("work", [unit(now - 1_000, model=UNPRICED), unit(now - 900, model=UNPRICED)])
    result = points.usage_points(fresh=False, pull=False, now=now)
    window = window_of(result)
    assert window.calibration.state == "ready"
    assert window.burn_per_hour.value is None and window.fills_at.value is None
    assert result.unpriced_models == (UNPRICED,)
    text = "\n".join(cli.point_lines(result))
    assert text.count(UNPRICED) == 1
    assert "moxi usage prices update" in text and "[[model]]" in text
    priced["table"] = table(Override(id=UNPRICED, number=1, prices={
        "input": 1.0, "output": 5.0, "cache_read": 0.1, "cache_write_5m": 1.25}))
    again = window_of(points.usage_points(fresh=False, pull=False, now=now))
    assert again.burn_per_hour.value is not None and again.fills_at.value is not None


def test_a_partial_job_is_an_estimate_naming_its_absent_classes():
    now = ready_account()
    job = cost_on(points.job_usage_points(rows=job_rows(unit(now, output=None)), now=now))
    typical = job.points.typical
    assert typical.absent_classes == ("output",)
    assert "estimate" in typical.provenance_labels
    # its reported classes are weighed: $0.003 of the $0.004
    assert typical.value == pytest.approx(3.0 * 3 / 4)


NOTHING = dict.fromkeys(cost.TOKEN_CLASSES)


@pytest.mark.parametrize("model", ["example-model-a", "example-model-w", UNPRICED])
def test_a_job_whose_rows_report_no_class_has_an_unknown_cost_never_zero(model):
    now = ready_account()
    silent = unit(now, model=model, **NOTHING)
    job = cost_on(points.job_usage_points(rows=job_rows(silent, silent), now=now))
    assert job.points.typical.value is None and job.points.conservative.value is None
    assert job.reason == points.NO_TOKENS
    # a class reported as 0 is a count, and beside a full row the job stays an estimate
    zero = {**silent, "model": "example-model-a", "output": 0}
    assert cost_on(points.job_usage_points(
        rows=job_rows(zero), now=now)).points.typical.value == 0
    both = cost_on(points.job_usage_points(rows=job_rows(
        unit(now), unit(now, **NOTHING)), now=now)).points.typical
    assert both.value == pytest.approx(3.0) and both.absent_classes == tuple(
        sorted(cost.TOKEN_CLASSES))


def test_a_run_whose_rows_report_no_class_has_no_recorded_tokens(clock):
    now = ready_account()
    clock["now"] = now
    add_run("ok", ended=now - 500, tokens=[stored()])
    add_run("silent", ended=now - 400, tokens=[stored(**NOTHING)])
    add_run("launch", ended=now - 300, outcome="launch-failed", tokens=[stored(**NOTHING)])
    result = points.usage_point_jobs()
    [profile] = result.profiles
    assert (profile.jobs, profile.no_token_jobs, profile.left_out_runs) == (2, 1, 1)
    assert profile.reason == "1 job has no recorded tokens"
    assert all(item.typical.typical.value is None for item in profile.costs)
    assert {run["run_id"]: len(run["source_observations"])
            for run in result.observations} == {"ok": 1, "silent": 1, "launch": 1}


def test_a_provider_rule_for_an_unknown_write_is_named_and_not_partial():
    now = ready_account()
    row = unit(now, model="example-model-w", cache_write=None, cache_write_1h=None)
    job = cost_on(points.job_usage_points(rows=job_rows(row), now=now)).points.typical
    assert job.absent_classes == ()
    assert job.uncertainty == (cost.rule_name("writesco"),)
    assert job.value is not None


# --- profiles -------------------------------------------------------------------------

def profiles_of(result):
    return {(item.work, item.harness): item for item in result.profiles}


def test_a_profile_is_one_label_on_one_harness_and_its_accounts_share_it(clock):
    config(account_row("work", "codex", home="~/acct/work"),
           account_row("home", "codex", home="~/acct/home"),
           account_row("claude", "claude"))
    clock["now"] = T
    add_run("a", account="work", ended=T - 300, tokens=[stored()])
    add_run("b", account="home", ended=T - 200, tokens=[stored(scale=3)])
    add_run("c", account="claude", harness="claude", ended=T - 100,
            tokens=[stored(model=UNPRICED)])
    found = profiles_of(points.usage_point_jobs())
    assert set(found) == {("check", "codex"), ("check", "claude")}
    codex = found["check", "codex"]
    assert codex.jobs == 2 and codex.reason is None
    assert found["check", "claude"].reason is not None
    # every account's windows are listed on each profile
    assert {"work", "home", "claude"} <= {item.usage_account for item in codex.costs}


def test_a_job_with_no_recorded_tokens_makes_the_profile_unknown_until_it_is_old(clock):
    now = ready_account()
    clock["now"] = now
    add_run("full", ended=now - 2 * DAY, tokens=[stored()])
    add_run("empty", ended=now - DAY, telemetry="empty")
    result = points.usage_point_jobs()
    profile = result.profiles[0]
    assert profile.no_token_jobs == 1
    assert profile.no_tokens_clear_at == now - DAY + 30 * DAY
    assert all(item.typical.typical.value is None for item in profile.costs)
    assert profile.reason == "1 job has no recorded tokens"
    text = "\n".join(cli.point_job_lines(result))
    assert (f"? (1 job has no recorded tokens; the last leaves on "
            f"{times.day(now + 29 * DAY)})") in text
    # once that job is over 30 days old it is out, and the profile is known
    clock["now"] = now + 29.5 * DAY
    add_run("fresh", started=now + 29 * DAY, ended=now + 29.4 * DAY, tokens=[stored()])
    later = points.usage_point_jobs().profiles[0]
    assert later.no_token_jobs == 0 and later.reason is None


def test_both_reasons_at_once(clock):
    now = ready_account()
    clock["now"] = now
    add_run("one", ended=now - 100, tokens=[stored(model=UNPRICED)])
    add_run("two", ended=now - 90, tokens=[stored(model=UNPRICED)])
    add_run("three", ended=now - 80)
    result = points.usage_point_jobs()
    profile = result.profiles[0]
    assert (profile.unpriced_jobs, profile.no_token_jobs) == (2, 1)
    line = cli.point_job_lines(result)[0]
    assert line.startswith("check on Codex, 3 jobs: ? (2 jobs used "
                           f"{UNPRICED}, which has no price; 1 job has no recorded tokens; "
                           "the last leaves on ")


def test_runs_that_started_no_turn_are_left_out_unless_a_model_wrote_tokens(clock):
    now = ready_account()
    clock["now"] = now
    add_run("ok", ended=now - 500, tokens=[stored()])
    add_run("launch", ended=now - 400, outcome="launch-failed")
    add_run("synthetic", ended=now - 300, outcome="synthetic-error",
            tokens=[stored(model="<synthetic>", scale=0)])
    add_run("came-back", ended=now - 200, outcome="launch-failed", tokens=[stored()])
    result = points.usage_point_jobs()
    profile = result.profiles[0]
    assert profile.jobs == 2 and profile.left_out_runs == 2 and profile.reason is None
    states = {item["run_id"]: item for item in result.observations}
    assert states["launch"]["state"] == "started no turn"
    assert not states["synthetic"]["in_profile"]
    assert states["came-back"]["in_profile"]


@pytest.mark.parametrize(("outcome", "telemetry"), [
    ("cut-off", "complete"), ("lost", "unavailable"), ("rate-limited", "complete"),
    ("done", "empty")])
def test_a_run_of_any_other_outcome_without_tokens_is_a_job(clock, outcome, telemetry):
    now = ready_account()
    clock["now"] = now
    add_run("ok", ended=now - 500, tokens=[stored()])
    add_run("other", ended=now - 400, outcome=outcome, telemetry=telemetry)
    profile = points.usage_point_jobs().profiles[0]
    assert profile.jobs == 2 and profile.no_token_jobs == 1
    assert all(item.typical.typical.value is None for item in profile.costs)


def test_a_job_with_only_stand_in_rows_has_no_recorded_tokens(clock):
    now = ready_account()
    clock["now"] = now
    add_run("stand-in", ended=now - 400, tokens=[stored(model="<synthetic>", scale=0)])
    assert points.usage_point_jobs().profiles[0].no_token_jobs == 1


def test_a_run_with_no_end_is_counted_beside_the_figures(clock, capsys):
    now = ready_account()
    clock["now"] = now
    add_run("ok", ended=now - 500, tokens=[stored()])
    add_run("going", started=now - 100, ended=None)
    result = points.usage_point_jobs()
    profile = result.profiles[0]
    assert profile.jobs == 1 and profile.no_end_runs == 1
    assert profile.as_dict()["no_end_runs"] == 1
    line = cli.point_job_lines(result)[0]
    assert line.startswith("check on Codex, 1 job: Work 5h typical 3.0 of 100 "
                           "(range 3.0-3.0)")
    assert line.endswith("; 1 run has no end recorded")


def test_a_label_with_runs_and_no_job_still_has_its_row(clock):
    now = ready_account()
    clock["now"] = now
    add_run("launch", work="lint", ended=now - 400, outcome="launch-failed")
    result = points.usage_point_jobs()
    profile = profiles_of(result)["lint", "codex"]
    assert profile.jobs == 0 and profile.reason == "no job: 1 run started no turn"
    assert cli.point_job_lines(result)[0] == (
        "lint on Codex, 0 jobs: ? (no job: 1 run started no turn)")


def test_since_sets_the_look_back_for_the_profile_the_runs_and_the_clearing_date(clock):
    now = ready_account()
    clock["now"] = now
    add_run("old", ended=now - 3 * DAY, tokens=[stored()])
    add_run("empty", ended=now - DAY)
    add_run("old-going", started=now - 3 * DAY, ended=None)
    profile = points.usage_point_jobs(since=now - 2 * DAY).profiles[0]
    assert profile.jobs == 1 and profile.no_end_runs == 0
    assert profile.no_tokens_clear_at == now - DAY + 2 * DAY
    whole = points.usage_point_jobs().profiles[0]
    assert whole.jobs == 2 and whole.no_end_runs == 1


def test_the_audit_log_keeps_every_run_with_classes_and_models_and_no_size(clock):
    now = ready_account()
    clock["now"] = now
    add_run("one", ended=now - 100, tokens=[stored(output=None, service_tier="priority")])
    add_run("launch", ended=now - 90, outcome="launch-failed")
    data = points.usage_point_jobs().as_dict()
    one = next(item for item in data["observations"] if item["run_id"] == "one")
    source = one["source_observations"][0]
    assert source["model"] == "example-model-a" and source["service_tier"] == "priority"
    assert source["tokens"]["unknown"] == ["output"]
    assert one["absent_classes"] == ["output"]
    assert any(item["run_id"] == "launch" for item in data["observations"])
    for path, key in walk_keys(data):
        assert not forbidden(key), path


# --- windows with no share ------------------------------------------------------------

AGY = ('[[usage_account]]\nid = "agy"\nname = "Agy"\nharness = "antigravity"\n'
       'home = "default"\nplan = { tier = "Pro", windows = ['
       '{ id = "gemini", name = "5h", minutes = 300 }, '
       '{ id = "gemini", name = "7d", minutes = 10080 }, '
       '{ id = "3p", name = "5h", minutes = 300 }, '
       '{ id = "3p", name = "7d", minutes = 10080 }] }\n')


def test_antigravity_groups_show_used_and_left_and_no_cost_while_another_account_fits():
    ready_account(start=T - 3_600, extra=(AGY,))
    now = T + 50
    for limit_id, percent in (("gemini", 20), ("3p", 45)):
        for minutes in (300, 10_080):
            seed_readings("agy", [percent - 5, percent], start=T - 100, limit_id=limit_id,
                          minutes=minutes, source="agy-usage")
    seed_flow("agy", [unit(T - 90, model="example-model-a"),
                      unit(T - 80, model="example-model-b"),
                      unit(T - 70, model="example-model-w")])
    result = points.usage_points(fresh=False, pull=False, now=now)
    agy = next(item for item in result.accounts if item.id == "agy")
    shown = {(item.limit_id, item.name): item for item in agy.windows}
    assert set(shown) == {("gemini", "5h"), ("gemini", "7d"), ("3p", "5h"), ("3p", "7d")}
    for (limit_id, _), window in shown.items():
        used = 20 if limit_id == "gemini" else 45
        assert window.usage_points_used.value == used
        assert window.usage_points_left.value == 100 - used
        assert window.calibration.state == "models-unnamed"
        assert window.burn_per_hour.value is None and window.fills_at.value is None
    assert agy.usage_points_left.value == 55
    job = points.job_usage_points(rows=job_rows(unit(now)), now=now)
    agy_costs = [item for item in job.costs if item.usage_account == "agy"]
    assert agy_costs and all(item.points.typical.value is None for item in agy_costs)
    assert all(item.reason == "Antigravity names no models for the group"
               for item in agy_costs)
    work = next(item for item in result.accounts if item.id == "work")
    assert work.windows[0].calibration.state == "ready"


def test_an_account_with_no_reader_has_nothing_known():
    now = ready_account(extra=(account_row("pi", "pi"),))
    result = points.usage_points(fresh=False, pull=False, now=now)
    pi = next(item for item in result.accounts if item.id == "pi")
    assert pi.reason == "no usage reader" and pi.windows == ()
    assert pi.usage_points_left.value is None
    job = points.job_usage_points(rows=job_rows(unit(now)), now=now)
    assert [(item.window, item.reason) for item in job.costs
            if item.usage_account == "pi"] == [(None, "no usage reader")]
    text = cli.point_lines(result)
    assert sum(line.startswith("Pi  ") and line.endswith("?  ?  ?  ?  no usage reader")
               for line in text) == 2


def test_a_window_the_plan_lacks_has_no_share_and_its_table_says_so():
    config(account_row("weekly", "codex", windows=(("7d", 10_080),)))
    seed_readings("weekly", [0, 30], start=T - 200, minutes=10_080)
    result = points.usage_points(fresh=False, pull=False, now=T)
    account = result.accounts[0]
    assert [item.name for item in account.windows] == ["7d"]
    assert account.usage_points_left.value == 70 and account.deciding_window == "7d"
    lines = cli.point_lines(result)
    five = lines[:lines.index("")]
    assert any(line.endswith("no such window") and line.startswith("Weekly") for line in five)


def test_a_reader_with_no_reading_and_no_plan_window_shows_why_in_its_tables():
    config(account_row("bare", "claude", windows=()))
    result = points.usage_points(fresh=False, pull=False, now=T)
    account = next(item for item in result.accounts if item.id == "bare")
    assert [item.name for item in account.windows] == ["5h", "7d"]
    assert all(item.calibration.reasons == ("no reading and no plan window",)
               for item in account.windows)
    bare = [line for line in cli.point_lines(result) if line.startswith("Bare  ")]
    assert len(bare) == 2
    assert all(line.endswith("no reading and no plan window") for line in bare)


def test_a_window_of_another_length_has_a_table_after_5h_and_7d():
    config(account_row("muse", "muse", windows=(("7d", 10_080), ("3h", 180))))
    seed_readings("muse", [0, 10], start=T - 200, minutes=180)
    lines = cli.point_lines(points.usage_points(fresh=False, pull=False, now=T))
    headings = [line for line in lines if line.endswith(" windows")]
    assert headings == ["5h windows", "7d windows", "180m windows"]


def test_no_index_leaves_burn_unknown_and_used_and_left_known():
    config(account_row("work", "codex"))
    seed_readings("work", [0, 4], start=T - 200)
    window = window_of(points.usage_points(fresh=False, pull=False, now=T))
    assert not store.index_path().exists()
    assert window.usage_points_left.value == 96
    assert window.burn_per_hour.value is None


def test_an_index_of_another_version_is_refused_with_its_fix():
    config(account_row("work", "codex"))
    conn = store.open_index()
    try:
        conn.execute(f"PRAGMA user_version = {store.INDEX_VERSION - 1}")
    finally:
        conn.close()
    with pytest.raises(ValueError, match="moxi usage index"):
        points.usage_points(fresh=False, pull=False, now=T)


# --- burn and fill --------------------------------------------------------------------

def test_burn_and_fill_capped_at_the_reset():
    now = ready_account(reset=T + 3_600)
    window = window_of(points.usage_points(fresh=False, pull=False, now=now))
    # five units in the last 24 hours at 750 points a dollar, per hour
    assert window.burn_per_hour.value == pytest.approx(5 * UNIT_PRICE * 750 / 24)
    assert window.burn_per_hour_conservative.value > window.burn_per_hour.value
    assert window.burn_per_hour_optimistic.value < window.burn_per_hour.value
    assert (window.fills_at.value, window.fill_reason) == (T + 3_600, "resets first")


def test_fill_runs_out_before_a_late_reset():
    now = ready_account(deltas=(3,) * 5, flow=(30,) * 5, reset=T + 30 * DAY)
    window = window_of(points.usage_points(fresh=False, pull=False, now=now))
    left = window.usage_points_left.value
    assert window.fill_reason == "projected exhaustion"
    assert window.fills_at.value == pytest.approx(now + left / window.burn_per_hour.value
                                                  * 3600)
    assert window.provider_percent_per_hour.value is not None


# --- labels ---------------------------------------------------------------------------

def test_every_label_case():
    now = ready_account()
    complete = points.job_usage_points(rows=job_rows(unit(now)), now=now)
    typical = cost_on(complete).points.typical
    # a job's own size is measured; in a window's points it takes the rate's labels
    assert typical.provenance_labels == ("estimate", "local-only")
    window = window_of(points.usage_points(fresh=False, pull=False, now=now))
    assert window.usage_points_left.provenance_labels == ("measured",)
    assert window.burn_per_hour.provenance_labels == ("estimate", "local-only")
    assert window.fills_at.provenance_labels == ("estimate", "local-only")
    with pytest.raises(ValueError, match="provenance_labels"):
        points.ProvenancedNumber(value=1, provenance_labels=())
    with pytest.raises(ValueError, match="exclusive"):
        points.ProvenancedNumber(value=1, provenance_labels=("measured", "local-only"))
    with pytest.raises(ValueError, match="token class"):
        points.ProvenancedNumber(value=1, provenance_labels=("estimate",),
                                 absent_classes=("fresh_input",))


def test_a_configured_price_labels_an_interval_and_a_burn(priced):
    priced["table"] = table(Override(id="example-model-a", number=1, prices={
        "input": 1.0, "output": 5.0, "cache_read": 0.1, "cache_write_5m": 1.25,
        "cache_write_1h": 2.0}))
    now = ready_account()
    window = window_of(points.usage_points(fresh=False, pull=False, now=now))
    assert window.burn_per_hour.provenance_labels == ("configured", "estimate", "local-only")
    job = cost_on(points.job_usage_points(
        rows=job_rows(unit(now, model="example-model-b")), now=now)).points.typical
    # the job's own rows were priced by the shipped layer; the rate by a configured row
    assert "configured" in job.provenance_labels


def test_no_model_blind_tag_anywhere(clock):
    now = ready_account()
    clock["now"] = now
    add_run("one", ended=now - 100, tokens=[stored()])
    text = json.dumps(points.usage_points(fresh=False, pull=False, now=now).as_dict())
    text += json.dumps(points.usage_point_jobs().as_dict())
    text += json.dumps(points.job_usage_points(rows=job_rows(unit(now)), now=now).as_dict())
    assert "model-blind" not in text
    assert "model-blind" not in Path(points.__file__).read_text(encoding="utf-8")


# --- text and JSON --------------------------------------------------------------------

def test_text_has_one_decimal_and_json_full_precision(clock):
    now = ready_account(deltas=(3,) * 5, flow=(1, 1, 1, 1, 3))
    clock["now"] = now
    add_run("one", ended=now - 100, tokens=[stored()])
    result = points.usage_points(fresh=False, pull=False, now=now)
    window = window_of(result)
    data = result.as_dict()
    burn = data["accounts"][0]["windows"][0]["burn_per_hour"]["value"]
    assert burn == window.burn_per_hour.value and round(burn, 1) != burn
    text = "\n".join(cli.point_lines(result))
    assert f"{burn:.1f}/h [estimate, local-only]" in text
    assert "88.0 [measured]" in text or "85.0 [measured]" in text
    jobs = points.usage_point_jobs()
    line = cli.point_job_lines(jobs)[0]
    value = jobs.profiles[0].costs[0].typical.typical.value
    assert f"typical {value:.1f} of 100" in line and round(value, 1) != value
    assert json.loads(json.dumps(jobs.as_dict()))["profiles"][0]["costs"][0][
        "typical"]["typical"]["value"] == value


def test_neither_text_nor_json_carries_a_size_a_rate_a_bundle_or_a_dollar(clock):
    now = ready_account()
    clock["now"] = now
    add_run("one", ended=now - 100, tokens=[stored()])
    result = points.usage_points(fresh=False, pull=False, now=now)
    jobs = points.usage_point_jobs()
    job = points.job_usage_points(rows=job_rows(unit(now)), now=now)
    for data in (result.as_dict(), jobs.as_dict(), job.as_dict()):
        for path, key in walk_keys(data):
            assert not forbidden(key), path
    text = "\n".join([*cli.point_lines(result), *cli.point_job_lines(jobs)])
    assert "$" not in text and "bundle" not in text and "per percent" not in text


def test_the_commands_print_text_and_json(clock, capsys):
    now = ready_account()
    clock["now"] = now
    add_run("one", ended=now - 100, tokens=[stored()])
    assert cli.main(["points", "--no-pull", "--no-pass", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["accounts"][0]["windows"][0]["usage_points_used"]["value"] == 15
    assert cli.main(["points", "--no-pull", "--no-pass"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("5h windows\naccount  harness  plan  used  left  burn  fills  "
                          "evidence\nWork  Codex  Team  15.0 [measured]  85.0 [measured]  ")
    assert cli.main(["points", "jobs", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["profiles"][0]["jobs"] == 1
    assert cli.main(["points", "jobs"]) == 0
    assert capsys.readouterr().out.startswith(
        "check on Codex, 1 job: Work 5h typical 3.0 of 100 (range 3.0-3.0) "
        "[estimate, local-only]")


def test_a_collecting_window_reads_as_its_state_in_the_table():
    config(account_row("work", "claude"))
    seed_readings("work", [0, 12], start=T - 200)
    lines = cli.point_lines(points.usage_points(fresh=False, pull=False, now=T))
    row = next(line for line in lines if line.startswith("Work"))
    assert row.startswith("Work  Claude Code  Team  12.0 [measured]  88.0 [measured]  "
                          "collecting  collecting  ")


# --- what is gone ---------------------------------------------------------------------

def test_points_holds_no_token_split_class_weight_or_bundle():
    gone = ("BUNDLE_VERSION", "BUNDLE_QUANTITIES", "BUNDLE_FINGERPRINT",
            "NormalizedTokenVector", "MODEL_BLIND")
    source = Path(points.__file__).read_text(encoding="utf-8")
    for name in (*gone, "TOKEN_CLASSES"):
        assert not hasattr(points, name)
        assert name not in api.__all__
    for name in gone:
        assert name not in source
    # the token classes points names are the cost tracker's columns, not a split of its own
    assert "TOKEN_CLASSES =" not in source
    for text in ("10_000", "BUNDLE", "class_percent_per_token", "_least_squares",
                 "usage_points_per_percent", "capacity"):
        assert text not in source


def test_interface_19_loads_with_the_new_shapes():
    assert 19 in module.INTERFACES
    found = modules.load("usage", interface=19)
    assert found.ok, found.state
    assert found.api.usage_points is points.usage_points
    assert found.api.job_usage_points is points.job_usage_points
    assert found.api.usage_point_jobs is points.usage_point_jobs
    assert {"PointBounds", "ProfileCost", "WindowCost", "UsagePoints",
            "ProvenancedNumber"} <= set(api.__all__)
    fields = points.UsageWindowPoints.__dataclass_fields__
    assert {"usage_points_used", "usage_points_left", "burn_per_hour",
            "fills_at"} <= set(fields)
    assert not any("capacity" in name for name in fields)


# --- what stays -----------------------------------------------------------------------

def test_climbs_keep_usage_page_behavior_and_planner_partitions_real_resets():
    jittered = [SimpleNamespace(used_percent=percent, resets_at=5_000 + percent % 2)
                for percent in range(16)]
    assert len(spend.climb_pairs(jittered)) == 5
    delayed = [SimpleNamespace(used_percent=percent, resets_at=5_000)
               for percent in (50, 47, 50, 47, 50, 47, 50)]
    assert spend.climb_pairs(delayed) == []
    rows = [
        {"used_percent": 0, "resets_at": 5_000, "plan_epoch_id": 1},
        {"used_percent": 3, "resets_at": 5_001, "plan_epoch_id": 1},
        {"used_percent": 6, "resets_at": 23_000, "plan_epoch_id": 1},
        {"used_percent": 9, "resets_at": 23_000, "plan_epoch_id": 2},
        {"used_percent": 12, "resets_at": 23_000, "plan_epoch_id": 2},
    ]
    assert points._calibration_pairs(rows, 300) == [(rows[0], rows[1]),
                                                     (rows[3], rows[4])]


def test_detected_plan_from_open_epoch_calibrates_without_configured_plan():
    account = accounts.by_id("codex")
    detected = accounts.Plan(
        tier="Pro", windows=(accounts.PlanWindow("codex", "5h", 300),),
        provider_plan_id="pro", source="detected", observed_at=T - DAY)
    conn = readings.open_store()
    try:
        epoch_id, mismatch = readings.sync_plan_epoch(
            conn, account, detected=detected, observed_at=T - DAY)
        conn.commit()
    finally:
        conn.close()
    assert epoch_id is not None and not mismatch
    times_read = seed_readings("codex", [3 * step for step in range(6)], start=T - 3_600,
                               epoch_id=epoch_id)
    seed_flow("codex", [unit(at + 50) for at in times_read[:-1]])
    result = points.usage_points(usage_account="codex", fresh=False, pull=False,
                                 now=times_read[-1] + 50)
    assert result.accounts[0].plan["source"] == "detected"
    assert result.accounts[0].windows[0].calibration.state == "ready"


def test_a_stored_epoch_with_an_old_allowance_is_read_and_the_allowance_ignored():
    account = accounts.by_id("codex")
    conn = readings.open_store()
    try:
        conn.execute(
            "INSERT INTO account_plan_epochs (usage_account_id, harness, fingerprint, "
            "tier, windows, source, observed_at, started_at) "
            "VALUES ('codex', 'codex', 'f', 'Team', ?, 'detected', ?, ?)",
            (json.dumps([{"id": "codex", "name": "5h", "minutes": 300, "allowance": 900,
                          "unit": "usage_point", "period": "5h"}]), T - DAY, T - DAY))
        conn.commit()
    finally:
        conn.close()
    seed_readings("codex", [0, 6], start=T - 200, epoch_id=_open_epoch(account.id))
    window = window_of(points.usage_points(usage_account="codex", fresh=False, pull=False,
                                           now=T), "codex")
    assert window.usage_points_left.value == 94
    assert window.calibration.state == "collecting"


def _open_epoch(ident):
    conn = readings.open_store()
    try:
        return conn.execute("SELECT id FROM account_plan_epochs WHERE usage_account_id = ? "
                            "AND ended_at IS NULL", (ident,)).fetchone()[0]
    finally:
        conn.close()


def _points_before_and_after_a_reading_with_no_length(harness, extra_limit):
    config(account_row(harness, harness, windows=(("7d", 10_080),)))
    seed_readings(harness, [0, 30], start=T - 200, minutes=10_080)
    before = points.usage_points(fresh=False, pull=False, now=T)
    assert before.accounts[0].usage_points_left.value == 70
    assert not any("no length" in note for note in before.notes)
    account = accounts.by_id(harness)
    conn = readings.open_store()
    try:
        conn.execute(
            "INSERT INTO readings (harness, limit_id, window_minutes, slot, "
            "used_percent, resets_at, observed_at, source, source_root, "
            "usage_account_id, plan_epoch_id) VALUES (?, ?, NULL, ?, ?, ?, ?, ?, ?, ?, ?)",
            (harness, extra_limit, "secondary", 95, T + 5_000, T - 10, "rollout",
             account.source_root, account.id, before.accounts[0].plan_epoch_id))
        conn.commit()
    finally:
        conn.close()
    result = points.usage_points(fresh=False, pull=False, now=T)
    assert result.accounts[0].windows[0].usage_points_left.value == 70
    return before.accounts[0], result.accounts[0], result.notes


def test_a_read_window_with_no_length_makes_the_account_figure_unknown():
    _, after, notes = _points_before_and_after_a_reading_with_no_length("muse", "allowance")
    assert after.usage_points_left.value is None
    assert after.deciding_window is None
    assert any("Muse" in note and "no length" in note for note in notes)


def test_a_spend_limit_with_no_length_leaves_the_account_figure_as_it_was():
    before, after, notes = _points_before_and_after_a_reading_with_no_length(
        "claude", "spend_limit")
    assert after.usage_points_left == before.usage_points_left
    assert after.deciding_window == before.deciding_window
    assert not any("no length" in note for note in notes)


def test_the_account_figure_takes_every_window_even_when_the_output_is_filtered():
    config(account_row("codex", "codex", windows=(("5h", 300), ("7d", 10_080))))
    seed_readings("codex", [0, 30], start=T - 200, minutes=300)
    seed_readings("codex", [0, 60], start=T - 200, minutes=10_080, reset=T + 3 * DAY)
    result = points.usage_points(window="5h", fresh=False, pull=False, now=T)
    account = result.accounts[0]
    assert [window.name for window in account.windows] == ["5h"]
    assert account.deciding_window == "7d"
    assert account.usage_points_left.value == 40


def test_points_since_uses_the_historical_local_offset():
    times.use_run_zone("America/Chicago")
    try:
        expected = datetime(2026, 10, 20, tzinfo=ZoneInfo("America/Chicago")).timestamp()
        assert cli._point_since("2026-10-20") == expected
    finally:
        times.use_run_zone(None)


def test_an_allowance_in_config_is_refused():
    config(account_row("work", "codex").replace(
        "minutes = 300 }", 'minutes = 300, allowance = 900, unit = "usage_point", '
                           'period = "5h" }'))
    with pytest.raises(ConfigError, match="remove allowance and unit"):
        points.usage_points(fresh=False, pull=False, now=T)


def test_the_median_is_the_profiles_typical(clock):
    now = ready_account()
    clock["now"] = now
    for position, scale in enumerate((1, 2, 7)):
        add_run(f"r{position}", ended=now - 100 + position, tokens=[stored(scale=scale)])
    profile = points.usage_point_jobs().profiles[0]
    one = next(item for item in profile.costs if item.window == "5h")
    assert one.typical.typical.value == pytest.approx(3.0 * statistics.median((1, 2, 7)))
    assert one.low.typical.value == pytest.approx(3.0)
    assert one.high.typical.value == pytest.approx(21.0)
