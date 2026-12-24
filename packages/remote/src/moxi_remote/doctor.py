"""remote's doctor row: the hourly sweep switch and its last recorded pass.

The check reaches no machine. While the switch is on it reads the machine record and
remote's roles to know whether a timed pass has a target, then reads `sweep.json`, where
each machine's line says what the last pass did with uv's cache there. While the switch is
off and `sweep.prune_uv_cache` is on, the row says that only a sweep by hand clears it.
"""

from __future__ import annotations

import time
from collections.abc import Iterator

from moxi import times
from moxi.doctor import Row

from . import run, settings, sweep

MODULE = "remote"
ROW = "sweep timer"
STALE_AFTER_S = 2 * 60 * 60
#: The same sweep by hand: it shows what a pass that failed ran into.
SWEEP = "moxi remote sweep"
#: Sets the module's timer up again, for a pass that never came or no longer comes.
SET_UP = f"moxi install {MODULE}"


def rows() -> Iterator[Row]:
    """The sweep timer's one row."""
    from moxi.config import ConfigError

    try:
        enabled = settings.sweep_enabled()
        prune = settings.prune_uv_cache()
    except ConfigError:
        # The core's settings row gives the key and fix.
        return
    if not enabled:
        uv = (f"; {settings.PRUNE_UV_CACHE} is on, so only a sweep by hand clears uv's "
              "cache" if prune else "")
        yield Row(MODULE, ROW, "off", f"sweep.enabled is off, so no hourly sweep runs{uv}",
                  "moxi config set remote sweep.enabled true")
        return
    try:
        targets = sweep.targets([])
    except run.RemoteError as exc:
        yield Row(MODULE, ROW, "fail", f"the sweep targets can't be read: {exc.reason}",
                  exc.fix)
        return
    if not targets:
        roles = sweep.roles()
        named = ", ".join(roles) if roles else "none"
        yield Row(MODULE, ROW, "warn", "sweep.enabled is on, but no machine reached by "
                  f"ssh holds a role of sweep.roles ({named})",
                  "record a machine with one of those roles, or change sweep.roles")
        return
    try:
        found = sweep.read_timed()
    except (OSError, ValueError) as exc:
        yield Row(MODULE, ROW, "fail", f"the last timed sweep's record can't be read: {exc}; "
                  "the next hourly pass replaces it",
                  SET_UP)
        return
    if found is None:
        yield Row(MODULE, ROW, "warn", "sweep.enabled is on, but no timed sweep has "
                  "finished yet", SET_UP)
        return
    yield _last(found, time.time())


def _last(found: sweep.TimedRun, now: float) -> Row:
    at = times.moment(found.at)
    age_s = max(0.0, now - found.at)
    stale = age_s > STALE_AFTER_S
    old = f"; that is {times.duration(age_s)} ago, past 2h" if stale else ""  # noqa: MX7 -- times.duration
    fix = SET_UP if stale else SWEEP
    failures = [machine for machine in found.machines if not machine.swept]
    if found.problem:
        return Row(MODULE, ROW, "warn", f"the last timed sweep at {at} did not run: "
                   f"{found.problem}{old}", fix)  # noqa: MX7 -- at is times.moment
    if failures:
        names = ", ".join(machine.name for machine in failures)
        details = "; ".join(machine.line for machine in failures)
        return Row(MODULE, ROW, "warn", f"the last timed sweep at {at} could not sweep "
                   f"{names}: {details}{old}", fix)  # noqa: MX7 -- at is times.moment
    if stale:
        return Row(MODULE, ROW, "warn", f"the last timed sweep was {times.duration(age_s)} "
                   f"ago at {at}, past 2h", fix)  # noqa: MX7 -- at is times.moment
    lines = "; ".join(machine.line for machine in found.machines)
    detail = f"last timed sweep at {at}"  # noqa: MX7 -- at is times.moment
    if lines:
        detail += f": {lines}"
    return Row(MODULE, ROW, "ok", detail)


__all__ = ["ROW", "SET_UP", "STALE_AFTER_S", "SWEEP", "rows"]
