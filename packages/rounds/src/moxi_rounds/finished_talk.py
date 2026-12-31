"""The finished rounds a person has heard about: the seen marks by notice ID, the items a
read gives, and the words of each item's switches.

**The list is read on request.** Nothing here hints that items wait or puts them into a
prompt, a start text or an answer to something else. A person asks, the agent asked
reads the items out (`moxi rounds finished` in a terminal, the connector's
`finished_rounds` tool in a chat), and an item is seen only when somebody marks it so
by its notice ID. A read marks nothing, however often it happens, so a call that is
cut off loses nothing.

**The notice.** Each ready round is one item under its notice ID (`finished.notice_id`):
the same ID for a line recorded before IDs were given, kept when the round moves, and
another for a new round that reuses a slug.

**The store** (`store_path`, `seen.json` beside the index in rounds' data directory).
One record per notice ID: the round's name and, once it is seen, when, who marked it
and by which way (`ROUTES`). The terminal and the connector share the store of one
machine; separate stores share no marks. Every write is one update under the store's
lock, waited for at most `WAIT_S` seconds: a lock another process holds past that is
`Busy`, and nothing is marked. Marking an item seen twice changes nothing.

**The items** (`page`). The items not seen, oldest first, current work before the
rounds admitted from before the first use ("Also available"). An item whose text is
unsafe (`fits`: a control character, over `BULLET_MOST` characters) or that the
caller's own check refuses is not given and not marked, and is counted as held back.
A round whose log can't be read is not in the list at all.

**The item's switches** (`bullet_text`, `actions`). An unanswered choice asks its
question with the lead's pick and says how to answer; an approved switch still off
says who turns it on and how; a step only the person does gives that step; a switch
chosen off says it stays off. A read that fails never makes a switch read on. Several
switches get short names in a bullet and point to `moxi rounds list --waiting` for each
step, as a `how` naming a local path does for its command.
"""

from __future__ import annotations

import json
import re
import threading
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from . import finished
from .errors import UnfencedTest

#: The store's file in rounds' data directory, beside the index.
STORE_FILE = "seen.json"
#: The most items one connector answer holds, and the most characters in one item.
MOST = 10
BULLET_MOST = 600
#: How long a mark waits for the store's lock, in seconds.
WAIT_S = 3.0
#: The ways an item is marked seen: the terminal's `--ack` and the connector's tool.
TERMINAL = "terminal"
CONNECTOR = "connector"
ROUTES = (CONNECTOR, TERMINAL)
#: What a notice ID looks like.
ID = re.compile(r"fin-[0-9a-f]{10}")
#: The words before a historical item, the list that gives each switch's step, and the
#: terminal command that shows every item.
ALSO = "Also available"
LIST_WAITING = "moxi rounds list --waiting"
COMMAND = "moxi rounds finished"
#: What the agent is told with every list: record an answer given now, then say the
#: question again only if it is still open.
ANSWER_FIRST = ("If the person answers one of these switches now, record that answer "
                "first (the connector's answer tool, or moxi rounds rule ROUND "
                "N<n>=on|off --record PTR), and say its question again only if it is "
                "still open.")

#: Threads of this process take turns at the store before its file lock is tried.
_GATE = threading.Lock()


class StoreError(Exception):
    """The store can't be read or written: nothing is marked."""


class Busy(StoreError):
    """Another process held the store's lock past the wait: nothing is marked."""


def store_path(env=None) -> Path:
    """The store's file: `seen.json` in rounds' data directory."""
    from . import paths
    return paths.data_dir(env) / STORE_FILE


# -- the store ---------------------------------------------------------------------------

def _parsed(raw: bytes | None) -> dict:
    if raw is None or not raw.strip():
        return {"notices": {}}
    try:
        found = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise StoreError(f"the seen store doesn't read as JSON: {exc}") from exc
    if not isinstance(found, dict) or not isinstance(found.get("notices"), dict):
        raise StoreError("the seen store holds no notices table")
    return found


def read(path: Path | None = None) -> dict:
    """The store's notices, `{id: record}`; empty for a missing file. Raises
    `StoreError` for a file that can't be read. Takes no lock and writes nothing."""
    path = store_path() if path is None else Path(path)
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return {}
    except OSError as exc:
        raise StoreError(f"the seen store can't be read: {exc}") from exc
    return dict(_parsed(raw)["notices"])


def seen_of(notices: Mapping, notice: str | None) -> dict | None:
    """The seen mark of `notice` in `notices`, `{"at", "by", "route"}`, or None while it
    is not seen."""
    if notice is None:
        return None
    record = notices.get(notice)
    mark = record.get("seen") if isinstance(record, dict) else None
    return mark if isinstance(mark, dict) else None


