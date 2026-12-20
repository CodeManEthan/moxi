"""remote's doctor row: the hourly sweep switch and its last recorded pass.

The check reaches no machine. While the switch is on it reads the machine record and
remote's roles to know whether a timed pass has a target, then reads `sweep.json`.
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
RUN = "moxi-remote-sweep"


def rows() -> Iterator[Row]:
    """The sweep timer's one row."""
    from moxi.config import ConfigError

    try:
        enabled = settings.sweep_enabled()
    except ConfigError:
        # The core's settings row gives the key and fix.
        return
    if not enabled:
        yield Row(MODULE, ROW, "off", "sweep.enabled is off, so no hourly sweep runs",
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
        yield Row(MODULE, ROW, "fail", f"the last timed sweep can't be read: {exc}", RUN)
        return
    if found is None:
        yield Row(MODULE, ROW, "warn", "sweep.enabled is on, but no timed sweep has "
                  "finished yet", RUN)
        return
    yield _last(found, time.time())


def _last(found: sweep.TimedRun, now: float) -> Row:
    at = times.moment(found.at)
    age_s = max(0.0, now - found.at)
    failures = [machine for machine in found.machines if not machine.swept]
    if found.problem:
        return Row(MODULE, ROW, "warn", f"the last timed sweep at {at} did not run: "
                   f"{found.problem}", RUN)  # noqa: MX7 -- at is times.moment
    if failures:
        names = ", ".join(machine.name for machine in failures)
        details = "; ".join(machine.line for machine in failures)
        return Row(MODULE, ROW, "warn", f"the last timed sweep at {at} could not sweep "
                   f"{names}: {details}", RUN)  # noqa: MX7 -- at is times.moment
    if age_s > STALE_AFTER_S:
        return Row(MODULE, ROW, "warn", f"the last timed sweep was {times.duration(age_s)} "
                   f"ago at {at}, past 2h", RUN)  # noqa: MX7 -- at is times.moment
    lines = "; ".join(machine.line for machine in found.machines)
    detail = f"last timed sweep at {at}"  # noqa: MX7 -- at is times.moment
    if lines:
        detail += f": {lines}"
    return Row(MODULE, ROW, "ok", detail)


__all__ = ["ROW", "RUN", "STALE_AFTER_S", "rows"]
