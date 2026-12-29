"""The fleet lead's start row, which turns asks at each start, resume, clear and
compaction, and its preview, which turns' start count asks before a launch.

`answer(event)` gives the lead's complete text when the event's environment requests
the start row through `LEAD_ENV`. With turns interface 21, it answers as `PartedText`
so turns can remove summaries for package lines it places in this start. Both the row
and the preview are silent when `LEAD_IN_INSTRUCTIONS` says the launch's instructions
carry the text. The start row is rebuilt from what is installed each time turns asks.

`preview(request)` is the entry of the group `moxi.turns.start_previews`: for a launch
that makes its agent the lead, one `StartPart` of kind `text` holding the complete text.
The preview checks the instructions stamp first. A launch's
`lead_fleet` setting then decides where `request.settings` holds it (only true is yes),
since a launcher takes a leftover `LEAD_ENV` out of the launch's environment. Otherwise
the preview calls `is_lead` on the request's environment, as at a start. The text is
read from the request's environment, or from this process's where that is empty. The
part type is turns' own, taken from `moxi.modules.load("turns", interface=16)` at the
call; with no turns of that interface the preview gives None. It reads and changes
nothing else.
"""

from __future__ import annotations

from .api import LEAD_ENV, LEAD_IN_INSTRUCTIONS, _parts, is_lead, text

#: turns' interface that offers the start count's part type, `StartPart`.
TURNS_INTERFACE = 16
#: turns' interface that offers `PartedText` for rows of a start.
PARTED_TEXT_INTERFACE = 21
#: The launch setting that makes its agent the fleet lead.
LEAD_SETTING = "lead_fleet"
LINE_NOTICE = "Packages with a line of their own aren't repeated; moxi modules lists all.\n"


def answer(event):
    """The fleet lead's start text, with its module rows where turns offers `PartedText`."""
    env = getattr(event, "env", None) or {}
    if env.get(LEAD_ENV) == LEAD_IN_INSTRUCTIONS or not is_lead(env):
        return None
    lead, rows = _parts(env)
    said = lead.text()
    if not said:
        return None
    from moxi import modules

    found = modules.load("turns", interface=PARTED_TEXT_INTERFACE)
    if not found.ok or found.api is None:
        return said
    return found.api.PartedText(text=said, parts=rows, instead=LINE_NOTICE)


def preview(request) -> list | None:
    """The lead's start text as one `StartPart`, for turns' start count, or None for an
    agent that doesn't lead the fleet or with no turns of `TURNS_INTERFACE`."""
    settings = getattr(request, "settings", None) or {}
    env = getattr(request, "env", None) or {}
    if env.get(LEAD_ENV) == LEAD_IN_INSTRUCTIONS:
        return None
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
