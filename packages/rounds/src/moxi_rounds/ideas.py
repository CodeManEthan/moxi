"""Ideas: rounds that are open and not started.

An idea is a round from its first mention: its own folder, name and log. Its log
begins with `round.opened` marked `idea`, and its notes, `idea.noted`, follow. Its go,
`round.started`, makes it an ordinary round, with nothing copied.

`item(state)` is what the index keeps of an idea: whose it is, its newest note and how
many notes it has. A round that is no idea has none.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping

from . import state as states

#: The id of an idea's item in the index.
ENTRY = "entry"


def newest(state: states.State) -> Mapping:
    """The idea's newest note, the one that stands, or an empty mapping for none."""
    return state.notes[-1] if state.notes else {}


def item(state: states.State) -> Iterator[tuple[str, Mapping]]:
    """The index's item of the round `state` is of while it is an idea: `entry`, with
    whose it is, its newest note's words, how far it got and what's next, when and by
    whom that note was written, and how many notes it has."""
    if state.status != states.IDEA:
        return
    note = newest(state)
    yield ENTRY, {"whose": state.idea, "notes": len(state.notes),
                  "said": note.get("said"), "so_far": note.get("so_far"),
                  "next": note.get("next"), "typed": note.get("typed") is True,
                  "at": note.get("at"), "by": note.get("actor")}


__all__ = ["ENTRY", "newest", "item"]
