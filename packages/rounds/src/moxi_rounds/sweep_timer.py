"""`moxi-rounds-sweep`: one run of the sweep of leftover folders (`sweeping`), as the
hourly timer `sweep` starts it, so the sweep runs where turns is not installed too.

The timer is declared at run time (`declared`, rounds' `UNITS_FROM`) with no switch: an
install sets a switched timer off, whoever runs it, and this one reads its own settings
at each run instead. So a full `moxi install rounds` installs it on, and `moxi install
rounds --units-only` asks at the keyboard and, with nobody there, leaves it out and says
so, as the core does for every timer with no switch.

A run reads rounds' settings first. A config it can't read removes nothing: the run says
so on stderr and exits 1. While `sweep.armed` or `sweep.at_start` is false it does
nothing, says which key is false, and exits 0, so the switch that stops the sweep at a
session's start stops this run too. It does nothing either, and exits 0, while a
removing run began less than `listener.EVERY_S` ago by any route, as `sweep.started`
says: a session's start, this command, or someone who typed the removing command.
Otherwise it runs the removing sweep here, in its own process, and returns when the
sweep is done: it starts no other process, since on Windows what a timer starts ends
with the timer. Another run that holds the sweep's lock stops it, with the lock's holder
named and exit 75. It never reads CI's refs on a remote: no run that starts by itself
removes them.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence

from moxi import exit as exits

#: The timer's name in the declaration, and its command.
TIMER = "sweep"
COMMAND = "moxi-rounds-sweep"
#: How often the timer runs: the sweep's grace of at least an hour makes a shorter
#: interval pointless.
EVERY = "1h"
#: The keys that must both be true for a run to sweep, in the order they are named.
KEYS = ("sweep.armed", "sweep.at_start")


#: The timer's name for a person, and what it is for, in one sentence.
TITLE = "Rounds sweep"
PURPOSE = ("Removes the leftover folders of ended builds that the sweep proves may go, "
           "while sweep.armed and sweep.at_start are on.")


def declared() -> dict[str, dict[str, dict[str, object]]]:
    """The sweep's timer as a run-time declaration: no switch, so an install sets
    nothing off, and each run reads `sweep.armed` and `sweep.at_start` itself."""
    return {"timers": {TIMER: {
        "command": COMMAND,
        "every": EVERY,
        "doc": "remove ended builds' leftover folders that the sweep proves may go",
        "title": TITLE,
        "purpose": PURPOSE,
    }}}


def main(argv: Sequence[str] | None = None) -> int:
    """One timer run of the sweep. `argv` is the arguments, `sys.argv` when left out; it
    takes none, and any argument is a usage error, exit 2."""
    from moxi import config

    from . import listener, sweeping
    from . import settings as own
    from .errors import RoundsError, UnfencedTest

    parser = argparse.ArgumentParser(
        prog=COMMAND, allow_abbrev=False,
        description="Remove the leftover folders of ended builds that the sweep proves "
                    "may go. Does nothing while sweep.armed or sweep.at_start is false, "
                    "or within ten minutes of another removing sweep.")
    parser.parse_args(sys.argv[1:] if argv is None else argv)
    try:
        settings = own.load()
    except config.ConfigError as exc:
        print(f"{COMMAND}: rounds' config can't be read ({exc}); nothing removed",
              file=sys.stderr, flush=True)
        return exits.ERROR
    off = [key for key in KEYS if not settings[key]]
    if off:
        print(f"{COMMAND}: {' and '.join(f'{key} is false' for key in off)}, so the sweep "
              "does not run; nothing removed", flush=True)
        return exits.OK
    if not listener.due(sweeping.started_file()):
        minutes = listener.EVERY_S // 60
        print(f"{COMMAND}: a removing sweep began less than {minutes} minutes ago, so "
              "this run does not sweep; nothing removed", flush=True)
        return exits.OK
    try:
        swept = sweeping.run(remove=True, settings=settings)
    except UnfencedTest:
        raise
    except sweeping.Running as exc:
        print(f"{COMMAND}: {exc.reason}; nothing removed", flush=True)
        return exits.TEMPFAIL
    except RoundsError as exc:
        print(f"{COMMAND}: {exc}", file=sys.stderr, flush=True)
        return exc.exit_code
    for line in swept.lines():
        print(line, flush=True)
    print(f"{COMMAND}: {_tally(swept)}", flush=True)
    return exits.OK


def _tally(swept) -> str:
    """One line of what a run did: how many folders it removed, kept and left."""
    from . import sweeping

    counts = {fate: sum(1 for one in swept.leftovers if one.fate == fate)
              for fate in (sweeping.REMOVED, sweeping.KEPT, sweeping.LEFT)}
    said = ", ".join(f"{fate} {count}" for fate, count in counts.items())
    if swept.timed_out:
        said += f"; it stopped starting removals after {sweeping.TIME_LIMIT_S:g} seconds"
    return said


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    # keep-sorted start
    "COMMAND",
    "EVERY",
    "KEYS",
    "PURPOSE",
    "TIMER",
    "TITLE",
    "declared",
    "main",
    # keep-sorted end
]
