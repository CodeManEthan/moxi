"""The handlers of sessions' page (`moxi_sessions.page` declares the routes).

Each is a plain function, which loopback's base runs off the event loop on its threads,
so every file and database read here runs off the loop. All are reads: they call
`find`, `window`, `subagents` and the list's functions (`moxi_sessions.lists`); only
`shells` writes, keeping an ended Claude Code shell's tail on its first read.

**The list.** `listing`, `more`, `session`, `work_dirs`, `projects` and `names` read
through the process's one catalog (`moxi_sessions.catalog.shared()`), which keeps what it read for
the server's life and lets several threads ask at once. Each but `work_dirs` reads the
setting `list.recent_s` when it is called, so a change shows in the next answer. A reply
is cut here, at `TEXT_MAX` bytes with `truncated` set, and a subagent's last message at
300 bytes. The newest thing said on a row and the prompt come cut from the catalog, which
keeps no more of either than is sent.

**The prompts a person typed.** With `typed=1`, `listing`, `more` and `work_dirs` ask
`typedfind.shared()` for the sessions whose typed prompts hold the words of `find` (the
blanks at its ends taken off, in the case it was typed; the empty text for `listing`
without `find`; nothing for the other two without it), before the list is read, and
hand the matches to the list's functions; `work_dirs` hands one answer to both of its
passes. Each waits 0.5 s at most from its own start. `listing` adds `finds_typed` and
`typed_late`, the other two `typed_late`. A `find` the list refuses for its length is
asked nothing. Without `typed=1` nothing is asked and no answer changes. The words looked
for are never logged.

**Projects.** `projects` loads projects' read API through the core's loader at
interface 2, whose `for_paths` says which project holds each folder; this module never
imports projects. Without it the answer's `state` is `off`; when projects raises (its
store can't be read, is busy or too new), `error`, with a fixed sentence that names no
file, the error logged once per kind. Either way the lists are empty. The `project`
filter of `listing`, `more` and `work_dirs` loads it the same way, and is refused with
the `off` sentence without it, or with the `error` one when projects raises.

Each row `listing`, `more` and `session` answer carries `project`, the key of the project
that holds its folder (`lists.projects_of`, one `for_paths` call per answer); it is null
for every row when projects is not installed, offers no interface 2 or raises (logged
once), and the answer is not refused for it. `work_dirs` answers `projects`, the
projects the sessions under its filters ran in (`lists.list_projects`), beside the
folders; null without projects or when it raises, with `projects_detail` the `off` or
the `error` sentence.

**The home folder.** The list's answer and an opened session's carry `home`, the home
folder of the account this server runs as (`Path.home()`), so the page can word a folder
under it with `~`. It is null when the account has no home folder to name. An opened
session's answer also carries `today`, the date in the time settings' zone, as the list's
does, so the header over a transcript can say a time's day from that one answer.

**Finding the session.** `find(harness, session)` asks the harness's root as this server's
environment and sessions' config give it; the page server runs in the browser shell's
environment, not the user's terminal's. A Codex thread can have several candidate files:
the first one sessions can read is taken, and a compressed one only when there is no
other, so its answer says why it cannot be read. A Claude Code, Muse or Copilot subagent
(`agent`) is the entry of its session's subagent listing with that id, a Copilot helper's
helper found down its helper's listing; the other harnesses' subagents are sessions of
their own, opened by their own id. A Copilot session's `subagents` answer holds every
helper of its file, each helper's own after it, as its listings give them.

**Refusals.** A session no root holds, a root that cannot be read, a subagent the listing
does not hold, an `agent` for a harness whose subagents are sessions of their own, a
`before` that does not parse for its harness, and a source a read cannot open are each a
422 whose text is the reason; that text can name a root or a file. So are, for the list,
a filter, a group, a kind or a place that is not one, a time that is not a number, an id
that is not a main session's, and a config that cannot be read. A well-formed `before`
is not checked against the session (a file's size or line starts, OpenCode's ids). The
route's own checks (an unknown key, a harness that is not one of the three, an id over its
length) are loopback's 400.

**The view rows** follow `moxi_sessions.page.RECORD`. `moxi_sessions.view` makes them, and
`moxi sessions read` prints from the same rows; a window's rows add `writer`
(`moxi_sessions.writer`): each record's fields go out under their own
names, typed as the row declares them. A field the harness did not say is left out and
named in the row's `unknown`, and so is a value of a type the row does not carry, so no
answer fails its declared shape on what a harness wrote.
"""