def _update(path: Path | None, change: Callable[[dict], object], wait_s: float) -> object:
    """`change` the notices under the store's lock, in one write, waiting at most
    `wait_s` seconds for the lock; its answer. Raises `Busy` past the wait and
    `StoreError` for a store that can't be read or written."""
    from moxi import files

    path = store_path() if path is None else Path(path)
    deadline = time.monotonic() + wait_s
    if not _GATE.acquire(timeout=max(0.0, wait_s)):
        raise Busy("another call of this process is marking items seen; nothing was "
                   "marked")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with files.lock(path.with_name(path.name + ".lock"),
                        timeout_s=max(0.0, deadline - time.monotonic())):
            try:
                raw = path.read_bytes()
            except FileNotFoundError:
                raw = None
            found = _parsed(raw)
            answer = change(found["notices"])
            files.atomic_write(path, (json.dumps(found, sort_keys=True, indent=1)
                                      + "\n").encode("utf-8"))
    except files.LockTimeout as exc:
        raise Busy(f"the seen store is held by another process ({exc}); nothing was "
                   "marked") from exc
    except StoreError:
        raise
    except OSError as exc:
        raise StoreError(f"the seen store can't be written: {exc}") from exc
    finally:
        _GATE.release()
    return answer


def marked(known: Mapping[str, str], route: str, *, by: str, at: str | None = None,
           path: Path | None = None, wait_s: float | None = None) -> dict[str, dict]:
    """Mark each notice of `known` (`{id: round name}`) seen through `route` by `by`, in
    one locked write, waiting at most `wait_s` seconds (`WAIT_S` when left out) for the
    lock. An item seen already keeps its first mark. Returns each notice's mark. Raises `Busy` or `StoreError`, and then nothing is marked."""
    from . import log

    if route not in ROUTES:
        raise ValueError(f"no such route: {route}")
    stamp = log.stamp() if at is None else at

    def change(notices: dict) -> dict[str, dict]:
        after = {}
        for notice, name in known.items():
            record = notices.get(notice)
            if not isinstance(record, dict):
                record = {}
                notices[notice] = record
            record["round"] = name
            mark = record.get("seen")
            if not isinstance(mark, dict):
                mark = {"at": stamp, "by": by, "route": route}
                record["seen"] = mark
            after[notice] = dict(mark)
        return after

    return _update(path, change, WAIT_S if wait_s is None else wait_s)  # type: ignore[return-value]


def mark(ids: Sequence[str], *, by: str, route: str = TERMINAL, settings=None,
         found: finished.Listed | None = None, path: Path | None = None,
         wait_s: float | None = None) -> dict[str, dict]:
    """Mark seen each notice of `ids`, each the ID of a round ready now (in `found`,
    the list as `finished.listed` gives it, read now when left out). Raises
    `BadArgument` naming an ID that is no such item before anything is written, and
    `Busy` or `StoreError` with nothing marked."""
    from .errors import BadArgument

    for one in ids:
        if not ID.fullmatch(one):
            raise BadArgument(f"{one} is no notice ID (fin- and 10 hex digits)",
                              f"{COMMAND} --json")
    if found is None:
        found = finished.listed(None, settings=settings, by=by)
    known = {one.notice: one.name for one in found.lines if one.notice is not None}
    for one in ids:
        if one not in known:
            raise BadArgument(f"{one} is the notice of no round ready now",
                              f"{COMMAND} --json")
    return marked({one: known[one] for one in ids}, route, by=by, path=path,
                  wait_s=wait_s)


def with_seen(found: finished.Listed, notices: Mapping, *, seen: bool | None
              ) -> finished.Listed:
    """`found` with each line's seen mark from `notices`, kept to the lines not seen
    (`seen` False), the seen ones (True), or all (None)."""
    kept = []
    for one in found.lines:
        mark_ = seen_of(notices, one.notice)
        if seen is not None and (mark_ is not None) != seen:
            continue
        kept.append(replace(one, seen=mark_))
    return replace(found, lines=tuple(kept))


# -- the switches' words -----------------------------------------------------------------

def _short(body: Mapping, switch_id: str) -> str:
    return str(body.get("key") or body.get("what") or switch_id)


#: A local path in a `how`: a home `~`, `$HOME` or `%VAR%`, a drive, a backslash, or a
#: `/`, `./` or `../` that starts the text or follows anything but a letter, a digit or
#: one of `_.-` (so a quote, `=`, a parenthesis or a space before it counts, and a
#: round's name such as `proj/a` does not).
_LOCAL = re.compile(r"\\|[A-Za-z]:[\\/]|~|\$\{?[A-Za-z_]\w*\}?[\\/]|%[A-Za-z_]\w*%"
                    r"|(?:^|[^\w.\-])\.{0,2}/")


def _local(how: str | None) -> bool:
    """Whether `how` names a local path, or is missing."""
    return not how or bool(_LOCAL.search(how))


