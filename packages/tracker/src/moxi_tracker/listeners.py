"""Tracker's registration with turns for session events (the `moxi.turns.listeners`
group).

Standard library only, and it imports nothing else of the tracker: turns' endpoint reads
this module when it starts, and imports the function at its first ask.

One row: `start` answers each session start, resume, clear and compaction with the start
line (`moxi_tracker.start`), which only a launch switched on for the tracker gets.
"""

LISTENERS = (
    (("start",), "moxi_tracker.start:answer"),
)

__all__ = ["LISTENERS"]
