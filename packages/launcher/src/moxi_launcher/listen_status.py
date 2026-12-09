"""The status line: where a launch's children stand, added after each of its tool results.

A child preset with `status = "parent-tools"` turns it on. In the parent's turns endpoint,
the `after-tool` row (`after_tool`) answers each tool call of the main loop, while the
newest firing of that child is open, with one line for the child and one for each of its
own children fired since that firing, in the order they were first fired:

    <label> <tags>: <state>

**A status line carries no content from a child's work.** Every word on it is the
child's label, a word its preset lists, or one of the state words; no text a model wrote
reaches it:

- the **label** is the preset's `status_label`, or the child's name when it sets none;
- the **tags** are the words of the preset's `status_tags` that the head of the child's
  fire text holds as whole words (letters, digits, `-` and `_`; any case), in the list's
  order. The head is the fire text up to its first colon, all of it when it has none.
  The fire text is read from the child's launch row, its brief below
  `children.FIRE_HEADING`; a child with no launch row yet, or whose brief holds no fire
  text below that heading, shows no tags. Only the preset's words are printed;
- the **state** is one of `STATES`: `fired` (its firing has no launch yet), `running`
  (a launch of it is up and it has not reported), `reported` (a report accepted),
  `ended` (it ended with no report), `fired again` (a later firing of a child already
  fired since that firing, until it reports or ends).

The lines stop once the child's report is delivered or the child has ended. Which
firings there were comes from the launch's firing notes (`firing.firings`: firings at a
prompt and by name); whether a launch carries a firing from the launch rows (`children_of`
and the report duty each was stamped with); and each firing's state from the endpoint
that holds it (turns' `invocation`), the parent's for the child, the child's for its own
children. It reads rows and files and asks turns; it runs no model turn. A call from a
subagent (`agent_id` set) gets nothing.

**A session with no status child pays nothing per tool call.** The row's floor (`floor`)
reads `NEVER` for a session with no launcher stamp and for a launch none of whose
children sets `status`, so turns skips the row on the main loop; a launch's children are
fixed when it starts. Should the row be asked anyway, it reads the stamp and the launch
row before it claims anything, and goes no further for such a launch. A firing at a
prompt is noted (`firing.note_fired`) only where the status line reads it (`noted`).
"""

from __future__ import annotations

import contextlib
import logging
import re
from collections.abc import Mapping, Sequence
from typing import Any

from moxi import modules

from . import listeners

log = logging.getLogger("moxi.launcher.listen_status")

#: The state words a status line ends with.
STATES = ("fired", "running", "reported", "ended", "fired again")
#: A whole word of a fire text's head, as tags are matched.
_WORD = re.compile(r"[A-Za-z0-9_-]+")
#: The floor for a session the row has nothing for: the largest integer a JSON reader
#: with doubles keeps exact, so turns never asks the row on the main loop.
NEVER = 2 ** 53 - 1


def _children(values: Mapping[str, Any]) -> list[dict]:
    found = values.get("children") or []
    return [c for c in found if isinstance(c, dict)] if isinstance(found, list) else []


def _name(child: Mapping[str, Any]) -> str:
    return str(child.get("name") or child.get("preset"))


def shows(child: Mapping[str, Any]) -> bool:
    """Whether the status line shows the child: its preset sets `status`."""
    from .children import STATUS, STATUS_PARENT_TOOLS

    return child.get(STATUS) == STATUS_PARENT_TOOLS


def _shows_any(row) -> bool:
    return row is not None and any(shows(c) for c in _children(row.values))


def noted(row, conn, child: Mapping[str, Any]) -> bool:
    """Whether a firing at a prompt of the launch `row`'s child `child` is read by a
    status line, and so is noted: the child sets `status`, or the launch is itself a
    child its parent's launch shows, whose own children's firings its line lists. Never
    raises: a parent's row that can't be read notes nothing."""
    from . import store

    if shows(child):
        return True
    if not row.child_of or not row.child:
        return False
    try:
        parent = store.resolve(conn, row.child_of)
    except Exception as exc:  # noqa: BLE001 -- an unread parent notes nothing
        log.warning("status.parent-unread request=%s: %s", row.request_id, exc)
        return False
    return parent is not None and any(
        _name(c) == row.child and shows(c) for c in _children(parent.values))


def label(child: Mapping[str, Any]) -> str:
    """The child's label on its line: its preset's `status_label`, else its name."""
    return str(child.get("status_label") or _name(child))


def fire_text(brief: str | None) -> str | None:
    """The fire text a launch's brief holds below `children.FIRE_HEADING`, or None."""
    from .children import FIRE_HEADING

    marker = f"\n\n{FIRE_HEADING}\n"
    if not brief or marker not in brief:
        return None
    return brief.rsplit(marker, 1)[1]


def tags(child: Mapping[str, Any], text: str | None) -> list[str]:
    """The preset's `status_tags` words the head of `text` holds as whole words, in the
    list's order; none when there is no text or the preset lists none."""
    wanted = child.get("status_tags") or []
    if not text or not isinstance(wanted, list):
        return []
    head = text.split(":", 1)[0]
    words = {w.casefold() for w in _WORD.findall(head)}
    return [str(w) for w in wanted if isinstance(w, str) and w.casefold() in words]


def line(child: Mapping[str, Any], state: str, text: str | None) -> str:
    """One status line: `<label> <tags>: <state>`, the tags left out when none match."""
    words = " ".join([label(child), *tags(child, text)])
    return f"{words}: {state}"


