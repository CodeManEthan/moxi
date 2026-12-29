"""What a list of sessions answers, built on the catalog: the filters and their counts,
the groups a list is cut into, the next rows of a group, the folders, and one session
opened; and the names of sessions asked for by key. Plain functions that return plain
data (dicts, lists, numbers, strings, None).

`list_sessions`, `more_sessions`, `newest_sessions`, `list_work_dirs`, `open_session`,
`name_sessions` and `named_sessions` take the catalog to read through; the page's handlers and `moxi sessions
list` call the first five. `sessions_list`, `sessions_more`, `sessions_newest`,
`session_dirs`, `session_opened` and `session_facts` are the same reads for another
module (`moxi_sessions.api`): they take no catalog and read through the calling
process's own.

**The filters.** `harness`, `since` (changed at or after it) and `until` (changed before
it) are tested on a catalog entry and open no file. `folder` (a session whose own head
names that folder) and `find` (the session's id starts with the text, or the last
segment of its folder or the name typed for it in the harness contains it, without
regard to case) need every session's head: asking for either reads each head not read
yet, once for the catalog's life. For its names, `find` also asks the catalog for the
name of each Claude Code session its id and folder did not match, which reads that
session's last turn once while the file stands (`Catalog.facts`); a Codex or an OpenCode
session has no name. Nothing else reads every head. Every count an answer gives is exact
for the sessions it stands for; where a part of a root could not be listed, the answer's
`roots` says so.

**Prompt matches.** `list_sessions`, `more_sessions`, `list_work_dirs` and `list_projects`
take `typed`, the sessions in which a person typed a prompt holding the words of `find`:
a mapping of `(harness, session)` to the time and the line of that session's newest
matching prompt, read by position. Only the page's handlers hand it in, from
`moxi_sessions.typedfind`; this module never asks for it. With `typed`, a session passes
`find` when its id, folder or name matches as above, or when `typed` holds it; every
other filter, and every count, works on both alike. A key no root holds is passed over.
Without it (None, the default) `find` matches as above alone and no answer changes; an
empty mapping is asked for with nothing found.

A folder is an absolute path in POSIX's form (`/work/proj-a`) or Windows' (`C:\\work\\proj-a`,
a drive and its root, or a share), as harnesses record it on each system. It is compared
as written but for the slashes at its end (in Windows' form `\\` too, a drive's root kept
whole), so `/work/proj-a/` asks for `/work/proj-a`; nothing else is folded, and no link is
followed.

`project`, a project's key, keeps the sessions whose folder the project holds. Which
project holds a folder is projects' to say: the caller hands in `for_paths` (projects'
read API's), which the filter calls once with the distinct folders of the sessions under
the other filters, as `fold_projects` does. It reads every head, as `folder` does. A
session whose head names no folder is in no project.

**The groups.** A list with no `find` is cut into:

* `recent`: the sessions started in a terminal that changed within `recent_s` seconds
  of `now`. A session a program started is not in it, however lately it changed.
* one group per calendar day, for the newest seven days that hold a session not in
  `recent`. A day's rows are the sessions started in a terminal; the ones a program
  started are counted beside them and listed only when asked for.
* `earlier`: every other session, of either kind, as a count.

The main list is the sessions started in a terminal. A session is a program's only
where its head says so (`by_program` is True); one whose record does not say how it
started, or whose head was not read, is listed with the ones started in a terminal, so a
missing fact hides no session. A session is in exactly one group of an answer. The two
kinds of rows are called `main` and `program`.

Days are calendar days in the time settings' zone (`moxi.times`), so a day the clocks
change on, of 23 or 25 hours, is one day. A session with no change time (an OpenCode row without
one) has no day: it sorts last, is counted in `earlier`, and is listed under the key
`undated` when the earlier days are asked for.

With `find`, the list is one group, `found`, holding the matches of both kinds in the
list's order. With `typed` too, it is two: `found`, the sessions whose id, folder or name
matches, then `typed`, those that matched by a prompt alone; a session is in one of them
only, and `typed` is there with a count of 0 too.

**Which heads a list reads.** With no `folder` and no `find`: the heads of the sessions
that changed within `recent_s` and of the sessions of the days the answer returns, and
the last turn of each row it returns. Codex heads are read by the catalog's gather.

**A row's prompt.** `prompt` is the newest message of the whole session that its record
marks as typed by a person, and None where the session holds none: a reply, a message
the record marks as injected and a message with no mark are never a prompt. For it a
Claude Code session that no program started, and that a row shows, is read from its
start once; the catalog keeps where that read ended, so a list reads no unchanged file
again and reads only the new lines of one that grew (`catalog`, "The prompt's read",
which also states the two changes to a file that read does not see). A Codex and an
OpenCode row's `prompt` is None: their records carry no mark sessions reads.

**Cloud copies.** A stored copy of a cloud Claude Code session (held in the cloud store)
lists among the Claude Code sessions, placed by its newest line's time. Its row's
`is_cloud` is true and its `link` is the session's claude.ai/code link (None where the
cloud list doesn't name it); every other row has `is_cloud` false and `link` None. Its
`gaps` are the turns no pull brought, each `{since, until, found_at}`, empty on every other
row. Its
stored lines' `cwd` is the folder its repository is checked out in on this machine, where
sessions found one (`moxi_sessions.cloudcheckout`), so its `folder` is that or None; it
lists and folds into projects as a session started in a terminal, since its lines carry
no `entrypoint`, and it is opened with no resume command.

**Positions.** A `before` is a place in the list's order: an entry's last change in
nanoseconds, its harness and its id, joined by colons. Asking for more after one answers
the sessions strictly after that place. So a session that does not change between two
calls is answered once and never skipped; one that changes moves to the front of the
list, is not answered again by a call for more, and is in the next list. A session that
is in `recent` only because of the time (it has not changed, and `now` has moved past
its hour) leaves `recent` for its day between two calls; the next list places it.

**Projects.** `fold_projects` folds the sessions into projects by the folder each ran
in, through a `for_paths` its caller hands in (projects' read API, which the page server
loads), and lists the folders of this week's sessions that no project holds. It reads
every session's head, as `list_work_dirs` does. `list_projects` answers the projects the
sessions under the filters ran in, with how many and when the newest changed, as
`list_work_dirs` answers folders; `projects_of` says which project holds each of rows a
caller already holds. Each calls `for_paths` once.

**Names by key.** `name_sessions` answers, for `(harness, session)` pairs a caller
already holds, what names each one: its name, its folder and its start, by the code a
row's are read by, so a session is named the same wherever it is shown. It is not a
list: it answers the pairs asked, in the order asked, and reads of each the head and one
turn, the last (`Catalog.facts`).

**The newest names.** `named_sessions` answers, with no key asked, the names typed for
the Claude Code sessions that changed most recently, by claim, read by the same code: what
Home shows over a running session's own name.
"""

from __future__ import annotations

import ntpath
import os
import time
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from moxi import times

from . import archived
from . import catalog as catalog_module
from .catalog import Catalog, Details, Entry, Gathered, Said
from .errors import Unreadable
from .find import LISTED, NONE, subagents
from .read import window
from .resume import resume
from .shape import CLAUDE, HARNESSES, OPENCODE, Message
from .source import ARCHIVE, LIVE

#: How many rows a list carries for `recent`, for a day, and for `found` and `typed`.
RECENT_ROWS = 30
DAY_ROWS = 8
FOUND_ROWS = 30

#: How many rows one call for more answers, and how many sessions the earlier days it
#: answers hold between them at least.
MORE_ROWS = 30
EARLIER_SESSIONS = 30