from __future__ import annotations

import logging
import re
import threading
import time
from dataclasses import replace
from pathlib import Path
from typing import Any

from moxi import modules
from moxi.config import ConfigError

from . import (catalog, cloud, find as finding, lists, settings, shells as shell_records,
               typedfind)
from .catalog import ACTIVITY_BYTES, cut
from .errors import Unreadable
from .find import LISTED, Found
from .page import TEXT_MAX, TURNS_DEFAULT, lb  # noqa: F401  (TEXT_MAX: the rows' cut)
from .page import TYPED_ASKED
from .read import window as read_window
from .shape import CLAUDE, CODEX, COPILOT, HARNESSES, MUSE, OPENCODE, SHAPE
from .shells import SHELLS_MAX
from .source import Source
from .view import (INT as _INT, STRING as _STRING, cut_message, header_row,
                   put as _put, view_row)
from .writer import writer

#: The interface of projects' read API the fold into projects needs: `for_paths`.
PROJECTS_INTERFACE = 2
#: The route's `state` and its `detail` when projects can't answer. Neither names a file.
UP, OFF, ERROR = "up", "off", "error"
PROJECTS_OFF = "projects is not installed, or is too old to fold folders into projects"
PROJECTS_UNREADABLE = ("projects' store can't be read; `moxi projects list` on this "
                       "machine says why")
SESSIONS_UNREADABLE = ("some sessions can't be read, so their projects' counts would be "
                       "short; the page server's log on this machine says which")

log = logging.getLogger("moxi.sessions.page")
_logged: set[Any] = set()
_logged_lock = threading.Lock()

#: A byte offset, as a file's `before` is written.
_OFFSET = re.compile(r"\A[0-9]{1,18}\Z")
#: A time in a query: epoch seconds as a plain number, with or without a fraction.
_SECONDS = re.compile(r"\A[0-9]{1,12}(?:\.[0-9]{1,9})?\Z")


# -- finding the source ---------------------------------------------------------------------

def _found(harness: str, session: str) -> Found:
    try:
        return finding.find(harness, session)
    except ConfigError as exc:
        raise lb.Refused(f"sessions' config cannot be read: {exc}") from None


def _source(harness: str, session: str) -> Source:
    """The session's source, or a refusal saying why there is none."""
    found = _found(harness, session)
    hits = found.hits
    if not hits:
        said = "; ".join(f"{probe.root}: {probe.outcome}" for probe in found.probes)
        raise lb.Refused(f"no {harness} session {session} was found ({said})")
    hit = next((h for h in hits if not h.compressed), hits[0])
    return hit.source


# The harnesses whose subagent opens under its parent's session, by its agent id.
_UNDER_PARENT = frozenset({CLAUDE, COPILOT, MUSE})


def _listing(source: Source) -> Any:
    """The session's subagent listing; for Copilot, whose listing holds an agent's direct
    helpers only, each helper's own listing is walked too, its helpers after it, and
    every part a listing couldn't read is kept, once."""
    listing = finding.subagents(source)
    if source.harness != COPILOT:
        return listing
    entries = list(listing.entries)
    parts = list(listing.unreadable_parts)
    pending = list(entries)
    seen = {entry.agent_id for entry in entries}
    while pending:
        below = finding.subagents(pending.pop(0))
        for entry in below.entries:
            if entry.agent_id not in seen:
                seen.add(entry.agent_id)
                entries.append(entry)
                pending.append(entry)
        parts.extend(part for part in below.unreadable_parts if part not in parts)
    return replace(listing, entries=tuple(entries), unreadable_parts=tuple(parts),
                   state=LISTED if entries else listing.state)


def _subagent(source: Source, agent: str) -> Any:
    """The Claude Code, Muse or Copilot subagent `agent` of the session `source` reads."""
    listing = _listing(source)
    for entry in listing.entries:
        if entry.agent_id == agent:
            return entry
    if listing.state == LISTED or listing.reason is None:
        raise lb.Refused(f"session {source.session_id} has no subagent {agent}")
    raise lb.Refused(f"the subagents of session {source.session_id} cannot be listed: "
                     f"{listing.reason}")


def _before(harness: str, before: str | None) -> Any:
    if before is None:
        return None
    if harness == OPENCODE:
        if not before:
            raise lb.Refused("before is an OpenCode message id, and it is empty")
        return before
    if not _OFFSET.match(before):
        raise lb.Refused(f"before is a byte offset in a {harness} file, a whole number "
                         "0 or more")
    return int(before)


