"""Rulings made since a question was asked: the ones that might answer it, read beside it.

Each open question carries the rulings recorded after it was asked that might answer it,
and every reader that shows the question shows them next to it. Nothing is closed by
this: whoever reads the question decides whether a ruling answers it.

- **A round's question**: the round's own rulings and the project's standing rulings.
- **A question on a project's list**: the project's standing rulings, and any ruling of
  the project's rounds, open or ended, whose sentence names the question's id (P7, or
  moxi P7). Rulings of rounds that don't name it are left out, so the line stays short
  in a busy project.

A ruling counts when it stands: one replaced or taken back does not, and every other
kind does, a parking, a skip and a taking back included. "After" is by the second each
was recorded in, and within that second by the log's own order. A ruling of another log
in that same second is left out, since the two logs share no order.

**What the index keeps** (`standing`): each log's rulings that count, so a listing of
many questions reads them from the index and folds no log. Each carries what the ruling
search reads of it too: its kind, its tags, the sentence of the question it answers,
and the rulings that what replaced them leads to it (`replaced_into`).

**What a question carries** (`of_question`): how many rulings, and the newest
`NEWEST`, each with its holder, its id and its sentence cut to `TEXT_MAX_CHARS`
(`data`); `line` says it in one line, `ruled since it was asked: ui-pages C36, C38 (and
4 more)`.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass

from . import corrections, questions
from . import state as states

#: How many of the rulings a question carries in full, newest first.
NEWEST = 3
#: How long a ruling's sentence is, at most, where a question carries it.
TEXT_MAX_CHARS = 160
#: What starts the line that says them.
SAID = "ruled since it was asked"


@dataclass(frozen=True)
class Ruled:
    """A ruling that counts, as the index keeps it: its `holder` (a round, or the
    project's key for its own log), its id, its sentence, when it was recorded, the
    question it answers, or None, and its `order` in that log, oldest first."""

    holder: str
    id: str
    text: str
    at: str
    question: str | None = None
    order: int | None = None


def _places(state: states.State, event_type: str) -> dict[str, int]:
    """Where each event of `event_type` sits in the log, by its id, oldest first."""
    found = {}
    for place, event in enumerate(state.history):
        event_id = event.get("id")
        if event.get("type") == event_type and isinstance(event_id, str):
            found.setdefault(event_id, place)
    return found


def sentence(ruling: states.Ruling) -> str | None:
    """A ruling's sentence, or the item it rules for one recorded with none."""
    return ruling.text if ruling.text is not None else ruling.rules


def asked(state: states.State, ruling: states.Ruling) -> str | None:
    """The sentence of the question of `state` that `ruling` changes, or None when it
    changes none or the question has no sentence."""
    if ruling.question is None:
        return None
    question = questions.find(state, ruling.question)
    return None if question is None else question.text


def replaced_into(state: states.State) -> dict[str, list[states.Ruling]]:
    """For each ruling of `state` that stands, the rulings replaced on the way to it,
    oldest first: each one whose `replaced_by`, followed to its end, leads to it. A
    chain that ends in a ruling taken back leads to none."""
    by_id = {ruling.id: ruling for ruling in state.rulings if ruling.id is not None}
    found: dict[str, list[states.Ruling]] = {}
    for ruling in state.rulings:
        if ruling.id is None or ruling.replaced_by is None:
            continue
        last, passed = ruling, {ruling.id}
        while last.replaced_by is not None and last.replaced_by not in passed:
            later = by_id.get(last.replaced_by)
            if later is None:
                break
            passed.add(later.id)
            last = later
        if last is not ruling and corrections.stands(last):
            found.setdefault(last.id, []).append(ruling)
    return found


def standing(state: states.State) -> Iterator[tuple[str, Mapping]]:
    """The rulings of `state` that count, each as `(id, body)` for the index: the
    sentence (`sentence`), when it was recorded, the question it answers, or None, its
    place in the log (`order`), its `kind`, its `tags`, the sentence of the question it
    answers (`asked`, None when it answers none), and, when it replaced others,
    `replaced`: each ruling replaced on the way to it (`replaced_into`), oldest first,
    with its id, sentence, tags and question's sentence. A ruling that was replaced or
    taken back is left out."""
    places = _places(state, "ruling.recorded")
    chains = replaced_into(state)
    for ruling in state.rulings:
        if ruling.id is None or not corrections.stands(ruling):
            continue
        body = {"text": sentence(ruling), "at": ruling.at, "question": ruling.question,
                "kind": ruling.kind, "tags": list(ruling.tags),
                "asked": asked(state, ruling)}
        if ruling.id in places:
            body["order"] = places[ruling.id]
        if ruling.id in chains:
            body["replaced"] = [{"id": one.id, "text": sentence(one),
                                 "tags": list(one.tags), "asked": asked(state, one)}
                                for one in chains[ruling.id]]
        yield ruling.id, body


def from_items(holder: str, items: Sequence) -> list[Ruled]:
    """The rulings a log's index items of the kind `standing` hold, as `Ruled`, in the
    log's order."""
    ruled = []
    for item in items:
        order = item.body.get("order")
        ruled.append(Ruled(holder, item.id, str(item.body.get("text") or ""),
                           str(item.body.get("at") or ""), item.body.get("question"),
                           order if isinstance(order, int) else None))
    return ruled


def _names(text: str, question_id: str) -> bool:
    return re.search(rf"(?<![A-Za-z0-9]){re.escape(question_id)}(?![A-Za-z0-9])",
                     text) is not None


def _after(one: Ruled, *, holder: str, asked_at: str | None,
           asked_order: int | None) -> bool:
    """Whether `one` was recorded after the question.

    A later second is after. The same second counts only in the question's own log,
    and only when the ruling follows the question there. Another log shares no order
    with this one, so a ruling of it in that second is left out. An index row that
    records no place treats that second as not after."""
    if not asked_at or one.at > asked_at:
        return True
    if one.at < asked_at or one.holder != holder:
        return False
    if asked_order is None or one.order is None:
        return False
    return one.order > asked_order


def _newer(one: Ruled, holder: str):
    """The sort of `one` among a question's rulings, newer last: its time, then the
    question's own log ahead of any other, then the holder's name, then its place in
    its log."""
    return (one.at, one.holder == holder, one.holder,
            -1 if one.order is None else one.order)


def of_question(holder: str, question_id: str, asked_at: str | None, *,
                own: Sequence[Ruled], project: Sequence[Ruled] = (),
                rounds: Sequence[Ruled] = (),
                asked_order: int | None = None) -> dict:
    """The rulings recorded after the question `question_id` of `holder` was asked at
    `asked_at` that might answer it, as data: `{"count", "newest"}`, `newest` holding
    up to `NEWEST` of them, newest first, each `{"holder", "id", "text"}`.

    `own` is the rulings of the log that holds it, and `asked_order` the question's
    place in that log. For a round's question, `project` is the project's own log's;
    for a project's question `own` is that log's, and `rounds` every ruling of the
    project's rounds, of which only those whose sentence names the question count."""
    on_list = "/" not in holder
    found = list(own)
    if on_list:
        found += [one for one in rounds if _names(one.text, question_id)]
    else:
        found += list(project)
    found = [one for one in found
             if _after(one, holder=holder, asked_at=asked_at, asked_order=asked_order)]
    # Newest first. Of two in one second, the question's own log is newer than another
    # log, two other logs go by name, and within one log the later event is newer.
    found.sort(key=lambda one: _newer(one, holder), reverse=True)
    return {"count": len(found),
            "newest": [{"holder": one.holder, "id": one.id, "text": _cut(one.text)}
                       for one in found[:NEWEST]]}


def _cut(text: str) -> str:
    return text if len(text) <= TEXT_MAX_CHARS else text[:TEXT_MAX_CHARS - 1] + "…"


def _short(holder: str) -> str:
    """A holder as the line says it: a round by its slug, a project by its key."""
    return holder.partition("/")[2] or holder


def line(since: Mapping | None) -> str | None:
    """The line that says `since`, or None when no ruling was made since:
    `ruled since it was asked: ui-pages C36, C38 (and 4 more)`. A ruling whose holder
    is the one before it is named by its id alone."""
    if not since or not since.get("count"):
        return None
    said, last = [], None
    for one in since.get("newest", ()):
        holder = one.get("holder")
        said.append(str(one.get("id")) if holder == last
                    else f"{_short(str(holder))} {one.get('id')}")
        last = holder
    more = int(since["count"]) - len(said)
    return f"{SAID}: {', '.join(said)}" + (f" (and {more} more)" if more > 0 else "")


__all__ = [
    # keep-sorted start
    "NEWEST",
    "Ruled",
    "SAID",
    "TEXT_MAX_CHARS",
    "asked",
    "from_items",
    "line",
    "of_question",
    "replaced_into",
    "sentence",
    "standing",
    # keep-sorted end
]
