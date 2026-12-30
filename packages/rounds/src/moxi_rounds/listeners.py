"""rounds' registration with turns for session events (the `moxi.turns.listeners` group).

Standard library only, and it imports nothing else of rounds: turns' endpoint reads this
module when it starts, and imports the function from `moxi_rounds.listener` in its own
thread at its first ask.

Two rows. `ready` (a session's start, resume, clear or compaction) starts the sweep of
leftover folders in a detached process of its own unless the machine's settings switch it
off, and returns at once, so a session's start waits on nothing. Without turns nothing calls
it, and the sweep still runs by hand and in the doctor's dry run. `start` answers a lead's
or the queue tender's start, resume or clear with a few lines of its rounds
(`start_lines`); turns asks it only while `rounds` is on turns' `start.order`, which the
shipped list does not hold.
"""

LISTENERS = (
    (("ready",), "moxi_rounds.listener:ready"),
    (("start",), "moxi_rounds.listener:start"),
)

__all__ = ["LISTENERS"]
