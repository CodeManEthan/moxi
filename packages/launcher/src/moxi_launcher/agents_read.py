"""`GET /api/agents`: one list of agents, gathered each time it is read and written nowhere.

An agent is a name something starts. The rows come from four sources, read in this order:

1. `seat`: each seat preset, under its `identity`, or its own name when it sets none. When
   several seats share a name, the row lists each in `seats`, in name order, and its
   settings are the one Home's box opens on that name: the first whose `identity` it is,
   else the one that sets none.
2. `preset`: each project preset's names: the `identity` it sets, else the first name its
   sequence starts and the project's associated agents (`agent_names.candidates`). The
   pattern's helper and worker names past them are left out, since the sequence never ends;
   one that ran is in the launch log.
3. `log`: every comms name a launch carried that did not fail.
4. `agent`: each project of kind `agent`, under its key, read through projects' API as the
   place menu reads it (`pagehandlers._listed`).

One name in two sources is one row. Case is folded only between sources: two names of one
source that differ in case stay two rows, and a name of a later source joins the row spelled
the same way, else the first row of an earlier source that differs from it only in case. A
row's settings come from its first source, its place from the seat's own `project` or
folder, else the agent project, else a project preset's, else its newest launch's.

`again` is the launch Home's box runs again for the name: the newest one under it that the
reader made and may make again (`pagehandlers.made_again`), over every spelling the row
joined, or null. A row's newest launch is seldom that one: a relaunch, a resume, a fork, a
scratch launch, a failed one, another user's and one that recorded no sources can't be run
again. `logged` finds it in SQL (`AGAIN`), in the one query that finds each name's newest
launch, so the read makes as many queries with 300 names as with 3.

A setup the lists leave out (`presets.Presets.is_listed`: a lane of the run queue names it,
or it says `listed = false`) gives no row and no line of its own, and a launch gives its name
only as `COUNTS` says: one the queue made through a setup that says `listed = true`, any
other through a setup that is listed, through none or through one the file no longer has, or
one the reader made. `again` is never a launch the queue made. The rule reads the presets
file as it stands, so nothing of it is stored.

Nothing is joined, moved or rewritten on disk: each source keeps its own file. A source that
can't be read costs its rows, and `unread` says why. Without projects there are no agent
projects; comms is never read.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from moxi.config import ConfigError

from . import agent_names, api, first, presets, store, waiter

#: The sources, in the order a row takes its settings from.
SEAT, PRESET, LOG, AGENT = "seat", "preset", "log", "agent"
#: How many of the names only the launch log knows a read gives when `limit` is left out.
LOG_SHOWN = 200
#: Where an agent works: its own agent project, another project, a folder, or nowhere set.
OWN, PROJECT, WORK_DIR = "own", "project", "folder"


@dataclass
class Logged:
    """A comms name's newest launch that did not fail, and the newest one under the name
    that can run again: its request id and when it was made, both None for none."""

    name: str
    at: str
    request_id: str
    harness: str
    project_key: str | None
    cwd: str
    again: str | None = None
    again_at: str | None = None


@dataclass
class Agent:
    """One row of the list while it is gathered. `places` holds each source's place,
    `(project key, folder)`, the first one each source names."""

    name: str
    first: str
    sources: list[str] = field(default_factory=list)
    seat: str | None = None
    seat_named: bool = False
    seats: list[str] = field(default_factory=list)
    presets: list[tuple[str, str | None]] = field(default_factory=list)
    places: dict[str, tuple[str | None, str | None]] = field(default_factory=dict)
    harness: str | None = None
    logged: Logged | None = None
    again: str | None = None
    again_at: str = ""
    live: list[api.Running] = field(default_factory=list)

    def add(self, source: str) -> None:
        if source not in self.sources:
            self.sources.append(source)

    def placed(self, source: str, project_key: str | None, cwd: str | None) -> None:
        if (project_key is not None or cwd is not None) and source not in self.places:
            self.places[source] = (project_key, cwd)


class Rows:
    """The rows by name, joined as the module docstring says. `spelled` is each spelling
    met, to the row it joined."""

    def __init__(self) -> None:
        self.rows: list[Agent] = []
        self.spelled: dict[str, Agent] = {}
        self._folded: dict[str, list[Agent]] = {}

    def take(self, name: str, source: str) -> Agent:
        row = self.spelled.get(name)
        if row is None:
            earlier = [one for one in self._folded.get(name.casefold(), ())
                       if one.first != source]
            row = earlier[0] if earlier else None
        if row is None:
            row = Agent(name=name, first=source)
            self.rows.append(row)
            self._folded.setdefault(name.casefold(), []).append(row)
        self.spelled.setdefault(name, row)
        row.add(source)
        return row


def _text(value: object) -> str | None:
    return value if isinstance(value, str) and value.strip() else None


def _gone(work_dir: str | None) -> bool:
    return work_dir is not None and not os.path.isdir(os.path.expanduser(work_dir))


@dataclass(frozen=True)
class Place:
    """Where a row works: `works` is `own`, `project`, `folder` or None (nowhere set), and
    `missing` that its folder is gone. Only a folder the user named, or a project projects
    lists, is looked for on disk; a launch's folder is not."""

    project_key: str | None = None
    cwd: str | None = None
    works: str | None = None
    missing: bool = False


