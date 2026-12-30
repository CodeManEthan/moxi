"""browsers' registration with turns for session events (the `moxi.turns.listeners`
group).

Standard library only, and it imports nothing else of browsers: turns' endpoint reads
this module when it starts, and imports each row's function in its own thread at the
function's first ask.

`gone` ends and releases every open of the ending session. `stop` releases an open of
the session whose browser has already ended and removes display folders no open keeps;
a healthy browser stays open, and the Stop is never held.
"""

LISTENERS = (
    (("gone",), "moxi_browsers.launch:on_gone"),
    (("stop",), "moxi_browsers.launch:on_stop"),
)

__all__ = ["LISTENERS"]
