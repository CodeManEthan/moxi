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
SWEEP = ("moxi", "remote", "sweep")
#: Sets the module's timer up again, for a pass that never came or no longer comes.
SET_UP = ("moxi", "install", MODULE)
#: What the sweep by hand shows after a pass that stopped here, failed on one machine,
#: or failed on several.
_LOOK_HERE = "see what stops it"
_LOOK_ONE = "see what it runs into on the machine"
_LOOK_EACH = "see what it runs into on each machine"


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
        # The settings error's own fix stays the remedy, as it reached the row.
        yield Row(MODULE, ROW, "fail", f"the sweep targets can't be read: {exc.reason}",
                  exc.fix, problem="The hourly sweep can't tell which machines to reach, "
                  "since a settings file here can't be read")
        return
    if not targets:
        roles = sweep.roles()
        named = ", ".join(roles) if roles else "none"
        detail = ("sweep.enabled is on, but no machine reached by "
                  f"ssh holds a role of sweep.roles ({named})")
        if roles:
            yield Row(MODULE, ROW, "warn", detail,
                      problem="The hourly sweep is on, but no recorded machine it reaches "
                      "over ssh holds one of its roles",
                      fix_words="Record a machine reached by ssh with one of the roles "
                      "in sweep.roles, or give one of yours such a role, or change "
                      "sweep.roles")
        else:
            yield Row(MODULE, ROW, "warn", detail,
                      problem="The hourly sweep is on, but no machine role is set for it "
                      "to reach",
                      fix_words="Name the roles of the machines to sweep in sweep.roles")
        return
    try:
        found = sweep.read_timed()
    except (OSError, ValueError) as exc:
        yield Row(MODULE, ROW, "fail", f"the last timed sweep's record can't be read: {exc}; "
                  "the next hourly pass replaces it",
                  problem="This machine's record of the last hourly sweep can't be read",
                  fix_words="Set up the hourly sweep's timer again, and its next pass "
                  "writes a new record",
                  fix_command=SET_UP)
        return
    if found is None:
        yield Row(MODULE, ROW, "warn", "sweep.enabled is on, but no timed sweep has "
                  "finished yet",
                  problem="The hourly sweep is on, but no pass of it has finished yet",
                  fix_words="Set up the hourly sweep's timer again if it was turned on "
                  "over an hour ago",
                  fix_command=SET_UP)
        return
    yield _last(found, time.time())


def _last(found: sweep.TimedRun, now: float) -> Row:
    at = times.moment(found.at)
    age_s = max(0.0, now - found.at)
    stale = age_s > STALE_AFTER_S
    old = f"; that is {times.duration(age_s)} ago, past 2h" if stale else ""  # noqa: MX7 -- times.duration
    failures = [machine for machine in found.machines if not machine.swept]
    if found.problem:
        when = ", over 2 hours ago" if stale else ""
        return Row(MODULE, ROW, "warn", f"the last timed sweep at {at} did not run: "
                   f"{found.problem}{old}",  # noqa: MX7 -- at is times.moment
                   problem="The last hourly sweep stopped here before it reached any "
                   f"machine{when}", **_remedy(_LOOK_HERE, stale=stale))
    if failures:
        names = ", ".join(machine.name for machine in failures)
        details = "; ".join(machine.line for machine in failures)
        many = len(failures) > 1
        on = f"{len(failures)} recorded machines" if many else "one recorded machine"
        when = ", over 2 hours ago" if stale else ""
        return Row(MODULE, ROW, "warn", f"the last timed sweep at {at} could not sweep "
                   f"{names}: {details}{old}",  # noqa: MX7 -- at is times.moment
                   problem=f"The last hourly sweep failed on {on}{when}",
                   **_remedy(_LOOK_EACH if many else _LOOK_ONE, stale=stale))
    if stale:
        return Row(MODULE, ROW, "warn", f"the last timed sweep was {times.duration(age_s)} "
                   f"ago at {at}, past 2h",  # noqa: MX7 -- at is times.moment
                   problem="The hourly sweep on this machine has not finished a pass in "
                   "over 2 hours",
                   fix_words="Set up the hourly sweep's timer again", fix_command=SET_UP)
    lines = "; ".join(machine.line for machine in found.machines)
    detail = f"last timed sweep at {at}"  # noqa: MX7 -- at is times.moment
    if lines:
        detail += f": {lines}"
    return Row(MODULE, ROW, "ok", detail)


def _remedy(look: str, *, stale: bool) -> dict:
    """A failed pass's remedy: the sweep by hand to `look`, after setting the timer up
    again when no pass has come for over 2 hours."""
    if stale:
        return {"fix_words": f"Set up the hourly sweep's timer again, then run the sweep "
                f"by hand to {look}", "fix_command": SET_UP}
    return {"fix_words": f"Run the sweep by hand to {look}", "fix_command": SWEEP}


__all__ = ["ROW", "SET_UP", "STALE_AFTER_S", "SWEEP", "rows"]
