"""The fleet lead's start row, which turns asks at each start, resume, clear and
compaction.

`answer(event)` gives the lead's start text (`moxi_fleet.api.text`) when the event's
environment carries `LEAD_ENV`, and None for every other session. The text is rebuilt
from what is installed at each ask, so a module installed during a session shows at its
next start.
"""

from __future__ import annotations

from .api import is_lead, text


def answer(event) -> str | None:
    """The start text for a fleet lead's session, or None."""
    env = getattr(event, "env", None)
    if not is_lead(env):
        return None
    return text(env) or None


__all__ = ["answer"]