def place_of(row: Agent, projects: Mapping[str, Any] | None) -> Place:
    """The row's place: the seat's own, else its agent project's, else a project preset's,
    else its newest launch's."""
    for source in (SEAT, AGENT, PRESET, LOG):
        if source not in row.places:
            continue
        key, cwd = row.places[source]
        if key is None:
            return Place(cwd=cwd, works=WORK_DIR, missing=source != LOG and _gone(cwd))
        known = None if projects is None else projects.get(key.casefold())
        if known is None:
            return Place(project_key=key, cwd=cwd if source == LOG else None, works=PROJECT)
        root = str(known.root)
        return Place(project_key=str(known.key), cwd=root,
                     works=OWN if known.kind == agent_names.AGENT_KIND else PROJECT,
                     missing=_gone(root))
    return Place()


def preset_names(preset: presets.Preset, project: Any | None) -> list[str]:
    """The names a project preset starts, as the list shows them: its `identity`, else its
    sequence's first name and the project's associated agents."""
    identity = _text(preset.values.get("identity"))
    if identity is not None:
        return [identity]
    names: list[str] = []
    for number, candidate in enumerate(agent_names.candidates(preset, project)):
        if number > 0 and candidate.source != agent_names.SOURCE_ASSOCIATED:
            break
        names.append(candidate.name)
    return names


#: `pagehandlers.made_again` in SQL, for a launch that did not fail: no relaunch, resume or
#: fork, made by the one parameter, not in a scratch folder, its sources recorded.
AGAIN = ("relaunch_of IS NULL AND resume_of IS NULL AND fork_of IS NULL AND actor = ?"
         " AND json_valid(values_json)"
         " AND json_type(values_json, '$.scratch') IS NOT 'true'"
         " AND json_type(values_json, '$.sources') IS 'object'")
#: The setup a launch went through, as `presets.Preset.where` spells it, or '' for none.
SETUP = "COALESCE(preset_kind || '.' || preset_name, '')"
#: Whether a launch gives its name to the list, with three parameters: the setups that say
#: `listed = true` and those `presets.Presets.is_listed` leaves out, each a JSON list of
#: `seat.NAME` and `project.NAME`, and the reader. A launch the queue made
#: (`waiter.QUEUED_SQL`) counts only through a setup of the first; any other through a setup
#: not among the second, through none, or when the reader made it.
COUNTS = (f"(CASE WHEN {waiter.QUEUED_SQL} THEN {SETUP} IN (SELECT value FROM json_each(?))"
          f" ELSE {SETUP} NOT IN (SELECT value FROM json_each(?)) OR actor = ? END)")


