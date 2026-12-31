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

Two more tell the finished rounds ready to use (`finished_talk`). `prompt` answers the
operator's own prompt alone (turns' `own`, with an origin, not a delivery, not a queue
job) with a one-line hint to run `moxi rounds finished --offer` before replying, while
lines wait; it reads only the index and the told store, and offers nothing, so a hint
that comes late uses nothing up. `turn` asks for the visible reply text of the
operator's turn and marks told each offered line that text shows; a host that gives
no text leaves the lines to the two-handoff bound.
"""

LISTENERS = (
    (("prompt",), "moxi_rounds.listener:finished_prompt"),
    (("ready",), "moxi_rounds.listener:ready"),
    (("start",), "moxi_rounds.listener:start"),
    (("turn",), "moxi_rounds.listener:finished_turn",
     {"reply_text": "moxi_rounds.listener:wants_reply_text"}),
)

__all__ = ["LISTENERS"]