def _said(name: str, switch_id: str, body: Mapping, core=None, *,
          paths: bool = False) -> tuple[str, str]:
    """An open switch's action, in full and short. With `paths` a `how` that names a
    local path is given as it is (a terminal); without, it points to `LIST_WAITING`."""
    from . import switches

    what = _short(body, switch_id)
    one = switches.from_body(switch_id, body)
    try:
        owes = switches.obligation(one, core, due=bool(body.get("due", True)))
    except UnfencedTest:
        raise
    except Exception:  # noqa: BLE001 -- a failed read says only what the log holds
        owes = None
    if one.answer == switches.OFF or (owes is not None
                                      and owes.what == switches.MARK_OWED):
        return f"{switch_id} {what} stays off, as you chose", f"{switch_id} {what}: off"
    if owes is None:
        return (f"{switch_id} {what} is still off; {LIST_WAITING} gives its step",
                f"{switch_id} {what}: still off")
    if owes.what == switches.ANSWER_OWED:
        return (f"{switch_id} {what} is off and waits for your answer, on or off "
                f"({switches.pick_said(body)}): answer it with the answer tool or "
                f"moxi rounds rule {name} {switch_id}=on|off",
                f"{switch_id} {what}: your answer, on or off")
    how = owes.how
    if not how:
        shown = f"{LIST_WAITING} gives the exact command"
    elif paths or not _local(how):
        shown = f"how: {how}"
    else:
        shown = f"{LIST_WAITING} gives the exact command"
    if owes.by == switches.OPERATOR:
        return (f"{switch_id} {what} is still off; your step ({shown})",
                f"{switch_id} {what}: your step")
    return (f"{switch_id} {what} is approved and still off; the {owes.by} turns it on "
            f"({shown})", f"{switch_id} {what}: the {owes.by}'s step")


def _all_said(line: finished.Line, core, *, paths: bool) -> list[tuple[str, str]]:
    said = [_said(line.name, switch_id, body, core, paths=paths)
            for switch_id, body in line.open]
    for one in line.off:
        switch_id = str(one.get("id") or "")
        what = _short(one, switch_id)
        said.append((f"{switch_id} {what} stays off, as you chose",
                     f"{switch_id} {what}: off"))
    return said


def actions(line: finished.Line, *, core=None) -> list[str]:
    """What each switch of `line` needs, in full, a local path given as it is: what a
    terminal prints under the item."""
    return [full for full, _short_ in _all_said(line, core, paths=True)]


def bullet_text(line: finished.Line, *, core=None) -> str:
    """The item of `line` as one line: the round, its line, and its switches' action."""
    text = f"{line.name}: {line.text}"
    if line.also:
        text = f"{ALSO}: {text}"
    said = _all_said(line, core, paths=False)
    if len(said) == 1:
        return f"{text} ({said[0][0]})"
    if said:
        short = "; ".join(brief for _full, brief in said)
        return f"{text} (switches: {short}; {LIST_WAITING} gives each step)"
    return text


def fits(text: str) -> bool:
    """Whether an item is safe to hand over: one line of printable text, at most
    `BULLET_MOST` characters."""
    return 0 < len(text) <= BULLET_MOST and text.isprintable()


# -- one answer's items ------------------------------------------------------------------

@dataclass(frozen=True)
class Bullet:
    """One item: the round's `notice` ID and `name`, the `text` given, and whether it
    is historical (`also`)."""

    notice: str
    name: str
    text: str
    also: bool = False

    def data(self) -> dict:
        return {"notice": self.notice, "round": self.name, "text": self.text,
                "also": self.also}


@dataclass(frozen=True)
class Page:
    """One answer's items (`given`), how many more not seen could be given after them
    (`more`), and how many not seen can't be given here (`held`)."""

    given: tuple[Bullet, ...] = ()
    more: int = 0
    held: int = 0


def ordered(lines: Iterable[finished.Line]) -> list[finished.Line]:
    """`lines` oldest first, current work before the admitted older rounds."""
    return sorted(lines, key=lambda one: (one.also, one.ready, one.name))


def page(lines: Iterable[finished.Line], notices: Mapping, *, most: int = MOST,
         check: Callable[[str], str | None] | None = None, core=None) -> Page:
    """The items of one answer from the ready `lines` and the store's `notices`: those
    not seen, in `ordered` order, at most `most`. `check` takes an item's text and
    returns the text to hand over, or None for one that can't be (redacted); such an
    item, and one that isn't safe (`fits`) or can't be made, is held back and counted,
    and the next is taken."""
    given: list[Bullet] = []
    more = held = 0
    for one in ordered(lines):
        if one.notice is None or seen_of(notices, one.notice) is not None:
            continue
        try:
            text = bullet_text(one, core=core)
        except UnfencedTest:
            raise
        except Exception:  # noqa: BLE001 -- an item that can't be made is held back
            held += 1
            continue
        if fits(text) and check is not None:
            text = check(text)
        if text is None or not fits(text):
            held += 1
            continue
        if len(given) >= most:
            more += 1
            continue
        given.append(Bullet(notice=one.notice, name=one.name, text=text, also=one.also))
    return Page(given=tuple(given), more=more, held=held)


__all__ = [
    # keep-sorted start
    "ALSO",
    "ANSWER_FIRST",
    "BULLET_MOST",
    "Bullet",
    "Busy",
    "COMMAND",
    "CONNECTOR",
    "ID",
    "LIST_WAITING",
    "MOST",
    "Page",
    "ROUTES",
    "STORE_FILE",
    "StoreError",
    "TERMINAL",
    "WAIT_S",
    "actions",
    "bullet_text",
    "fits",
    "mark",
    "marked",
    "ordered",
    "page",
    "read",
    "seen_of",
    "store_path",
    "with_seen",
    # keep-sorted end
]
