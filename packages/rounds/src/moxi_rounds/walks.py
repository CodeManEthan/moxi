"""Answers worked out in one pass over a round's history, kept beside its state.

A reader that asks the same of every stage (`stages.build_of`, `decisions.finished`,
the events of one kind a step's times read, the switches of a round) works the answer
out for every stage in one pass and keeps it on the `State` it read (`kept`). What is
kept counts for exactly that state and that history: it is made again once the history
is another list or holds another number of events, so a state that gets one more event,
as one does while it is folded, answers anew. A copy of the state, or one made from it
with `dataclasses.replace`, keeps nothing of it. Nothing outside the state holds what is
kept, so it goes when the state goes.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TypeVar

from . import state as states

T = TypeVar("T")

#: The attribute of a `State` that holds what is kept: the state's id, its history and
#: that history's length when it was made, and each answer by its key.
_ATTR = "_moxi_rounds_walks"


def kept(state: states.State, key: str, make: Callable[[states.State], T]) -> T:
    """`make(state)`, worked out once while `state` holds the same history list with
    the same number of events, and kept on the state under `key`."""
    history = state.history
    own = getattr(state, "__dict__", None)
    if own is None:  # an object that can hold nothing beside it
        return make(state)
    held = own.get(_ATTR)
    if (held is None or held[0] != id(state) or held[1] is not history
            or held[2] != len(history)):
        held = (id(state), history, len(history), {})
        own[_ATTR] = held
    answers = held[3]
    if key not in answers:
        answers[key] = make(state)
    return answers[key]


__all__ = ["kept"]
