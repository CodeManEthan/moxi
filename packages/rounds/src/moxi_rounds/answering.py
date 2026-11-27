"""What a ruling answers, and the operator's words kept with it, as every print of a
ruling gives them beside its sentence.

A ruling keeps the operator's words and the ask they answered in one of two ways. A
pick, an answer by an option's key or a decision's `accept` or `reject`, keeps them in
its record: the ask is the question's or the decision's sentence, and the answer is the
option it chose. Any ruling may also keep `said`, the operator's words as whoever heard
them wrote them down. `of(ruling, state)` gives the first as data, and `lines` gives
both as the lines printed under a ruling's sentence. rounds writes no `said` itself: a
pick's ask and answer are read from its record, never stored as words.
"""

from __future__ import annotations

import re
from collections.abc import Mapping

from . import decisions, questions
from . import options as choices
from . import state as states

_QUESTION = re.compile(r"[QP][1-9][0-9]*")


def of(ruling: states.Ruling, state: states.State) -> dict | None:
    """What `ruling` answers, read from `state`, the state of the log that holds it, as
    `of_item` gives it."""
    return of_item(ruling.rules, ruling.chose, state)


def of_item(rules: str | None, chose: str | None, state: states.State) -> dict | None:
    """What a ruling of the item `rules`, that chose `chose`, answers, read from
    `state`:
    `{"id", "text", "chose", "line"}`, the question's or decision's id and sentence, the
    key or `accept` or `reject` it chose (None when it chose none), and the line of the
    option it chose (None for a decision, or when the question offers that key no
    longer). None for a ruling that answers no question or decision on record."""
    rules = rules or ""
    if _QUESTION.fullmatch(rules):
        question = questions.find(state, rules)
        if question is None:
            return None
        return {"id": question.id, "text": question.text, "chose": chose,
                "line": None if chose is None else choices.text_of(question, chose)}
    key = decisions.item(rules)
    if key is not None:
        decision = decisions.find(state, key)
        if decision is None:
            return None
        return {"id": decision.key, "text": decision.text, "chose": chose,
                "line": None}
    return None


def lines(said: str | None, answers: Mapping | None) -> list[str]:
    """The lines printed under a ruling's sentence: `said: ...` when it keeps the
    operator's words, then, for a ruling that answers a question or decision, its
    sentence, and the option it chose by key and line."""
    printed = [] if said is None else [f"said: {said}"]
    if answers is None:
        return printed
    printed.append(f"answers {answers['id']}: {answers['text']}")
    chose = answers.get("chose")
    if chose is not None:
        line = answers.get("line")
        printed.append(f"chose {chose}" + ("" if line is None else f": {line}"))
    return printed


__all__ = ["of", "of_item", "lines"]
