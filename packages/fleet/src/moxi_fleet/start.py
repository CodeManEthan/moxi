"""The fleet lead's start row, which turns asks at each start, resume, clear and
compaction, and its preview, which turns' start count asks before a launch.

`answer(event)` gives the lead's start text (`moxi_fleet.api.text`) when the event's
environment carries `LEAD_ENV`, and None for every other session. The text is rebuilt
from what is installed at each ask, so a module installed during a session shows at its
next start.

`preview(request)` is the entry of the group `moxi.turns.start_previews`: for a launch
that makes its agent the lead, one `StartPart` of kind `text` holding the same text,
built by the same function; None for any other launch. A launch's `lead_fleet` setting
decides where `request.settings` holds it (only true is yes), since a launcher takes a
leftover `LEAD_ENV` out of the launch's environment; elsewhere `is_lead` of the
request's environment does, an empty one making no lead, as at a start. The text is
read from the request's environment, or from this process's where that is empty. The
part type is turns' own, taken from `moxi.modules.load("turns", interface=16)` at the
call; with no turns of that interface the preview gives None. It reads and changes
nothing else.
"""

from __future__ import annotations

from .api import is_lead, text

#: turns' interface that offers the start count's part type, `StartPart`.
TURNS_INTERFACE = 16
#: The launch setting that makes its agent the fleet lead.
LEAD_SETTING = "lead_fleet"


def answer(event) -> str | None:
    """The start text for a fleet lead's session, or None."""
    env = getattr(event, "env", None)
    if not is_lead(env):
        return None
    return text(env) or None


def preview(request) -> list | None:
    """The lead's start text as one `StartPart`, for turns' start count, or None for an
    agent that doesn't lead the fleet or with no turns of `TURNS_INTERFACE`."""
    settings = getattr(request, "settings", None) or {}
    env = getattr(request, "env", None) or {}
    if LEAD_SETTING in settings:
        lead = settings[LEAD_SETTING] is True
    else:
        lead = is_lead(env)
    if not lead:
        return None
    from moxi import modules

    found = modules.load("turns", interface=TURNS_INTERFACE)
    if not found.ok or found.api is None:
        return None
    said = text(dict(env) or None)
    if not said:
        return None
    return [found.api.StartPart(kind="text", text=said,
                                note="its role, its task paths and what is installed",
                                if_off="it won't be told its role")]


__all__ = ["LEAD_SETTING", "TURNS_INTERFACE", "answer", "preview"]