#: How many rows the ungrouped list carries unless asked.
NEWEST_ROWS = 30

#: How many days a list shows after `recent`.
DAYS = 7

#: The most folders a folders answer lists.
WORK_DIRS_MAX = 200

#: How long after its last change a session counts as this week's in the fold into
#: projects, in seconds: seven days.
WEEK_S = 7 * 86_400

#: The most folders in no project the fold into projects lists.
LOOSE_DIRS_MAX = 20

#: How many subagents an opened session lists.
SUBAGENTS_MAX = 8

#: The most pairs one call for names takes.
FACTS_MAX = 200

#: How many of the newest Claude Code sessions one call for the newest names reads.
NAMED_MAX = 100

#: The fewest characters a `find` has.
FIND_MIN = 2

#: Group keys that are not a date.
RECENT = "recent"
FOUND = "found"
TYPED = "typed"
EARLIER = "earlier"
UNDATED = "undated"

#: The kinds of a group's rows.
MAIN = "main"
PROGRAM = "program"

BEFORE_IS = ("a `before` is a place in the list as an answer gives it: a session's last "
             "change in nanoseconds, its harness and its id, joined by colons")


# --- the filters ------------------------------------------------------------------------------

@dataclass(frozen=True)
class _Filters:
    harness: str | None = None
    since: float | None = None
    until: float | None = None
    work_dir: str | None = None
    find: str | None = None
    project: str | None = None
    for_paths: Any = None
    typed: Mapping[tuple[str, str], Any] | None = None


def _number(name: str, value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} is a time in epoch seconds, not {value!r}")
    return float(value)


def _filters(harness: Any = None, since: Any = None, until: Any = None,
             work_dir: Any = None, find: Any = None, project: Any = None,
             for_paths: Any = None, typed: Any = None) -> _Filters:
    if harness is not None and harness not in HARNESSES:
        raise ValueError(f"harness is one of {', '.join(HARNESSES)}, not {harness!r}")
    if work_dir is not None and not (isinstance(work_dir, str) and _rooted(work_dir)):
        raise ValueError(f"folder is an absolute path, not {work_dir!r}")
    if find is not None:
        if not isinstance(find, str) or len(find.strip()) < FIND_MIN:
            raise ValueError(f"find is text of {FIND_MIN} characters or more, "
                             f"not {find!r}")
        find = find.strip().lower()
    if project is not None:
        if not isinstance(project, str) or not project:
            raise ValueError(f"project is a project's key, not {project!r}")
        if for_paths is None:
            raise ValueError("the project filter needs projects' read API to say which "
                             "project holds each folder")
    if typed is not None and not isinstance(typed, Mapping):
        raise ValueError(f"typed is a mapping of (harness, session) to a time and a line, "
                         f"not {type(typed).__name__}")
    return _Filters(harness, _number("since", since), _number("until", until),
                    _work_dir(work_dir), find, project, for_paths, typed)


def _work_dir(path: str | None) -> str | None:
    """A folder as it is compared and counted: without the slashes at its end. None for
    no folder."""
    if not path:
        return None
    drive = _windows_drive(path)
    if not drive:
        return path.rstrip("/") or "/"
    kept = path.rstrip("/\\")
    return kept if len(kept) > len(drive) else path[:len(drive) + 1]


def _windows_drive(path: str) -> str:
    """The drive (`C:`) or share of a path in Windows' form, else an empty text; a path
    that starts with `/` is in POSIX's form."""
    return "" if path.startswith("/") else ntpath.splitdrive(path)[0]


def _rooted(path: str) -> bool:
    """Whether `path` is absolute in POSIX's form or Windows'."""
    if path.startswith("/"):
        return True
    drive = _windows_drive(path)
    return bool(drive) and (path[len(drive):].startswith(("/", "\\")) or drive[:2] == "\\\\")


def _local_work_dir(where: str | None, held_in: str, checked: dict[str, bool]) -> str | None:
    """`where` when it belongs on this machine's folder list, else None. For a `live`
    root every folder is kept without a stat; for any other root `os.path.isdir` is
    checked once per distinct folder."""
    if not where:
        return None
    if held_in == LIVE:
        return where
    exists = checked.get(where)
    if exists is None:
        exists = os.path.isdir(where)
        checked[where] = exists
    return where if exists else None


def _in_time(entry: Entry, f: _Filters) -> bool:
    if f.since is None and f.until is None:
        return True
    changed = entry.changed
    if changed is None:
        return False
    return ((f.since is None or changed >= f.since)
            and (f.until is None or changed < f.until))


def _found(cat: Catalog, entry: Entry, work_dir: str | None, needle: str) -> bool:
    """Whether `find`'s text, `needle`, finds the entry: its id starts with it, or the last
    segment of its folder or the name typed for it in the harness (a row's `name`)
    contains it, without regard to case. The name is asked for last, and only of a
    Claude Code session, the one harness whose sessions have one."""
    if _matches_name(entry.session, work_dir, None, needle):
        return True
    if entry.harness != CLAUDE:
        return False
    name = cat.facts(entry).name
    return name is not None and needle in name.lower()


def _matches_name(session: str, work_dir: str | None, name: str | None,
                  needle: str) -> bool:
    if session.lower().startswith(needle):
        return True
    if work_dir and _windows_drive(work_dir):
        work_dir = work_dir.replace("\\", "/")
    if work_dir and needle in work_dir.rstrip("/").rsplit("/", 1)[-1].lower():
        return True
    return name is not None and needle in name.lower()


def _pool(cat: Catalog, gathered: Gathered, f: _Filters, *,
          work_dir: bool = True) -> list[Entry]:
    """The entries that pass every filter but the harness (and, with `folder` false, the
    folder), in the list's order."""
    return _sift(cat, gathered, f, work_dir=work_dir)[0]


def _sift(cat: Catalog, gathered: Gathered, f: _Filters, *,
          work_dir: bool = True) -> tuple[list[Entry], set[tuple[str, str]]]:
    """`_pool`'s entries, and the keys of those among them that passed `find` by a
    prompt alone (`typed`), not by their id, folder or name."""
    pool = [e for e in gathered.entries if _in_time(e, f)]
    by_work_dir = f.work_dir if work_dir else None
    by_prompt: set[tuple[str, str]] = set()
    if by_work_dir is None and f.find is None and f.project is None:
        return pool, by_prompt
    cat.read_heads()
    checked: dict[str, bool] = {}
    raw_wheres = []
    local_wheres = []
    for entry in pool:
        head = cat.kept_head(entry)
        where = _work_dir(head.work_dir) if head is not None else None
        raw_wheres.append(where)
        local_wheres.append(_local_work_dir(where, entry.held_in, checked))
    keys: Any = {}
    if f.project is not None:
        # One call, over the distinct folders on this machine, as `fold_projects` asks.
        work_dirs = sorted({where for where in local_wheres if where})
        keys = f.for_paths(work_dirs) if work_dirs else {}
    typed = f.typed or {}
    out = []
    for entry, raw_where, local_where in zip(pool, raw_wheres, local_wheres):
        if by_work_dir is not None and local_where != by_work_dir:
            continue
        is_typed = False
        if f.find is not None and not _found(cat, entry, raw_where, f.find):
            if (entry.harness, entry.session) not in typed:
                continue
            is_typed = True
        if f.project is not None and (not local_where or keys.get(local_where) != f.project):
            continue
        if is_typed:
            by_prompt.add((entry.harness, entry.session))
        out.append(entry)
    return out, by_prompt


def _of(pool: Sequence[Entry], harness: str | None) -> list[Entry]:
    return list(pool) if harness is None else [e for e in pool if e.harness == harness]


