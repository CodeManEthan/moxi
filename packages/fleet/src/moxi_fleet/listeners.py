"""fleet's registration with turns for session events (the `moxi.turns.listeners` group).

Standard library only, and it imports nothing else of fleet: turns' endpoint reads this
module when it starts, and imports the function from `moxi_fleet.start` at its first ask.

One row. `start` answers each session start, resume, clear and compaction with the fleet
lead's start text when the session's environment makes it the lead, and with nothing
otherwise, which takes no start room. turns asks it only when fleet is on its
`start.order`; fleet is on turns' default list.
"""

LISTENERS = (
    (("start",), "moxi_fleet.start:answer"),
)

__all__ = ["LISTENERS"]
