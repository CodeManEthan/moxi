"""Read Claude Code's status line for the install list."""

from collections.abc import Mapping

from moxi.choices import OFF, ON, YOURS, Choice

from . import switch

MODULE = "statusline"
USE = "moxi statusline use"


def lines(env: Mapping[str, str]) -> list[Choice]:
    """Whose line is in Claude Code's settings, and the command that changes it."""
    doc = switch.read(env)
    if doc.raw is None and not doc.path.parent.is_dir():
        return []
    current = doc.data.get(switch.KEY)
    if current is None:
        return [Choice(MODULE, OFF, "Claude Code has no status line", USE)]
    if not switch.is_moxis(current):
        return [Choice(MODULE, YOURS, "Claude Code shows your status line", USE)]
    try:
        saved = switch.saved(env)
    except switch.SavedError:
        saved = None
    # Teardown removes Moxi's line when there is no readable saved setting to restore.
    change = "moxi statusline restore" if saved is not None else None
    return [Choice(MODULE, ON, "Claude Code shows Moxi's status line", change)]