def _launch_of(rows: Sequence, invocation: str, turns: Any):
    """The newest of `rows` whose report duty carries `invocation`, or None."""
    from . import firing

    found = [r for r in rows if firing.duty_of(r, turns).get("invocation") == invocation]
    return found[-1] if found else None


def _session_ids(conn, row) -> list[str]:
    from . import store

    ids = [sid for sid, _ in store.session_ids(conn, row.request_id)]
    return [i for i in [row.session_id, *ids] if i]


def _ask(turns: Any, session_id: str | None, invocations: Sequence[str]) -> dict[str, dict]:
    """Each invocation's state as the endpoint of `session_id` answers it; an invocation
    that can't be read is left out."""
    out: dict[str, dict] = {}
    if not session_id or not invocations:
        return out
    try:
        session_obj = turns.find(session_id=session_id)
    except Exception:  # noqa: BLE001 -- an endpoint that can't be read answers nothing
        return out
    if session_obj is None:
        return out
    try:
        for invocation in invocations:
            try:
                answer = session_obj.invocation(invocation)
            except Exception:  # noqa: BLE001 -- an unread state is left out
                continue
            if isinstance(answer, dict):
                out[invocation] = answer
    finally:
        getattr(session_obj, "close", lambda: None)()
    return out


def lines_for(row, conn, *, session_id: str, turns: Any,
              env: Mapping[str, str] | None = None) -> list[str]:
    """The status lines for the launch `row`, whose session is `session_id`: for each
    child on it with `status = "parent-tools"` whose newest firing is still open."""
    from . import firing, store

    shown = [c for c in _children(row.values) if shows(c)]
    if not shown:
        return []
    notes = firing.firings(row.request_id, env)
    newest = {n["child"]: n for n in notes}
    out: list[str] = []
    for child in shown:
        note = newest.get(_name(child))
        if note is None:
            continue
        answer = _ask(turns, session_id, [note["invocation"]]).get(note["invocation"])
        if answer is None or answer.get("state") not in ("open", "in-flight"):
            continue
        rows = store.children_of(conn, _session_ids(conn, row), child=_name(child))
        launch = _launch_of(rows, note["invocation"], turns)
        if launch is None and rows and str(child.get("lifetime") or "") == firing.WITH_PARENT:
            launch = rows[-1]                    # a later firing handed in as a turn
        state = firing.wait_state(answer, launched=launch is not None)
        out.append(line(child, state, fire_text(launch.brief) if launch else None))
        if launch is not None:
            out.extend(_own_lines(child, launch, conn, since=note["at"], turns=turns,
                                  env=env))
    return out


def _own_lines(child: Mapping[str, Any], launch, conn, *, since: float, turns: Any,
               env: Mapping[str, str] | None) -> list[str]:
    """A line for each of the child's own children fired since `since`."""
    from . import firing, store

    own = {_name(c): c for c in _children(child)}
    notes = [n for n in firing.firings(launch.request_id, env)
             if n["child"] in own and n["at"] >= since]
    if not notes:
        return []
    count: dict[str, int] = {}
    newest: dict[str, str] = {}
    for note in notes:
        count[note["child"]] = count.get(note["child"], 0) + 1
        newest[note["child"]] = note["invocation"]
    ids = _session_ids(conn, launch)
    answers = _ask(turns, ids[-1] if ids else None, list(newest.values()))
    rows = store.children_of(conn, ids)
    out = []
    for name, invocation in newest.items():
        found = _launch_of([r for r in rows if r.child == name], invocation, turns)
        state = firing.wait_state(answers.get(invocation, {"state": "open"}),
                                  launched=found is not None)
        if count[name] > 1 and state in ("fired", "running"):
            state = "fired again"
        out.append(line(own[name], state, fire_text(found.brief) if found else None))
    return out


def _turns_api() -> Any:
    return modules.load("turns").api


def floor(event) -> int:
    """turns' floor for the `after-tool` row: `NEVER` for a session with no launcher
    stamp, an unknown launch, or a launch none of whose children sets `status`; else 0,
    "always call". It reads the launch row and writes nothing. Never raises: a fault
    reads 0."""
    from . import store

    try:
        request_id = listeners.event_env(event).get(listeners.REQUEST_ENV)
        if not request_id:
            return NEVER
        conn = listeners.open_store()
        if conn is None:
            return NEVER
        with contextlib.closing(conn):
            row = store.get(conn, request_id)
        return 0 if _shows_any(row) else NEVER
    except Exception as exc:  # noqa: BLE001 -- a floor's fault is "always call"
        log.warning("status.floor-unread: %s", exc)
        return 0


def after_tool(event) -> str | None:
    """The `after-tool` row: the status lines for this session's launch, or None."""
    from . import store

    if getattr(event, "agent_id", None) is not None or not event.session_id:
        return None
    request_id = listeners.event_env(event).get(listeners.REQUEST_ENV)
    if not request_id:
        return None
    conn = listeners.open_store()
    if conn is None:
        return None
    try:
        with contextlib.closing(conn):
            if not _shows_any(store.get(conn, request_id)):
                return None
            row = listeners.claim(event, conn)
            if row is None:
                return None
            found = lines_for(row, conn, session_id=event.session_id, turns=_turns_api())
    except Exception as exc:  # noqa: BLE001 -- the status line fails open
        log.warning("status.unread session=%s: %s", event.session_id, exc)
        return None
    return "\n".join(found) or None


__all__ = [
    "NEVER",
    "STATES",
    "after_tool",
    "fire_text",
    "floor",
    "label",
    "line",
    "lines_for",
    "noted",
    "shows",
    "tags",
]