def setups(found: presets.Presets | None) -> tuple[list[str], list[str]]:
    """The setups of `found` that say `listed = true`, and those it doesn't list
    (`presets.Presets.is_listed`), as `COUNTS` takes them; both empty without a file."""
    if found is None:
        return [], []
    every = found.all()
    return ([one.where for one in every if one.values.get(presets.LISTED) is True],
            [one.where for one in every if not found.is_listed(one.kind, one.name)])


def logged(conn: Any, by: str, found: presets.Presets | None = None) -> list[Logged]:
    """Each comms name's newest launch that did not fail and that gives its name by the
    presets `found` (`COUNTS`), newest first, with the newest under the name that `by` may
    run again (`AGAIN`) and the queue did not make: one query, which groups the launch log
    by name once for each of the two. Without `found`, no launch of the queue's counts."""
    names = "identity IS NOT NULL AND identity != '' AND state != 'failed'"
    listed, unlisted = setups(found)
    rows = conn.execute(
        "SELECT newest.identity, newest.at, newest.request_id, newest.harness,"
        " newest.project_key, newest.cwd, again.request_id, again.at FROM"
        " (SELECT identity, MAX(created_at) AS at, request_id, harness, project_key, cwd"
        f" FROM launches WHERE {names} AND {COUNTS} GROUP BY identity) AS newest"
        " LEFT JOIN (SELECT identity, MAX(created_at) AS at, request_id"
        f" FROM launches WHERE {names} AND {AGAIN} AND NOT {waiter.QUEUED_SQL}"
        " GROUP BY identity) AS again"
        " ON again.identity = newest.identity",
        (json.dumps(listed), json.dumps(unlisted), by, by)).fetchall()
    found_rows = [Logged(*row) for row in rows]
    found_rows.sort(key=lambda one: one.at, reverse=True)
    return found_rows


def gather(found: presets.Presets | None, launches: Iterable[Logged],
           running: Iterable[api.Running], projects: list[Any] | None) -> list[Agent]:
    """Every row, joined across the four sources, before it is ordered or cut."""
    by_key = None if projects is None else {str(p.key).casefold(): p for p in projects}
    rows = Rows()
    if found is not None:
        for preset in (found.seats[name] for name in sorted(found.seats)
                       if found.is_listed("seat", name)):
            identity = _text(preset.values.get("identity"))
            row = rows.take(identity or preset.name, SEAT)
            row.seats.append(preset.name)
            if row.seat is None or (identity is not None and not row.seat_named):
                row.seat = preset.name
                row.seat_named = identity is not None
                row.places.pop(SEAT, None)
                row.harness = _text(preset.harness)
                row.placed(SEAT, _text(preset.values.get("project")),
                           _text(preset.values.get("cwd")) or _text(preset.values.get("home")))
        for preset in (found.projects[name] for name in sorted(found.projects)
                       if found.is_listed("project", name)):
            key = _text(preset.values.get("project"))
            project = None if by_key is None or key is None else by_key.get(key.casefold())
            for name in preset_names(preset, project):
                row = rows.take(name, PRESET)
                row.presets.append((preset.name, key))
                row.harness = row.harness or _text(preset.harness)
                row.placed(PRESET, key, _text(preset.values.get("cwd")))
    for launch in launches:
        row = rows.take(launch.name, LOG)
        if row.logged is None:
            row.logged = launch
            row.placed(LOG, launch.project_key, launch.cwd)
            row.harness = row.harness or launch.harness
        if launch.again is not None and (launch.again_at or "") > row.again_at:
            row.again, row.again_at = launch.again, launch.again_at or ""
    for project in projects or ():
        if project.kind == agent_names.AGENT_KIND:
            rows.take(str(project.key), AGENT).placed(AGENT, str(project.key), None)
    for one in running:
        row = rows.spelled.get(one.identity or "")
        if row is not None:
            row.live.append(one)
    return rows.rows