# --- places and days --------------------------------------------------------------------------

def position(entry: Entry) -> str:
    """The entry's place in the list, as a `before`."""
    return f"{entry.changed_ns or 0}:{entry.harness}:{entry.session}"


def parse_position(before: Any) -> tuple[int, str, str]:
    """A `before` as an `Entry.order`. Raises ValueError for one that does not parse."""
    if isinstance(before, str):
        parts = before.split(":", 2)
        if (len(parts) == 3 and parts[0].isascii() and parts[0].isdigit()
                and parts[1] in HARNESSES and parts[2]):
            return (-int(parts[0]), parts[1], parts[2])
    raise ValueError(f"{BEFORE_IS}; {before!r} is not one")


def _after(entries: Iterable[Entry], before: Any) -> list[Entry]:
    if before is None:
        return list(entries)
    place = parse_position(before)
    return [e for e in entries if e.order > place]


def shown_day(seconds: float) -> str:
    """The calendar date of a time in the time settings' zone, as `YYYY-MM-DD`."""
    return times.day(seconds)


def _day(entry: Entry) -> str:
    if entry.changed_ns is None:
        return UNDATED
    return shown_day(entry.changed_ns // 1_000_000_000)


def _is_day(group: Any) -> bool:
    if group == UNDATED:
        return True
    if not isinstance(group, str) or len(group) != 10:
        return False
    try:
        time.strptime(group, "%Y-%m-%d")
    except ValueError:
        return False
    return True


def _by_day(entries: Iterable[Entry]) -> list[tuple[str, list[Entry]]]:
    """Entries by their day, newest day first; the sessions with no change time last."""
    days: dict[str, list[Entry]] = {}
    for entry in entries:
        days.setdefault(_day(entry), []).append(entry)
    keys = sorted((k for k in days if k != UNDATED), reverse=True)
    if UNDATED in days:
        keys.append(UNDATED)
    return [(key, days[key]) for key in keys]


def _cutoff(now: float, recent_s: float) -> int:
    if isinstance(recent_s, bool) or not isinstance(recent_s, (int, float)):
        raise ValueError(f"recent_s is a number of seconds, not {recent_s!r}")
    return int((now - recent_s) * 1_000_000_000)


def _program(cat: Catalog, entry: Entry) -> bool:
    head = cat.kept_head(entry)
    return head is not None and head.by_program is True


def _split_recent(cat: Catalog, entries: Sequence[Entry], cutoff: int
                  ) -> tuple[list[Entry], list[Entry]]:
    """`entries` as the ones in `recent` and the rest, each in the list's order. Reads
    the heads of the sessions that changed since `cutoff`."""
    fresh = [e for e in entries if e.changed_ns is not None and e.changed_ns >= cutoff]
    cat.read_heads(fresh)
    recent = [e for e in fresh if not _program(cat, e)]
    inside = {(e.harness, e.session) for e in recent}
    return recent, [e for e in entries if (e.harness, e.session) not in inside]


def _split_kinds(cat: Catalog, entries: Sequence[Entry]
                 ) -> tuple[list[Entry], list[Entry]]:
    """A day's entries as the main list's and the ones a program started. Reads their
    heads."""
    cat.read_heads(entries)
    main, program = [], []
    for entry in entries:
        (program if _program(cat, entry) else main).append(entry)
    return main, program


# --- rows ---------------------------------------------------------------------------------------

def _said(said: Said | None, *, prompt: bool) -> dict[str, Any] | None:
    """A row's `activity` (`{at, who, text}`) or its `prompt` (`{at, text, truncated}`)."""
    if said is None:
        return None
    if prompt:
        return {"at": said.at, "text": said.text, "truncated": said.truncated}
    return {"at": said.at, "who": said.who, "text": said.text}


def _typed(typed: Mapping[tuple[str, str], Any], harness: str,
           session: str) -> dict[str, Any] | None:
    """A row's `typed`: `{at, text}`, the time and line of the session's newest matching
    prompt, read by position; None when no prompt of it matched."""
    line = typed.get((harness, session))
    return None if line is None else {"at": line[0], "text": line[1]}


def _row(cat: Catalog, entry: Entry, cutoff: int, details: Details | None = None, *,
         typed: Mapping[tuple[str, str], Any] | None = None) -> dict[str, Any]:
    if details is None:
        details = cat.details(entry)
    row = {
        "harness": entry.harness, "session": entry.session, "path": entry.path,
        "held_in": entry.held_in, "is_cloud": entry.is_cloud, "link": entry.link,
        "gaps": list(entry.gaps),
        "changed": entry.changed, "size": entry.size, "subagents": entry.subagents,
        "folder": details.work_dir, "started": details.started,
        "by_program": details.by_program, "name": details.name, "model": details.model,
        "activity": _said(details.activity, prompt=False),
        "prompt": _said(details.prompt, prompt=True),
        "recent": (details.by_program is not True and entry.changed_ns is not None
                   and entry.changed_ns >= cutoff),
    }
    if typed is not None:
        row["typed"] = _typed(typed, entry.harness, entry.session)
    return row


def _page(cat: Catalog, entries: Sequence[Entry], limit: int, cutoff: int, *,
          typed: Mapping[tuple[str, str], Any] | None = None
          ) -> tuple[list[dict[str, Any]], str | None]:
    """The first `limit` of `entries` as rows, and the place to ask for more after: None
    when the rows hold them all. With `typed`, each row carries its `typed`."""
    shown = entries[:limit]
    before = position(shown[-1]) if len(entries) > len(shown) and shown else None
    return [_row(cat, e, cutoff, typed=typed) for e in shown], before


def _day_group(cat: Catalog, key: str, entries: Sequence[Entry], cutoff: int, *,
               typed: Mapping[tuple[str, str], Any] | None = None) -> dict[str, Any]:
    main, program = _split_kinds(cat, entries)
    rows, before = _page(cat, main, DAY_ROWS, cutoff, typed=typed)
    return {"key": key, "count": len(main), "rows": rows, "before": before,
            "program": {"count": len(program)}}


# --- the list -----------------------------------------------------------------------------------

def _archive_order(row: archived.Session) -> tuple[int, str, str]:
    return (-round(row.file.at * 1_000_000_000), row.key.harness, row.file.session_id)


def _archive_row(row: archived.Session, work_dir: str | None,
                 typed: Mapping[tuple[str, str], Any] | None) -> dict[str, Any]:
    file = row.file
    harness = row.key.harness
    out = {
        "harness": harness, "session": file.session_id,
        "path": str(Path(row.key.root) / file.path), "held_in": ARCHIVE,
        "is_cloud": False, "link": None, "gaps": [], "changed": file.at,
        "size": file.size, "subagents": file.subagents, "folder": work_dir,
        "started": file.started, "by_program": (None if file.by_program is None
                                               else bool(file.by_program)),
        "name": file.name,
        "model": file.model, "activity": None, "prompt": None, "recent": False,
        "not_downloaded": bool(file.not_downloaded),
    }
    if typed is not None:
        out["typed"] = _typed(typed, harness, file.session_id)
    return out


def archived_rows(snapshot: archived.Snapshot, *, before: str | None = None,
                  kind: str = MAIN, harness: str | None = None, since: float | None = None,
                  until: float | None = None, work_dir: str | None = None,
                  find: str | None = None, project: str | None = None,
                  for_paths: Any = None,
                  typed: Mapping[tuple[str, str], Any] | None = None) -> dict[str, Any]:
    """Filter and page the stored facts without consulting the archive folders."""
    f = _filters(harness, since, until, work_dir, find, project, for_paths, typed)
    if kind not in (MAIN, PROGRAM):
        raise ValueError(f"kind is {MAIN} or {PROGRAM}, not {kind!r}")
    place = None if before is None else parse_position(before)
    matches = f.typed or {}
    selected: list[tuple[archived.Session, str | None]] = []
    for row in snapshot.rows:
        file = row.file
        if f.harness is not None and row.key.harness != f.harness:
            continue
        if (f.since is not None and file.at < f.since
                or f.until is not None and file.at >= f.until):
            continue
        raw_where = _work_dir(file.work_dir)
        where = raw_where if file.work_dir_exists else None
        if f.work_dir is not None and where != f.work_dir:
            continue
        if (f.find is not None and (row.key.harness, file.session_id) not in matches
                and not _matches_name(file.session_id, raw_where, file.name, f.find)):
            continue
        selected.append((row, where))
    if f.project is not None:
        work_dirs = sorted({where for _, where in selected if where})
        keys = f.for_paths(work_dirs) if work_dirs else {}
        selected = [(row, where) for row, where in selected if where and
                    keys.get(where) == f.project]
    program = sum(bool(row.file.by_program) for row, _ in selected)
    want_program = kind == PROGRAM
    selected = [(row, where) for row, where in selected
                if bool(row.file.by_program) == want_program]
    count = len(selected)
    oldest = selected[-1][0].file.at if selected else None
    if place is not None:
        selected = [(row, where) for row, where in selected if _archive_order(row) > place]
    shown = selected[:MORE_ROWS]
    next_before = None
    if len(selected) > len(shown):
        negative_ns, harness, session = _archive_order(shown[-1][0])
        next_before = f"{-negative_ns}:{harness}:{session}"
    return {
        "count": count, "oldest": oldest,
        "rows": [_archive_row(row, where, f.typed) for row, where in shown],
        "before": next_before, "compressed": len(snapshot.compressed),
        "program": {"count": program},
    }


def _catalog(cat: Catalog | None) -> Catalog:
    return catalog_module.shared() if cat is None else cat


def _now(now: float | None) -> float:
    return time.time() if now is None else float(now)


def _counted(cat: Catalog, f: _Filters, now: float
             ) -> tuple[dict[str, Any], list[Entry], set[tuple[str, str]]]:
    """What every list answers before its rows (`now`, `today`, the counts, the roots
    that failed), the entries under the filters, in the list's order, and the keys of
    those that passed `find` by a prompt alone."""
    gathered = cat.gather()
    pool, by_prompt = _sift(cat, gathered, f)
    entries = _of(pool, f.harness)
    counts = Counter(e.harness for e in pool)
    return {
        "now": now, "today": shown_day(now), "all": len(gathered.entries),
        "total": len(entries), "unreadable": gathered.unreadable,
        "roots": [{"harness": r.harness, "root": r.root, "reason": r.reason,
                   "parts": r.parts} for r in gathered.roots],
        "harnesses": [{"harness": h, "count": counts[h]} for h in gathered.listed],
    }, entries, by_prompt


def _split_typed(entries: Sequence[Entry], by_prompt: set[tuple[str, str]]
                 ) -> tuple[list[Entry], list[Entry]]:
    """`entries` as those `find` matched by id, folder or name and those it matched by a
    prompt alone, each in the list's order."""
    found, typed = [], []
    for entry in entries:
        (typed if (entry.harness, entry.session) in by_prompt else found).append(entry)
    return found, typed


def list_sessions(cat: Catalog | None = None, *, recent_s: float,
                  now: float | None = None, harness: str | None = None,
                  since: float | None = None, until: float | None = None,
                  work_dir: str | None = None, find: str | None = None,
                  project: str | None = None, for_paths: Any = None,
                  typed: Mapping[tuple[str, str], Any] | None = None) -> dict[str, Any]:
    """The list: its counts and its groups, with the first rows of each (see the module).

    `cat` is the catalog to read through (the process's own when None); `now` is the time
    the answer is cut at, in epoch seconds (the clock's when None). The answer:

    * `now`; `today`, the date of `now` in the time settings' zone, as `YYYY-MM-DD`.
    * `all`, the sessions before the filters, and `total`, the ones after them; both
      count sessions of both kinds.
    * `unreadable`, the compressed Codex rollouts left out, None when Codex's root was
      not listed.
    * `roots`: `{harness, root, reason, parts}` per harness whose root was not read
      whole. `reason` says why a root could not be listed, and `parts` is then None.
      For a root that was listed, `reason` is None and `parts` is how many folders and
      files under it could not be listed: their sessions are in no count of the answer,
      so `all`, `total` and that harness's count are short by them.
    * `harnesses`: `{harness, count}` for each harness whose root was listed, counted
      under every filter but the harness. A harness that is not on the machine (its root
      is the default one and does not exist) is in neither `roots` nor `harnesses`; one
      whose root failed is in `roots` alone. With no harness there and nothing failing,
      `all` is 0 and both are empty.
    * `groups`, in order. With no `find`: `recent` as `{key, count, rows, before}`; each
      day as `{key, count, rows, before, program}`, where `count` and `rows` are the
      sessions started in a terminal and `program` is `{count}`; then, when any session
      is left, `earlier` as `{key, count, oldest, before}` with `oldest` the oldest change
      time in it. With `find`: `found` alone, as `{key, count, rows, before}`; with
      `typed` too, `found` and then `typed`, each so, `typed` holding the sessions that
      matched by a prompt alone (see the module's "Prompt matches"). A `before` is None
      when the rows hold the whole group.

    A row is `{harness, session, path, changed, size, subagents, folder, started,
    by_program, name, model, activity, prompt, recent}`: `subagents` is how many the
    session has, None where its subagents folder could not be listed; `activity` is
    `{at, who, text}` or None, the newest thing said in the last turn, whoever said it
    (`who` is `you`, `agent` or None), its text the first 300 bytes of the message;
    `prompt` is `{at, text, truncated}` or None, the newest message of the whole session
    that the record marks as typed by a person and nothing else (see the module), its
    text cut at 64 KiB with `truncated` saying so (the catalog keeps no more of it); and
    `recent` is true for a session not started by
    a program that changed within `recent_s` of `now`. With `typed`, a row also carries
    `typed`, `{at, text}` from `typed`'s time and line for the session, or None. A session
    with no change time sorts last and is counted in `earlier`.

    Raises ValueError for a filter that is not one."""
    cat = _catalog(cat)
    f = _filters(harness, since, until, work_dir, find, project, for_paths, typed)
    typed = f.typed
    now = _now(now)
    cutoff = _cutoff(now, recent_s)
    answer, entries, by_prompt = _counted(cat, f, now)
    if f.find is not None:
        if typed is None:
            rows, before = _page(cat, entries, FOUND_ROWS, cutoff)
            answer["groups"] = [{"key": FOUND, "count": len(entries), "rows": rows,
                                 "before": before}]
            return answer
        answer["groups"] = []
        for key, es in zip((FOUND, TYPED), _split_typed(entries, by_prompt)):
            rows, before = _page(cat, es, FOUND_ROWS, cutoff, typed=typed)
            answer["groups"].append({"key": key, "count": len(es), "rows": rows,
                                     "before": before})
        return answer
    recent, rest = _split_recent(cat, entries, cutoff)
    rows, before = _page(cat, recent, RECENT_ROWS, cutoff, typed=typed)
    groups: list[dict[str, Any]] = [{"key": RECENT, "count": len(recent), "rows": rows,
                                     "before": before}]
    days = _by_day(rest)
    shown = [day for day in days if day[0] != UNDATED][:DAYS]
    later = [e for key, es in days[len(shown):] for e in es]
    groups += [_day_group(cat, key, es, cutoff, typed=typed) for key, es in shown]
    if later:
        times = [e.changed for e in later if e.changed is not None]
        last = max((e for _, es in shown for e in es), key=lambda e: e.order,
                   default=None)
        groups.append({"key": EARLIER, "count": len(later),
                       "oldest": min(times) if times else None,
                       "before": None if last is None else position(last)})
    answer["groups"] = groups
    return answer


def newest_sessions(cat: Catalog | None = None, *, recent_s: float,
                    now: float | None = None, limit: int = NEWEST_ROWS,
                    harness: str | None = None, since: float | None = None,
                    until: float | None = None, work_dir: str | None = None
                    ) -> dict[str, Any]:
    """The sessions under the filters as one run, of both kinds, newest change first,
    with no groups: what `list_sessions` answers before its groups (`now`, `today`,
    `all`, `total`, `unreadable`, `roots`, `harnesses`), then `rows`, the first `limit`
    of them as a list's rows, and `before`, the place after them, None when `rows` holds
    them all. Beyond the Codex heads every gather reads, it reads the head, the last
    turn and the prompt of the rows it returns and of no other session, unless `work_dir`
    is asked.

    Raises ValueError for a filter that is not one, and for a `limit` under 1."""
    cat = _catalog(cat)
    f = _filters(harness, since, until, work_dir, None)
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        raise ValueError(f"limit is a number of sessions, 1 or more, not {limit!r}")
    now = _now(now)
    answer, entries, _ = _counted(cat, f, now)
    answer["rows"], answer["before"] = _page(cat, entries, limit,
                                             _cutoff(now, recent_s))
    return answer


def more_sessions(cat: Catalog | None = None, *, group: str, recent_s: float,
                  kind: str | None = None, before: str | None = None,
                  now: float | None = None, harness: str | None = None,
                  since: float | None = None, until: float | None = None,
                  work_dir: str | None = None, find: str | None = None,
                  project: str | None = None, for_paths: Any = None,
                  typed: Mapping[tuple[str, str], Any] | None = None) -> dict[str, Any]:
    """The next rows of a group of the list, under the same filters.

    `group` is `recent`, `found`, `typed` (with `typed` and `find`), a day's key
    (`YYYY-MM-DD`, or `undated`) or `earlier`. `before` is the place to go on from, as an
    answer gave it; None starts at the group's first session. With `typed`, `found` and
    `typed` are the groups of `list_sessions` with it, and each row carries its `typed`.

    * `recent`, a day, `found`, `typed`: `{group, kind, rows, before}`, the next 30 rows
      and the place after them, None when none is left. `kind` is `main` (the default) or
      `program`; `program` is a day's alone and answers the sessions a program started
      that day. For `found` and `typed`, whose rows are of both kinds, `kind` is None.
    * `earlier`: `{groups, before, left}`: the next older days, as many as hold 30
      sessions of either kind between them, each in the list's day shape; `left` is how
      many sessions remain after them, and `before` the place to go on from, None when
      none remain. The sessions with no change time come last, as the day `undated`.

    Raises ValueError for a `before` that does not parse, a group or kind that is not
    one, `found` or `typed` without `find`, and any other group with it."""
    cat = _catalog(cat)
    f = _filters(harness, since, until, work_dir, find, project, for_paths, typed)
    typed = f.typed
    if before is not None:
        parse_position(before)
    if kind is not None and kind not in (MAIN, PROGRAM):
        raise ValueError(f"kind is {MAIN} or {PROGRAM}, not {kind!r}")
    if typed is None:
        if not (group in (RECENT, FOUND, EARLIER) or _is_day(group)):
            raise ValueError(f"group is {RECENT}, {FOUND}, {EARLIER}, {UNDATED} or a day "
                             f"as YYYY-MM-DD, not {group!r}")
    elif not (group in (RECENT, FOUND, TYPED, EARLIER) or _is_day(group)):
        raise ValueError(f"group is {RECENT}, {FOUND}, {TYPED}, {EARLIER}, {UNDATED} or a "
                         f"day as YYYY-MM-DD, not {group!r}")
    if kind == PROGRAM and not _is_day(group):
        raise ValueError(f"only a day has rows of kind {PROGRAM}, not {group}")
    if typed is None and (group == FOUND) != (f.find is not None):
        raise ValueError(f"{FOUND} is the one group of a list with `find`")
    if typed is not None and (group in (FOUND, TYPED)) != (f.find is not None):
        raise ValueError(f"{FOUND} and {TYPED} are the groups of a list with `find`")
    cutoff = _cutoff(_now(now), recent_s)
    pool, by_prompt = _sift(cat, cat.gather(), f)
    entries = _of(pool, f.harness)

    if group in (FOUND, TYPED):
        if typed is not None:
            found, by_typed = _split_typed(entries, by_prompt)
            entries = found if group == FOUND else by_typed
        rows, after = _page(cat, _after(entries, before), MORE_ROWS, cutoff, typed=typed)
        return {"group": group, "kind": None, "rows": rows, "before": after}
    recent, rest = _split_recent(cat, entries, cutoff)
    if group == RECENT:
        rows, after = _page(cat, _after(recent, before), MORE_ROWS, cutoff, typed=typed)
        return {"group": group, "kind": MAIN, "rows": rows, "before": after}
    if group == EARLIER:
        older = _after(rest, before)
        taken: list[tuple[str, list[Entry]]] = []
        held = 0
        for key, es in _by_day(older):
            if held >= EARLIER_SESSIONS:
                break
            taken.append((key, es))
            held += len(es)
        left = len(older) - held
        last = max((e for _, es in taken for e in es), key=lambda e: e.order,
                   default=None)
        return {"groups": [_day_group(cat, key, es, cutoff, typed=typed)
                           for key, es in taken],
                "before": position(last) if left and last is not None else None,
                "left": left}
    main, program = _split_kinds(cat, [e for e in rest if _day(e) == group])
    kind = kind or MAIN
    rows, after = _page(cat, _after(program if kind == PROGRAM else main, before),
                        MORE_ROWS, cutoff, typed=typed)
    return {"group": group, "kind": kind, "rows": rows, "before": after}


def list_work_dirs(cat: Catalog | None = None, *, harness: str | None = None,
                 since: float | None = None, until: float | None = None,
                 find: str | None = None, limit: int = WORK_DIRS_MAX,
                 project: str | None = None, for_paths: Any = None,
                 typed: Mapping[tuple[str, str], Any] | None = None) -> dict[str, Any]:
    """The folders the sessions under the filters ran in: `{folders, more}`.

    `folders` is `{folder, count, changed}` per folder, `count` its sessions of both
    kinds and `changed` the newest change among them, newest first, at most `limit`; a
    folder is named without the slashes at its end, as the `folder` filter compares it;
    `more` is how many folders were left off. A session whose head names no folder is in
    no folder's count. With `typed`, `find` counts the prompt matches in (the module's
    "Prompt matches"). Reads every session's head not read yet.

    Raises ValueError for a filter that is not one."""
    cat = _catalog(cat)
    f = _filters(harness, since, until, None, find, project, for_paths, typed)
    counts, newest = _work_dir_counts(cat, f)
    order = sorted(counts, key=lambda where: (-newest.get(where, -1), where))
    return {"folders": [{"folder": where, "count": counts[where],
                         "changed": (newest[where] / 1_000_000_000
                                     if where in newest else None)}
                        for where in order[:limit]],
            "more": max(0, len(order) - limit)}


def _work_dir_counts(cat: Catalog, f: _Filters) -> tuple[Counter[str], dict[str, int]]:
    """How many sessions under the filters (all but the folder) ran in each folder, and
    the newest change among them in nanoseconds, by folder. A session whose head names
    no folder is in neither."""
    gathered = cat.gather()
    cat.read_heads()
    entries = _of(_pool(cat, gathered, f, work_dir=False), f.harness)
    counts: Counter[str] = Counter()
    newest: dict[str, int] = {}
    checked: dict[str, bool] = {}
    for entry in entries:
        head = cat.kept_head(entry)
        where = _work_dir(head.work_dir) if head is not None else None
        where = _local_work_dir(where, entry.held_in, checked)
        if not where:
            continue
        counts[where] += 1
        if entry.changed_ns is not None and entry.changed_ns > newest.get(where, -1):
            newest[where] = entry.changed_ns
    return counts, newest


def list_projects(cat: Catalog | None = None, *, for_paths: Any,
                  harness: str | None = None, since: float | None = None,
                  until: float | None = None, find: str | None = None,
                  project: str | None = None,
                  typed: Mapping[tuple[str, str], Any] | None = None
                  ) -> list[dict[str, Any]]:
    """The projects the sessions under the filters ran in: `{key, count, changed}` for
    each project that holds the folder of one of them, `count` its sessions of both
    kinds and `changed` the newest change among them (None when none has one), newest
    first, then by key. Every such project is listed.

    `for_paths` is projects' read API's, as `fold_projects` takes it: this module never
    decides which project holds a folder. It is called once over the distinct folders,
    and once more for the `project` filter. A session whose head names no folder is in
    no project. With `typed`, `find` counts the prompt matches in, as `list_work_dirs`
    does. Reads every session's head not read yet.

    Raises ValueError for a filter that is not one, and whatever `for_paths` raises."""
    cat = _catalog(cat)
    f = _filters(harness, since, until, None, find, project,
                 for_paths if project is not None else None, typed)
    counts, newest = _work_dir_counts(cat, f)
    keys = for_paths(sorted(counts)) if counts else {}
    held: Counter[str] = Counter()
    held_newest: dict[str, int] = {}
    for where, n in counts.items():
        key = keys.get(where)
        if key is None:
            continue
        held[key] += n
        if where in newest and newest[where] > held_newest.get(key, -1):
            held_newest[key] = newest[where]
    order = sorted(held, key=lambda key: (-held_newest.get(key, -1), key))
    return [{"key": key, "count": held[key],
             "changed": (held_newest[key] / 1_000_000_000
                         if key in held_newest else None)}
            for key in order]


def projects_of(rows: Sequence[dict[str, Any]], for_paths: Any) -> list[str | None]:
    """For each of `rows` (a list's rows, each with its `folder`), the key of the project
    that holds its folder, in the rows' order: None for a row whose folder was not read,
    for a non-live row whose folder does not exist on this machine, and for one no project
    holds. A folder is asked for without the slashes at its end, as the `folder` filter
    compares it. `for_paths` (projects' read API's) is called once over the distinct
    folders, and not at all when no row has one.

    Raises whatever `for_paths` raises."""
    checked: dict[str, bool] = {}
    wheres = [_local_work_dir(_work_dir(row.get("folder")), row.get("held_in") or LIVE, checked)
              for row in rows]
    asked = sorted({where for where in wheres if where})
    keys = for_paths(asked) if asked else {}
    return [keys.get(where) if where else None for where in wheres]


def claim(entry: Entry) -> str:
    """The session as another module names it: `<harness>/<session id>`, the id being
    the one the harness writes for it (a Codex thread id, which its rollout file is
    named by)."""
    return f"{entry.harness}/{entry.session}"


def fold_projects(cat: Catalog | None = None, *, for_paths: Any, recent_s: float,
                  now: float | None = None,
                  limit: int = LOOSE_DIRS_MAX) -> dict[str, Any]:
    """The sessions folded into projects by their folders: `{projects, folders, more,
    roots}`.

    `for_paths` takes the distinct folders the sessions ran in and answers, for each, the
    key of the project it is in or None (projects' read API's `for_paths`); this module
    never decides which project holds a folder. It is called once.

    `projects` is `{key, at, all, week, recent}` for each project that holds a session,
    by key: `at` the newest change among its sessions (None when none has a change
    time), `all` how many sessions it holds, `week` and `recent` the claims (`claim`) of
    its sessions changed within `WEEK_S` and within `recent_s` of `now`, newest first.
    A session a program started is in `at` and `all` and never in `week` or `recent`,
    as it is never in a list's `recent`.

    `folders` is `{folder, at, week}` for each folder no project holds where a session
    not started by a program changed within `WEEK_S`: `at` as a project's, `week` how
    many such sessions; newest `at` first, at most `limit`, and `more` how many were
    left off. A session whose head names no folder is in neither. Reads every session's
    head not read yet.

    `roots` is `{harness, root, reason, parts, lost}` per harness whose root was not read
    whole, as a list's `roots` says, with `lost` the catalog's (`Unread.lost`) as
    `{path, reason}`: where a root could not be listed (`reason` set), none of its
    sessions is in `projects` or `folders`; where `lost` names a folder or a file, the
    sessions in it are in neither. Either way some counts are short. A harness that is
    not on the machine is in no `roots`: it has no sessions.

    `unread` is `{harness, path, reason}` for each session whose head could not be read:
    which folder it ran in is not known, so it is in neither and some count is short. A
    session whose file is gone since its root was listed is not one: it has no session
    left to count.

    Raises ValueError for a `recent_s` that is not a number, and whatever `for_paths`
    raises."""
    cat = _catalog(cat)
    now = _now(now)
    recent_cut, week_cut = _cutoff(now, recent_s), _cutoff(now, WEEK_S)
    gathered = cat.gather()
    cat.read_heads()
    by_dir: dict[str, list[tuple[Entry, bool]]] = {}
    unread: list[dict[str, Any]] = []
    checked: dict[str, bool] = {}
    for entry in gathered.entries:
        head = cat.kept_head(entry)
        if head is None:
            head = cat.head(entry)       # kept for an older listing of the file: read now
        if head is None:
            reason = _unopened(entry.path)
            if reason is not None:
                unread.append({"harness": entry.harness, "path": entry.path,
                               "reason": reason})
            continue
        where = _local_work_dir(_work_dir(head.work_dir), entry.held_in, checked)
        if where:
            by_dir.setdefault(where, []).append((entry, head.by_program is True))
    keys = for_paths(sorted(by_dir)) if by_dir else {}
    held: dict[str, list[tuple[Entry, bool]]] = {}
    loose: list[dict[str, Any]] = []
    for where, found in by_dir.items():
        key = keys.get(where)
        if key is not None:
            held.setdefault(key, []).extend(found)
            continue
        week = sum(1 for entry, program in found
                   if not program and _since(entry, week_cut))
        if week:
            loose.append({"folder": where, "at": _newest_at(found), "week": week})
    projects = []
    for key in sorted(held):
        found = sorted(held[key], key=lambda pair: pair[0].order)
        live = [entry for entry, program in found if not program]
        projects.append({
            "key": key, "at": _newest_at(found), "all": len(found),
            "week": [claim(e) for e in live if _since(e, week_cut)],
            "recent": [claim(e) for e in live if _since(e, recent_cut)]})
    loose.sort(key=lambda row: (-(row["at"] or -1.0), row["folder"]))
    return {"projects": projects, "folders": loose[:limit],
            "more": max(0, len(loose) - limit),
            "roots": [{"harness": r.harness, "root": r.root, "reason": r.reason,
                       "parts": r.parts,
                       "lost": [{"path": path, "reason": why} for path, why in r.lost]}
                      for r in gathered.roots],
            "unread": unread}


def _unopened(path: str) -> str | None:
    """Why a session's file whose head could not be read can't be opened; None when it
    is gone."""
    try:
        with open(path, "rb"):
            pass
    except FileNotFoundError:
        return None
    except OSError as exc:
        return exc.strerror or str(exc)
    return "its first lines could not be read"


def _since(entry: Entry, cut: int) -> bool:
    return entry.changed_ns is not None and entry.changed_ns >= cut


def _newest_at(found: Iterable[tuple[Entry, bool]]) -> float | None:
    times = [entry.changed_ns for entry, _ in found if entry.changed_ns is not None]
    return max(times) / 1_000_000_000 if times else None


# --- one session, opened ----------------------------------------------------------------------

def _spoken(record: Any) -> bool:
    """A message with text that is not the model's thinking and not a line the harness
    wrote in the model's place."""
    return (isinstance(record, Message) and not record.reasoning
            and bool(record.text.strip())
            and not (record.role == "assistant" and record.synthetic is True))


def _time(value: Any) -> float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    return None


def _label(value: Any) -> str | None:
    return value if isinstance(value, str) and value else None


def _reply(entry: Entry) -> dict[str, Any] | None:
    """The model's newest message of the last turn, when no user message of any kind
    follows it; None when there is none, or the turn could not be read."""
    try:
        records = window(entry.listed, turns=1).records
    except (Unreadable, OSError, ValueError):
        return None
    for record in reversed(records):
        if not _spoken(record):
            continue
        if record.role == "assistant":
            return {"at": _time(record.time), "text": record.text}
        if record.role == "user":
            return None
    return None


def _subagent(sub: Any) -> dict[str, Any]:
    """One subagent's line: its labels, its start from the head of its record, and from
    its last turn the time of its newest record and the text of its newest message."""
    out: dict[str, Any] = {"description": _label(sub.description),
                           "agent_type": _label(sub.agent_type), "started": None,
                           "last_at": None, "last": None}
    try:
        page = window(sub, turns=1)
    except (Unreadable, OSError, ValueError):
        return out
    for record in reversed(page.records):
        if out["last_at"] is None:
            out["last_at"] = _time(record.time)
        if out["last"] is None and _spoken(record):
            out["last"] = record.text
        if out["last_at"] is not None and out["last"] is not None:
            break
    try:
        out["started"] = _time(page.header.started)
    except (Unreadable, OSError, ValueError):
        pass
    return out


def _newest(entry: Entry, subs: Sequence[Any]) -> list[Any]:
    """A session's subagents, the one that changed last first: by its file's last
    change, or an OpenCode child's row's. One whose change could not be read comes after
    the others; ties and those go by path and id."""
    changed: dict[str, float] = {}
    if entry.harness == OPENCODE:
        from .opencode import Snapshot

        try:
            with Snapshot(entry.path) as snap:
                for child in snap.children(entry.session):
                    if _time(child.row.time_updated) is not None:
                        changed[child.agent_id] = child.row.time_updated
        except Unreadable:
            pass
    else:
        for sub in subs:
            try:
                changed[sub.agent_id] = os.stat(sub.source.path).st_mtime_ns
            except OSError:
                pass

    def place(sub: Any) -> tuple:
        at = changed.get(sub.agent_id)
        return (at is None, -(at or 0), sub.source.path, sub.agent_id)

    return sorted(subs, key=place)


def open_session(cat: Catalog | None = None, *, harness: str, session: str,
                 recent_s: float, now: float | None = None) -> dict[str, Any] | None:
    """One main session, opened: its row (as a list's), plus

    * `reply`: `{at, text}`, the model's newest message after the newest user message of
      any kind in the session's last turn; None when there is none. It says nothing of
      whether the session is working.
    * `subagents`: up to 8 of its subagents, the ones that changed last (a file's last
      change, an OpenCode child's row's), newest first, each
      `{description, agent_type, started, last_at, last}`: `started` from the head of its
      record, `last_at` the time of its newest record and `last` the text of its newest
      message. `more` is how many were not listed. Both are None when the session's
      subagents could not be listed; `more` alone is None when some of them could not
      be, since how many there are is then not known.
    * `resume`: `{command, folder}`, the harness's command for picking the session up
      again and the folder to run it in; `folder` is None where the command runs
      anywhere. None for a harness with no command, for one whose command must be
      run in the session's folder when that folder was not read, and for a session held
      in any root but a live one (a stored copy of a cloud session among them).
    * `prompts`: how many messages of the whole session its record says a person wrote
      (`writer` gives `person`). It is read with the row's `prompt`, so it is None where
      `prompt` is not read: every Codex and OpenCode session, whose records carry no
      such mark, and a session a program started; and where the read failed. The
      catalog keeps the count with the offset it was counted to, and reads a grown file
      on from there (`catalog`, "The prompt's read").
    * `start_hooks`: the opening hook records, in Codex's first turn through its
      first model response,
      oldest first, each `{time, event, label, outcome, text, text_bytes, truncated,
      unknown}` as a window's hook row has them (`Catalog.start_hooks`). None for an
      OpenCode session, whose record marks no hook result, and when the read failed.

    None when the catalog holds no such main session."""
    cat = _catalog(cat)
    cutoff = _cutoff(_now(now), recent_s)
    entry = next((e for e in cat.gather().entries
                  if e.harness == harness and e.session == session), None)
    if entry is None:
        return None
    return opened_row(cat, entry, cutoff)


def opened_row(cat: Catalog, entry: Entry, cutoff: int) -> dict[str, Any]:
    """The opened row from an entry whose source has already been found."""
    details = cat.details(entry)
    row = _row(cat, entry, cutoff, details)
    if entry.held_in == ARCHIVE:
        row["recent"] = False
    row["prompts"] = details.prompts
    row["start_hooks"] = cat.start_hooks(entry)
    row["reply"] = _reply(entry)
    listing = subagents(entry.listed)
    if listing.state in (LISTED, NONE):
        row["subagents"] = [_subagent(s) for s in
                            _newest(entry, listing.entries)[:SUBAGENTS_MAX]]
        row["more"] = (None if listing.unreadable_parts
                       else max(0, len(listing.entries) - SUBAGENTS_MAX))
    else:
        row["subagents"] = None
        row["more"] = None
    row["resume"] = (resume(entry.harness, entry.session, details.work_dir, entry.path)
                     if entry.held_in == LIVE else None)
    return row


# --- names by key -----------------------------------------------------------------------------

def name_sessions(cat: Catalog | None, keys: Iterable[Sequence[Any]]) -> dict[str, Any]:
    """What names each of some sessions: `{sessions, roots}`.

    `keys` is at most 200 `(harness, session)` pairs; `cat` is the catalog to read
    through (the process's own when None).

    * `sessions`: `{harness, session, name, folder, started}` for each pair the catalog
      lists as a main session, in the order asked; a pair asked twice is answered twice.
      `name` is the name a list's row carries, read by the same code: the name typed for
      the session in the harness, and None for a Codex or an OpenCode session and for
      one that has only a title the harness made up. `folder` and `started` are the ones
      the head of the session's record gives. Each of the three is None where it was not
      read, as for a session whose file cannot be read.
    * A pair the catalog does not list has no item: a session whose record is gone, a
      compressed Codex rollout, a subagent, a Codex thread another thread spawned, a
      session id that is not text.
    * `roots`: `{harness, root, reason}` for each harness whose root was not listed
      whole, as a list's `roots` names them: `reason` says why a root could not be
      listed, and is None for a root that was listed but for some folders or files
      under it. A pair of such a harness with no item was not looked for everywhere; a
      pair with no item whose harness is not in `roots` is held by no root.

    Of each session it answers it reads the head and one turn, the last, and no turn
    before it; no turn of a Codex or an OpenCode session. Nothing is read of a pair it
    does not answer beyond the roots' listing.

    Raises ValueError for more than 200 pairs, for a key that is not a pair, and for a
    harness that is not one, before anything is read. It never raises for a session that
    cannot be read."""
    pairs = []
    for key in keys:
        if isinstance(key, (str, bytes)) or not isinstance(key, Sequence) or len(key) != 2:
            raise ValueError(f"a key is a (harness, session) pair, not {key!r}")
        harness, session = key
        if not isinstance(harness, str) or harness not in HARNESSES:
            raise ValueError(f"harness is one of {', '.join(HARNESSES)}, "
                             f"not {harness!r}")
        pairs.append((harness, session))
        if len(pairs) > FACTS_MAX:
            raise ValueError(f"keys is at most {FACTS_MAX} (harness, session) pairs")
    cat = _catalog(cat)
    gathered = cat.gather()
    wanted = {pair for pair in pairs if isinstance(pair[1], str)}
    held = {(e.harness, e.session): e for e in gathered.entries
            if (e.harness, e.session) in wanted}
    sessions = []
    for pair in pairs:
        entry = held.get(pair) if isinstance(pair[1], str) else None
        if entry is None:
            continue
        facts = cat.facts(entry)
        sessions.append({"harness": entry.harness, "session": entry.session,
                         "held_in": entry.held_in,
                         "name": facts.name, "folder": facts.work_dir,
                         "started": facts.started})
    return {"sessions": sessions,
            "roots": [{"harness": r.harness, "root": r.root, "reason": r.reason}
                      for r in gathered.roots]}


def named_sessions(cat: Catalog | None = None, *, limit: int = NAMED_MAX
                   ) -> list[dict[str, str]]:
    """The names typed for the newest sessions: `{claim, name}` for each of the `limit`
    Claude Code main sessions in their live root that changed most recently and has a
    name, newest change first. `claim` is the session's claim (`claim`) and `name` the
    name a list's row carries, read by the same code (`Catalog.facts`), so a session is
    named the same wherever it is shown.

    Only Claude Code sessions are read, since a Codex or an OpenCode record holds no name
    sessions reads; a session held elsewhere (an archive, an upload, Cowork) is not a
    running one and is left out. Of each session it reads the head and one turn, the last,
    and keeps the name while the file's size and mtime stand. It never raises for a session
    that cannot be read: that session has no name."""
    cat = _catalog(cat)
    newest = [entry for entry in cat.gather().entries
              if entry.harness == CLAUDE and entry.held_in == LIVE][:max(limit, 0)]
    named = []
    for entry in newest:
        name = cat.facts(entry).name
        if name:
            named.append({"claim": claim(entry), "name": name})
    return named


# --- the reads other modules call -------------------------------------------------------------

def _recent(recent_s: float | None) -> float:
    if recent_s is not None:
        return recent_s
    from . import settings

    return settings.recent_s()


def sessions_list(*, recent_s: float | None = None, now: float | None = None,
                  harness: str | None = None, since: float | None = None,
                  until: float | None = None, work_dir: str | None = None,
                  find: str | None = None) -> dict[str, Any]:
    """The list of sessions as plain data: `list_sessions` says what it answers.

    `recent_s` is how many seconds after its last change a session counts as active
    recently; None takes the setting `list.recent_s`, and then a config file that cannot
    be read raises `moxi.config.ConfigError`.

    It takes no cache from its caller. It reads the roots this process's environment and
    sessions' config name, through one catalog this process keeps while it lives. A page
    server answers from the catalog its own process has filled; a caller in another
    process shares none of that and pays its own cold reads on its first call: each
    root's listing, every Codex head, and the head, the last turn and the prompt of
    what it answers. Later calls in the same process reuse them."""
    return list_sessions(None, recent_s=_recent(recent_s), now=now, harness=harness,
                         since=since, until=until, work_dir=work_dir, find=find)


def sessions_more(*, group: str, recent_s: float | None = None, kind: str | None = None,
                  before: str | None = None, now: float | None = None,
                  harness: str | None = None, since: float | None = None,
                  until: float | None = None, work_dir: str | None = None,
                  find: str | None = None) -> dict[str, Any]:
    """The next rows of one group of the list: `more_sessions` says what it answers.
    `recent_s`, the roots read and the cold reads are as `sessions_list` says. Pass the
    list answer's `now` so the groups are cut where that list cut them."""
    return more_sessions(None, group=group, recent_s=_recent(recent_s), kind=kind,
                         before=before, now=now, harness=harness, since=since,
                         until=until, work_dir=work_dir, find=find)


def sessions_newest(*, recent_s: float | None = None, now: float | None = None,
                    limit: int = NEWEST_ROWS, harness: str | None = None,
                    since: float | None = None, until: float | None = None,
                    work_dir: str | None = None) -> dict[str, Any]:
    """The sessions as one run, newest change first, with no groups: `newest_sessions`
    says what it answers. `recent_s`, the roots read and the cold reads are as
    `sessions_list` says."""
    return newest_sessions(None, recent_s=_recent(recent_s), now=now, limit=limit,
                           harness=harness, since=since, until=until, work_dir=work_dir)


def session_dirs(*, harness: str | None = None, since: float | None = None,
                     until: float | None = None, find: str | None = None,
                     limit: int = WORK_DIRS_MAX) -> dict[str, Any]:
    """The folders the sessions ran in: `list_work_dirs` says what it answers. The roots
    read are as `sessions_list` says; this read's cold cost is the head of every
    session."""
    return list_work_dirs(None, harness=harness, since=since, until=until, find=find,
                        limit=limit)


def session_opened(*, harness: str, session: str, recent_s: float | None = None,
                   now: float | None = None) -> dict[str, Any] | None:
    """One main session, opened: `open_session` says what it answers. `recent_s`, the
    roots read and the cold reads are as `sessions_list` says. Its reply and its
    subagents are read at each call and not kept."""
    return open_session(None, harness=harness, session=session,
                        recent_s=_recent(recent_s), now=now)


def session_facts(keys: Iterable[Sequence[Any]]) -> dict[str, Any]:
    """What names each of up to 200 sessions, asked for as `(harness, session)` pairs:
    `{sessions: [{harness, session, name, folder, started}], roots: [{harness, root,
    reason}]}`. `name_sessions` says what it answers and what it raises. The roots read
    are as `sessions_list` says. Its cold cost is each root's listing and every Codex
    head, then the head and the last turn of each Claude Code session it answers; a name
    is kept, with no other text of the turn, while the file's size and mtime stand."""
    return name_sessions(None, keys)


__all__ = ["RECENT_ROWS", "DAY_ROWS", "FOUND_ROWS", "MORE_ROWS", "EARLIER_SESSIONS",
           "NEWEST_ROWS", "DAYS", "WORK_DIRS_MAX", "WEEK_S", "LOOSE_DIRS_MAX",
           "SUBAGENTS_MAX", "FACTS_MAX", "NAMED_MAX", "FIND_MIN", "claim", "fold_projects",
           "RECENT", "FOUND", "TYPED", "EARLIER", "UNDATED", "MAIN", "PROGRAM", "position",
           "parse_position", "shown_day", "list_sessions", "newest_sessions",
           "more_sessions", "list_work_dirs", "list_projects", "projects_of",
           "open_session", "name_sessions", "named_sessions",
           "sessions_list", "sessions_more", "sessions_newest", "session_dirs",
           "session_opened", "session_facts"]
