"""comms' registration with turns for session events (the `moxi.turns.listeners` group).

Standard library only, and imports nothing of comms: turns' endpoint reads this module
when it starts, and imports the functions below only when it first asks them.

At a session's start (`start`) comms answers layer one, the context block and the roster
snapshot; at each prompt it answers the roster's joins and leaves since its last look.
The text is comms'; turns carries it into the session as the event's added context.
When an interaction waits for an answer (`interaction`), comms sends one notice to the
session's directors when the session holds a comms identity and at least one director.
comms names no `ready` row: turns calls a `ready` row only to observe and keeps no
answer from it.
"""

LISTENERS = (
    (("start", "prompt"), "moxi_comms.listener:answer"),
    (("interaction",), "moxi_comms.listener:on_interaction"),
)
