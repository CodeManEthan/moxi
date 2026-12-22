"""remote's registration with turns for session events (the `moxi.turns.listeners`
group).

Standard library only, and it imports nothing else of remote: turns' endpoint reads this
module when it starts, and imports the function at its first ask.

One row: `start` answers each session start, resume, clear and compaction with the start
line (`moxi_remote.start`), which names `moxi remote run` for a live check on a recorded
test machine. turns asks it only while `remote` is on turns' `start.order`.
"""

LISTENERS = (
    (("start",), "moxi_remote.start:answer"),
)

__all__ = ["LISTENERS"]
