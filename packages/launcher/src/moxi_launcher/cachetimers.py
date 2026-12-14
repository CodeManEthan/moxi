"""The launcher's subscriptions to cache's timer, read through the entry point group
`moxi.cache.timers`.

Standard library only: cache's watcher imports this module and reads `TIMERS`, and nothing
else of the launcher is loaded in its process.

**The timer decides only when to ask; the launcher acts only on its own reads.** Each
subscription starts `moxi-launcher-job`, the launcher's own console script, which reads the
launch log, the session through turns and its cache through cache before it does anything.
An ask early, late, twice or not at all can waste a run or miss one, and never causes an
act.

Each subscription asks about every session cache times, with no filter in front of it:
**the job decides from the launcher's own launch record** whether the session is one of its
launches (`target.resolve`) and whether that launch wants the act. An ask about a session
no launch holds, or whose launch does not want the act, ends quietly at those reads and
writes nothing. No process's environment is read, so the subscriptions ask the same way on
Linux, macOS and Windows.

- `launcher.recycle-on-expiry`: from the session's cache expiry on, every 120 s,
  `moxi-launcher-job expiry <session>`; it clears a session whose launch set
  `recycle_on_expiry = clear` once it is idle.
- `launcher.compact-before-expiry`: from 360 s before the session's cache expires until 60 s
  before, every 60 s, the same job; it compacts a session whose launch set
  `recycle_on_expiry = compact` once in an idle stretch while it is idle and its cache
  still warm. The numbers are the launcher's compact window (`recycle.COMPACT_OPEN_S`,
  which is keep-warm's `SHUT_S`, and `recycle.COMPACT_SHUT_S`), written here as literals.

The ask branches on the launch's own `recycle_on_expiry`, never on which subscription
asked: a `clear` launch asked in the compact window reads its cache `warm` and ends, and a
`compact` launch asked after the expiry reads it `cold` (or `no-window`) and ends.
- `launcher.keep-warm`: from 900 s before the session's cache expires until 360 s before,
  every 120 s, `moxi-launcher-job keep-warm <session>`; it nudges a session whose launch
  keeps warm (`keepwarm.on`) when it waits on work it handed out.
"""

from __future__ import annotations

#: The job each subscription starts, by its bare console script name.
JOB = "moxi-launcher-job"
#: The keep-warm subscription's name.
KEEP_WARM = "launcher.keep-warm"
#: The compact-before-expiry subscription's name.
COMPACT_BEFORE_EXPIRY = "launcher.compact-before-expiry"

TIMERS = (
    {"name": "launcher.recycle-on-expiry", "at": 0, "every": 120,
     "run": [JOB, "expiry", "{session}"]},
    {"name": COMPACT_BEFORE_EXPIRY, "at": -360, "until": -60, "every": 60,
     "run": [JOB, "expiry", "{session}"]},
    {"name": KEEP_WARM, "at": -900, "until": -360, "every": 120,
     "run": [JOB, "keep-warm", "{session}"]},
)

__all__ = ["COMPACT_BEFORE_EXPIRY", "JOB", "KEEP_WARM", "TIMERS"]
