"""machines' registration with turns for session events (the `moxi.turns.listeners`
group).

Standard library only, and it imports nothing else of machines: turns' endpoint reads
this module when it starts, and imports the function at its first ask.

One row: `start` answers each session start, resume, clear and compaction with the start
line (`moxi_machines.start`), which names the user's machines and how to reach each. turns
asks it whether `machines` is on turns' `start.order` or not; the list sets the line's
place.
"""

LISTENERS = (
    (("start",), "moxi_machines.start:answer"),
)

__all__ = ["LISTENERS"]