# -- the reads ------------------------------------------------------------------------------

def phone(call: Any) -> dict[str, Any]:
    """`GET /api/phone`: nothing private; its gateway flag mounts the page for a phone."""
    return {"shape": SHAPE}


def window(call: Any) -> dict[str, Any]:
    """`GET /api/window?harness=&session=[&agent=][&turns=][&before=]`: the session's last
    `turns` turns (5 unless asked), or the turns before `before`."""
    query = call.query
    harness, session, agent = query["harness"], query["session"], query.get("agent")
    turns = query.get("turns", TURNS_DEFAULT)
    if turns < 1:
        raise lb.Refused("turns is a number of turns, 1 or more")
    if agent is not None and harness not in _UNDER_PARENT:
        raise lb.Refused(f"a {harness} subagent is a session of its own: open it by its "
                         "own id, with no agent")
    before = _before(harness, query.get("before"))
    source = _source(harness, session)
    target = _subagent(source, agent) if agent is not None else source
    try:
        read = read_window(target, turns=turns, before=before)
        header = read.header
    except Unreadable as exc:
        raise lb.Refused(exc.reason) from None
    except ValueError as exc:
        raise lb.Refused(str(exc)) from None
    rows = [_window_row(record) for record in read.records]
    times = [row["time"] for row in rows if isinstance(row.get("time"), (int, float))]
    path = target.source.path if agent is not None else source.path
    from moxi.harnesses import display_name

    return {
        "shape": SHAPE,
        "harness_names": {name: display_name(name) for name in HARNESSES},
        "harness": harness,
        "session": session,
        "agent": agent,
        "path": str(path),
        "header": header_row(header, rows),
        "last_activity": max(times) if times else None,
        "turns": turns,
        "has_earlier": read.has_earlier,
        "before": None if read.before is None else str(read.before),
        "ended": read.ended,
        "lacks": cloud.lacks_of(session) if harness == CLAUDE else [],
        "records": rows,
    }


def _window_row(record: Any) -> dict[str, Any]:
    """A record's view row with `writer`, who its harness says wrote it (None for a
    record that is neither a message nor a tool call)."""
    return {**view_row(record), "writer": writer(record)}


def _route(harness: str, session: str, agent: str | None) -> str:
    return f"{harness}/{session}/{agent}" if agent is not None else f"{harness}/{session}"


def _entry(harness: str, session: str, entry: Any) -> dict[str, Any]:
    if harness in _UNDER_PARENT:
        opens, agent = session, entry.agent_id
    else:
        # An OpenCode or Grok child session and a Codex subagent thread are sessions of
        # their own.
        opens, agent = entry.source.session_id or entry.agent_id, None
    row: dict[str, Any] = {"agent_id": entry.agent_id, "session": opens, "agent": agent,
                           "route": _route(harness, opens, agent),
                           "path": str(entry.source.path), "size": entry.size}
    unknown: list[str] = []
    for name, typed in (("agent_type", _STRING), ("description", _STRING),
                        ("tool_use_id", _STRING), ("spawn_depth", _INT),
                        ("parent_agent_id", _STRING), ("workflow_id", _STRING)):
        _put(row, unknown, name, getattr(entry, name), typed)
    row["unknown"] = unknown
    return row


def subagents(call: Any) -> dict[str, Any]:
    """`GET /api/subagents?harness=&session=`: the session's subagents, with the
    listing's state and reason, and each one's times (`Catalog.subagent_times`), read
    through the process's one catalog, which keeps them."""
    harness, session = call.query["harness"], call.query["session"]
    source = _source(harness, session)
    try:
        listing = _listing(source)
    except ValueError as exc:
        raise lb.Refused(str(exc)) from None
    times = catalog.shared().subagent_times(listing)
    return {
        "shape": SHAPE,
        "harness": harness,
        "session": session,
        "state": listing.state,
        "reason": listing.reason,
        "entries": [{**_entry(harness, session, entry), **times[entry.agent_id]}
                    for entry in listing.entries],
        "unreadable_parts": [{"where": str(where), "reason": str(why)}
                             for where, why in listing.unreadable_parts],
    }


