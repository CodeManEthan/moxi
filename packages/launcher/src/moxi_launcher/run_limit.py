"""Run limits: the `run_limit_s` and `run_limit_calls` rows and turns' stamp.

A positive seconds or call limit needs turns and is available on Claude Code. The
launcher stamps both numbers as JSON in turns' `RUN_LIMIT_ENV`; turns counts the open
turn's calls after every guard admits them and refuses later calls once either limit is
reached. Zero means no limit of that kind, and two zeroes write no stamp.
"""

from __future__ import annotations

from collections.abc import Mapping

from . import catalog

LIMIT_S, LIMIT_CALLS = "run_limit_s", "run_limit_calls"
LIMITS = (LIMIT_S, LIMIT_CALLS)
#: The code for a run limit on a harness that can't enforce one yet.
NOT_YET = "not-yet"


class RunLimitRefused(catalog.Refused):
    """A run limit this launcher cannot enforce, with its code."""

    def __init__(self, row: str | None, problem: str, hint: str, code: str = "refused"):
        self.code = code
        super().__init__(row, problem, hint)


def _turns():
    """turns' API, or None when turns cannot be used here."""
    from . import first

    return first.turns_api(quiet=True)


def values(settings: Mapping[str, object]) -> tuple[int, int]:
    """The seconds and call limits in `settings`, with absent values read as zero."""
    return int(settings.get(LIMIT_S) or 0), int(settings.get(LIMIT_CALLS) or 0)


def is_limited(settings: Mapping[str, object]) -> bool:
    """Whether `settings` sets either run limit."""
    return any(values(settings))


def refuse(harness: str, settings: Mapping[str, object]) -> None:
    """Refuse a negative limit or a limit on a harness that cannot enforce it."""
    for name, value in zip(LIMITS, values(settings), strict=True):
        if value < 0:
            raise catalog.BadValue(name, f"{name} cannot be negative ({value})",
                                   f"set {name} to zero or a positive integer")
    if is_limited(settings) and harness != "claude":
        raise RunLimitRefused(LIMIT_S, f"run limits on {harness} are not built yet",
                              f"leave {LIMIT_S} and {LIMIT_CALLS} out of this launch",
                              code=NOT_YET)


def stamps(settings: Mapping[str, object]) -> dict[str, str]:
    """The run-limit stamp for a limited launch, or empty for no limit."""
    if not is_limited(settings):
        return {}
    turns = _turns()
    name = getattr(turns, "RUN_LIMIT_ENV", None) if turns is not None else None
    make = getattr(turns, "run_limit_stamp", None) if turns is not None else None
    if not isinstance(name, str) or not name or not callable(make):
        raise RunLimitRefused(LIMIT_S, "run limits need turns' run-limit guard",
                              "install or upgrade moxi-turns, or leave the run limits out")
    return {name: str(make(*values(settings)))}


__all__ = ["LIMIT_S", "LIMIT_CALLS", "LIMITS", "NOT_YET", "RunLimitRefused", "is_limited",
           "refuse", "stamps", "values"]