def _last(row: Agent) -> str:
    starts = [one.created_at for one in row.live]
    if row.logged is not None:
        starts.append(row.logged.at)
    return max(starts, default="")


def ordered(rows: list[Agent]) -> list[Agent]:
    """Running agents first, newest start first, then the rest by last start, then those
    never started by name."""
    rows = sorted(rows, key=lambda row: (row.name.casefold(), row.name))
    rows.sort(key=_last, reverse=True)
    rows.sort(key=lambda row: (not row.live, _last(row) == ""))
    return rows


def as_json(row: Agent, projects: Mapping[str, Any] | None) -> dict[str, Any]:
    newest = max(row.live, key=lambda one: one.created_at, default=None)
    place = place_of(row, projects)
    return {
        "name": row.name,
        "settings": row.first,
        "sources": list(row.sources),
        "seat": row.seat,
        "seats": list(row.seats),
        "presets": [{"name": name, "project": key} for name, key in row.presets],
        "project_key": place.project_key,
        "cwd": place.cwd,
        "works": place.works,
        "folder_missing": place.missing,
        "harness": newest.harness if newest is not None else row.harness,
        "running": len(row.live),
        "open": None if newest is None else newest.request_id,
        "session": (None if newest is None or not newest.session_id
                    else f"{newest.harness}/{newest.session_id}"),
        "last_started": _last(row) or None,
        "last_request": (newest.request_id if newest is not None
                         else row.logged.request_id if row.logged is not None else None),
        "again": row.again,
    }


def answer(rows: list[Agent], limit: int,
           projects: list[Any] | None = None) -> dict[str, Any]:
    """The rows in order, with at most `limit` of those only the launch log knows; a
    limit below 0 counts as 0."""
    limit = max(0, limit)
    kept: list[Agent] = []
    only_logged = 0
    for row in ordered(rows):
        if row.sources == [LOG] and not row.live:
            only_logged += 1
            if only_logged > limit:
                continue
        kept.append(row)
    by_key = None if projects is None else {str(p.key).casefold(): p for p in projects}
    return {"agents": [as_json(row, by_key) for row in kept], "total": len(rows),
            "more": max(0, only_logged - limit)}


def read(limit: int = LOG_SHOWN) -> dict[str, Any]:
    """The answer of `/api/agents` but its standing, with at most `limit` of the names only
    the launch log knows."""
    from . import pagehandlers

    available = pagehandlers._available()
    problems: list[str] = []
    try:
        found: presets.Presets | None = presets.read()
    except ConfigError as exc:
        found = None
        problems.append(f"the presets file can't be read: {exc.problem}")
    projects: list[Any] | None = None
    if available(pagehandlers.PROJECTS):
        try:
            projects = presets.projects_api("the agents list", available).list_projects()
        except Exception as exc:  # noqa: BLE001 - a broken projects costs its rows
            projects = []
            problems.append(f"projects can't be read: {pagehandlers._why(exc)}")
    launches: list[Logged] = []
    live: tuple[api.Running, ...] = ()
    try:
        with store.reading(timeout=1.0) as conn:
            if conn is not None:
                launches = logged(conn, first.actor(), found)
        live = api.running(timeout_s=1.0)
    except store.Busy:
        problems.append("the launch log is busy")
    said = answer(gather(found, launches, live, projects), limit, projects)
    return {**said, "projects": projects is not None, "unread": "; ".join(problems) or None}


def read_agents(call: Any) -> dict[str, Any]:
    """`GET /api/agents`: the agents list, with `limit` of the names only the launch log
    knows (`LOG_SHOWN` when it is left out)."""
    from . import pagehandlers

    limit = call.query.get("limit")
    with call.busy("read"):
        try:
            return pagehandlers._up(**read(LOG_SHOWN if limit is None else int(limit)))
        except Exception as exc:
            return pagehandlers._failed(exc, "reading the agents failed", agents=[], total=0,
                                        more=0, projects=False, unread=None)