def shells(call: Any) -> dict[str, Any]:
    """`GET /api/shells?harness=&session=[&since=][&until=]`: the background shells in
    one session and its subagents or spawned threads, newest noted first."""
    query = call.query
    source = _source(query["harness"], query["session"])
    since = _seconds(query, "since")
    until = _seconds(query, "until")
    if until is None:
        until = time.time()
    if since is not None and since > until:
        raise lb.Refused("since is after until")
    floor = 0.0 if since is None else since
    read = shell_records.shared().read_session(source)

    def in_span(entry: dict[str, Any]) -> bool:
        return any(isinstance(at, (int, float)) and floor <= at <= until
                   for at in (entry["noted_at"], entry["ended_at"]))

    entries = [entry for entry in read.entries if in_span(entry)]
    entries.sort(key=lambda entry: (entry["noted_at"] is not None,
                                    entry["noted_at"] or 0), reverse=True)
    complete = read.complete and len(entries) <= SHELLS_MAX
    return {"entries": entries[:SHELLS_MAX], "complete": complete}


# -- the list -------------------------------------------------------------------------------

def _recent_s() -> int:
    try:
        return settings.recent_s()
    except ConfigError as exc:
        raise lb.Refused(f"sessions' config cannot be read: {exc}") from None


def _home() -> str | None:
    """The home folder of the account this server runs as; None when it has none."""
    try:
        return str(Path.home())
    except (RuntimeError, OSError):
        return None


def _seconds(query: Any, name: str) -> float | None:
    text = query.get(name)
    if text is None:
        return None
    if not _SECONDS.match(text):
        raise lb.Refused(f"{name} is a time in epoch seconds, a number 0 or more, "
                         f"not {text!r}")
    return float(text)


def _filters(query: Any, *, work_dir: bool = True) -> dict[str, Any]:
    out = {"harness": query.get("harness"), "since": _seconds(query, "since"),
           "until": _seconds(query, "until"), "find": query.get("find")}
    if work_dir:
        out["work_dir"] = query.get("folder")
    project = query.get("project")
    if project is not None:
        out["project"], out["for_paths"] = project, _for_paths()
    return out


def _ask_typed(query: Any, started: float, *, ask_empty: bool) -> typedfind.Found | None:
    """The prompt matches a request with `typed=1` gets (`typedfind`), None for one
    without it. The text asked is `find` without the blanks at its ends, in the case it
    was typed; without `find`, the empty text when `ask_empty`, else nothing is asked. A
    `find` the list refuses is asked nothing."""
    if query.get("typed") != TYPED_ASKED:
        return None
    find = query.get("find")
    if find is None and not ask_empty:
        return typedfind.NOTHING
    text = "" if find is None else find.strip()
    if find is not None and len(text) < lists.FIND_MIN:
        return typedfind.NOTHING
    return typedfind.shared().find(text, started=started)


def _for_paths() -> Any:
    """projects' `for_paths`, for the `project` filter; a refusal with `PROJECTS_OFF`
    when projects is not installed or offers no interface 2. When projects raises, the
    error is logged once and the read is refused with `PROJECTS_UNREADABLE`."""
    found = modules.load("projects", interface=PROJECTS_INTERFACE)
    if not found.ok:
        raise lb.Refused(PROJECTS_OFF)

    def for_paths(work_dirs: list[str]) -> Any:
        try:
            return found.api.for_paths(work_dirs)
        except Exception as exc:  # noqa: BLE001 - an optional module's failure
            _log_once(exc, "sessions' page couldn't fold the sessions into projects")
            raise lb.Refused(PROJECTS_UNREADABLE) from None

    return for_paths


def _projects_api() -> Any:
    """projects' read API at interface 2; None when it is not installed or offers no
    interface 2."""
    found = modules.load("projects", interface=PROJECTS_INTERFACE)
    return found.api if found.ok else None


def _place(rows: list[dict[str, Any]]) -> None:
    """Sets each of `rows`' `project` (`lists.projects_of`): null for every row when
    projects is not installed, offers no interface 2 or raises, which is logged once."""
    keys: list[Any] = [None] * len(rows)
    found = _projects_api()
    if found is not None and rows:
        try:
            keys = lists.projects_of(rows, found.for_paths)
        except Exception as exc:  # noqa: BLE001 - an optional module's failure
            _log_once(exc, "sessions' page couldn't fold the sessions into projects")
    for row, key in zip(rows, keys):
        row["project"] = key


def _row(row: dict[str, Any]) -> dict[str, Any]:
    return {**row, "prompt": cut_message(row["prompt"])}


