"""Rulings made since a question was asked: the ones that might answer it, read beside it.

Each open question carries the rulings recorded after it was asked that might answer it,
and every reader that shows the question shows them next to it. Nothing is closed by
this: whoever reads the question decides whether a ruling answers it.

- **A round's question**: the round's own rulings and the project's standing rulings.
- **A question on a project's list**: the project's standing rulings, and any ruling of
  the project's rounds, open or ended, whose sentence names the question's id (P7, or
  moxi P7). Rulings of rounds that don't name it are left out, so the line stays short
  in a busy project.

A ruling counts when it says something that could answer a question: one that stands on
its own, an answer to a question, or a ruling of a decision (`SAYING`). A ruling that
only moves the process on (a parking, a skip, a read-back, a taking back) does not,
nor does one replaced or taken back, nor an answer to the question itself. "After" is by
the second each was recorded in.

**What the index keeps** (`standing`): each log's rulings that count, so a listing of
many questions reads them from the index and folds no log.

**What a question carries** (`of_question`): how many rulings, and the newest
`NEWEST`, each with its holder, its id and its sentence cut to `TEXT_MAX_CHARS`
(`data`); `line` says it in one line, `ruled since it was asked: ui-pages C36, C38 (and
4 more)`.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass

from . import corrections
from . import state as states

#: How many of the rulings a question carries in full, newest first.
NEWEST = 3
#: How long a ruling's sentence is, at most, where a question carries it.
TEXT_MAX_CHARS = 160
#: What starts the line that says them.
SAID = "ruled since it was asked"
#: The kinds of ruling (`corrections.KINDS`, by name) that say something that could
#: answer a question.
SAYING = ("a ruling that stands on its own", "an answer", "a ruling of a decision")


@dataclass(frozen=True)
class Ruled:
    """A ruling that counts, as the index keeps it: its `holder` (a round, or the
    project's key for its own log), its id, its sentence, when it was recorded, and the
    question it answers, or None."""

    holder: str
    id: str
    text: str
    at: str
    question: str | None = None


def standing(state: states.State) -> Iterator[tuple[str, Mapping]]:
    """The rulings of `state` that count, each as `(id, body)` for the index: the
    sentence (the item it rules for one recorded with none), when it was recorded, and
    the question it answers, or None."""
    for ruling in state.rulings:
        kind = corrections.kind_of(ruling.rules)
        if (ruling.id is None or not corrections.stands(ruling) or kind is None
                or kind.name not in SAYING):
            continue
        yield ruling.id, {"text": ruling.text if ruling.text is not None else ruling.rules,
                          "at": ruling.at, "question": ruling.question}


def from_items(holder: str, items: Sequence) -> list[Ruled]:
    """The rulings a log's index items of the kind `standing` hold, as `Ruled`, in the
    log's order."""
    return [Ruled(holder, item.id, str(item.body.get("text") or ""),
                  str(item.body.get("at") or ""), item.body.get("question"))
            for item in items]


def _names(text: str, question_id: str) -> bool:
    return re.search(rf"(?<![A-Za-z0-9]){re.escape(question_id)}(?![A-Za-z0-9])",
                     text) is not None


def of_question(holder: str, question_id: str, asked_at: str | None, *,
                own: Sequence[Ruled], project: Sequence[Ruled] = (),
                rounds: Sequence[Ruled] = ()) -> dict:
    """The rulings recorded after the question `question_id` of `holder` was asked at
    `asked_at` that might answer it, as data: `{"count", "newest"}`, `newest` holding
    up to `NEWEST` of them, newest first, each `{"holder", "id", "text"}`.

    `own` is the rulings of the log that holds it. For a round's question, `project` is
    the project's own log's; for a project's question `own` is that log's, and
    `rounds` every ruling of the project's rounds, of which only those whose sentence
    names the question count."""
    on_list = "/" not in holder
    found = [one for one in own if one.question != question_id]
    if on_list:
        found += [one for one in rounds if _names(one.text, question_id)]
    else:
        found += list(project)
    if asked_at:
        found = [one for one in found if one.at > asked_at]
    # Newest first; of two in one second, the later in its log first.
    order = sorted(range(len(found)), key=lambda n: (found[n].at, n), reverse=True)
    newest = [found[n] for n in order[:NEWEST]]
    return {"count": len(found),
            "newest": [{"holder": one.holder, "id": one.id, "text": _cut(one.text)}
                       for one in newest]}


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


__all__ = ["NEWEST", "TEXT_MAX_CHARS", "SAID", "SAYING", "Ruled", "standing", "from_items",
           "of_question", "line"]