def _rows_of(groups: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [row for group in groups for row in group.get("rows", ())]


def _group(group: dict[str, Any]) -> dict[str, Any]:
    if "rows" not in group:
        return group
    return {**group, "rows": [_row(row) for row in group["rows"]]}


def listing(call: Any) -> dict[str, Any]:
    """`GET /api/list[?harness=][&since=][&until=][&folder=][&find=][&project=][&typed=1]`:
    the list's counts and its groups, with the first rows of each. With `typed=1`, also
    `finds_typed`, `typed_late`, the group `typed` with `find`, and each row's
    `typed`."""
    started = time.monotonic()
    recent_s, filters = _recent_s(), _filters(call.query)
    prompts = _ask_typed(call.query, started, ask_empty=True)
    if prompts is not None:
        filters["typed"] = prompts.matches or {}
    try:
        answer = lists.list_sessions(recent_s=recent_s, **filters)
    except ValueError as exc:
        raise lb.Refused(str(exc)) from None
    from moxi.harnesses import display_name

    groups = [_group(group) for group in answer["groups"]]
    _place(_rows_of(groups))
    out = {"shape": SHAPE,
           "harness_names": {name: display_name(name) for name in HARNESSES},
           **answer, "home": _home(), "groups": groups}
    if prompts is not None:
        out["finds_typed"], out["typed_late"] = prompts.finds_typed, prompts.is_late
    return out


def more(call: Any) -> dict[str, Any]:
    """`GET /api/more?group=[&kind=][&before=][&now=]` and the list's filters: the next
    rows of a group, or the next older days of `earlier`. `now` is the `now` of the list
    being paged, so a session stays in the group that list put it in. With `typed=1`,
    also `typed_late`, the group `typed` with `find`, and each row's `typed`."""
    started = time.monotonic()
    query = call.query
    recent_s, filters = _recent_s(), _filters(query)
    prompts = _ask_typed(query, started, ask_empty=False)
    if prompts is not None:
        filters["typed"] = prompts.matches or {}
    late = {} if prompts is None else {"typed_late": prompts.is_late}
    try:
        answer = lists.more_sessions(group=query["group"], kind=query.get("kind"),
                                     before=query.get("before"),
                                     now=_seconds(query, "now"), recent_s=recent_s,
                                     **filters)
    except ValueError as exc:
        raise lb.Refused(str(exc)) from None
    if "groups" in answer:
        groups = [_group(group) for group in answer["groups"]]
        _place(_rows_of(groups))
        return {"shape": SHAPE, **answer, "groups": groups, **late}
    group = _group(answer)
    _place(group["rows"])
    return {"shape": SHAPE, **group, **late}


def session(call: Any) -> dict[str, Any]:
    """`GET /api/session?harness=&session=`: one main session's row, its last reply, its
    newest subagents and the command that picks it up again."""
    harness, name = call.query["harness"], call.query["session"]
    recent_s, now = _recent_s(), time.time()
    try:
        opened = lists.open_session(harness=harness, session=name, recent_s=recent_s,
                                    now=now)
    except ValueError as exc:
        raise lb.Refused(str(exc)) from None
    if opened is None:
        raise lb.Refused(f"the list holds no {harness} session {name}: a subagent, or a "
                         "thread another thread started, is not in the list")
    out = {"shape": SHAPE, **_row(opened), "reply": cut_message(opened["reply"]),
           "today": lists.shown_day(now), "home": _home()}
    _place([out])
    if opened["subagents"] is not None:
        out["subagents"] = [
            {**sub, "last": None if sub["last"] is None else cut(sub["last"],
                                                                 ACTIVITY_BYTES)}
            for sub in opened["subagents"]]
    return out


def work_dirs(call: Any) -> dict[str, Any]:
    """`GET /api/folders[?harness=][&since=][&until=][&find=][&project=][&typed=1]`: the
    folders the sessions under the filters ran in, newest change first, and the projects
    they ran in (`projects`, null without projects or when it raises, `projects_detail`
    then saying which). With `typed=1`, `find` counts the prompt matches in, from one ask
    for both, and the answer carries `typed_late`."""
    started = time.monotonic()
    filters = _filters(call.query, work_dir=False)
    prompts = _ask_typed(call.query, started, ask_empty=False)
    if prompts is not None:
        filters["typed"] = prompts.matches or {}
    try:
        answer = lists.list_work_dirs(**filters)
    except ValueError as exc:
        raise lb.Refused(str(exc)) from None
    held: Any = None
    detail: str | None = PROJECTS_OFF
    found = _projects_api()
    if found is not None:
        asked = {key: value for key, value in filters.items() if key != "for_paths"}
        try:
            held, detail = lists.list_projects(for_paths=found.for_paths, **asked), None
        except Exception as exc:  # noqa: BLE001 - an optional module's failure
            _log_once(exc, "sessions' page couldn't fold the sessions into projects")
            detail = PROJECTS_UNREADABLE
    out = {"shape": SHAPE, **answer, "projects": held, "projects_detail": detail}
    if prompts is not None:
        out["typed_late"] = prompts.is_late
    return out


def projects(call: Any) -> dict[str, Any]:
    """`GET /api/projects`: the sessions folded into projects by the folder each ran in,
    and this week's folders no project holds (`lists.fold_projects`), with `state`:
    `up`; `off` when projects is not installed or offers no interface 2; `error` when
    projects' store can't be read, or a session can't be read: a harness's root exists
    and can't be listed, a folder or a file under it that may hold a session can't be
    listed, or a session's head can't be read (those sessions would be missing from the
    counts, and a project that has some would read as unused). The reason is logged once
    rather than sent. A session's subagents folder that can't be listed holds no session
    and loses no count, so the route still answers `up`; so does a harness that is not
    on the machine, which has no sessions."""
    recent_s, now = _recent_s(), time.time()
    out: dict[str, Any] = {"shape": SHAPE, "now": now, "today": lists.shown_day(now),
                           "home": _home(), "recently_s": recent_s, "state": UP,
                           "detail": None, "projects": [], "folders": [], "more": 0}
    found = modules.load("projects", interface=PROJECTS_INTERFACE)
    if not found.ok:
        return {**out, "state": OFF, "detail": PROJECTS_OFF}
    try:
        folded = lists.fold_projects(for_paths=found.api.for_paths, recent_s=recent_s,
                                     now=now)
    except Exception as exc:  # noqa: BLE001 - an optional module's failure is a state
        _log_once(exc, "sessions' page couldn't fold the sessions into projects")
        return {**out, "state": ERROR, "detail": PROJECTS_UNREADABLE}
    roots, unread = folded.pop("roots"), folded.pop("unread")
    failed = [root for root in roots if root["reason"] is not None or root["lost"]]
    if failed or unread:
        for root in failed:
            _log_root_once(root)
        _log_unread_once(unread)
        return {**out, "state": ERROR, "detail": SESSIONS_UNREADABLE}
    return {**out, **folded}


def names(call: Any) -> dict[str, Any]:
    """`GET /api/names`: the names typed for the newest Claude Code sessions, by claim
    (`lists.named_sessions`), which Home shows over a running session's own name. A
    session that cannot be read has no name; nothing is refused."""
    return {"shape": SHAPE, "now": time.time(), "names": lists.named_sessions()}


def _first(key: Any) -> bool:
    with _logged_lock:
        first = key not in _logged
        _logged.add(key)
    return first


def _log_once(exc: BaseException, what: str) -> None:
    if _first(type(exc)):
        log.error("%s (%s)", what, type(exc).__name__, exc_info=exc)


def _log_root_once(root: dict[str, Any]) -> None:
    if root["reason"] is not None:
        if _first((root["harness"], root["root"], root["reason"])):
            log.error("sessions' page couldn't read %s's sessions at %s: %s",
                      root["harness"], root["root"], root["reason"])
        return
    lost = root["lost"]
    if _first((root["harness"], root["root"], tuple(tuple(p.values()) for p in lost))):
        log.error("sessions' page couldn't list %d folder(s) or file(s) under %s's "
                  "sessions at %s, the first %s: %s", len(lost), root["harness"],
                  root["root"], lost[0]["path"], lost[0]["reason"])


def _log_unread_once(unread: list[dict[str, Any]]) -> None:
    by_harness: dict[str, list[dict[str, Any]]] = {}
    for session in unread:
        by_harness.setdefault(session["harness"], []).append(session)
    for harness, sessions in by_harness.items():
        first = sessions[0]
        if _first((harness, first["path"], first["reason"])):
            log.error("sessions' page couldn't read %d of %s's sessions, the first %s: %s",
                      len(sessions), harness, first["path"], first["reason"])


__all__ = ["PROJECTS_INTERFACE", "PROJECTS_OFF", "PROJECTS_UNREADABLE",
           "SESSIONS_UNREADABLE", "phone", "work_dirs", "listing", "more", "projects", "session",
           "subagents", "view_row", "window"]
